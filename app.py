from flask import Flask, render_template, request, redirect, url_for, jsonify, send_file, send_from_directory, flash, abort, session
import calendar
import csv
import hashlib
import hmac
import io
import os
import re
import secrets
import shutil
import sqlite3
import uuid
from datetime import date, datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

BASE = Path(__file__).resolve().parent
BUNDLED_DB = BASE / 'cotizaciones.db'
DATA_DIR = Path(os.environ.get('DATA_DIR', str(BASE))).resolve()
DB = DATA_DIR / 'cotizaciones.db'
UPLOADS = Path(os.environ.get('UPLOAD_DIR', str(DATA_DIR / 'uploads' / 'trabajos'))).resolve()
ALLOWED_IMAGES = {'jpg', 'jpeg', 'png', 'webp', 'gif'}
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'nesvel-cambiar-en-produccion')
app.config['MAX_CONTENT_LENGTH'] = 32 * 1024 * 1024

EMPRESA = {
    'nombre': 'NESVEL SOLUCIONES INTEGRALES S.R.L',
    'direccion': 'Jr. Salavery 273', 'ciudad': 'Cajamarca',
    'celular': '970513737', 'ruc': '20606382457',
    'correo': 'nesvelasquez@outlook.com',
}
ESTADOS_TRABAJO = ['Programado', 'En ejecución', 'En pausa', 'Finalizado', 'Entregado']
PRIORIDADES = ['Baja', 'Media', 'Alta', 'Urgente']
TIPOS_TRABAJO = ['Videovigilancia', 'Redes y cableado', 'MikroTik / Routing', 'Fibra óptica', 'Soporte técnico', 'Mantenimiento', 'Otro']


def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute('pragma foreign_keys=on')
    return con


def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if DB != BUNDLED_DB and not DB.exists() and BUNDLED_DB.exists():
        shutil.copy2(BUNDLED_DB, DB)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    con = db()
    con.executescript('''
    CREATE TABLE IF NOT EXISTS productos(codigo TEXT PRIMARY KEY, descripcion TEXT, precio REAL, clasificacion TEXT, categoria TEXT, marca TEXT);
    CREATE TABLE IF NOT EXISTS cotizaciones(id INTEGER PRIMARY KEY AUTOINCREMENT, numero TEXT UNIQUE, fecha TEXT, cliente TEXT, atencion TEXT, telefono TEXT, referencia TEXT, garantia TEXT, validez INTEGER, entrega_equipos TEXT, entrega_instalacion TEXT, asistencia TEXT, observaciones TEXT, forma_pago TEXT, estado TEXT DEFAULT 'Borrador', creado TEXT);
    CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT, cotizacion_id INTEGER, codigo TEXT, descripcion TEXT, marca TEXT, clasificacion TEXT, cantidad REAL, precio REAL, FOREIGN KEY(cotizacion_id) REFERENCES cotizaciones(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS clientes(id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, ruc TEXT DEFAULT '', contacto TEXT DEFAULT '', telefono TEXT DEFAULT '', correo TEXT DEFAULT '', direccion TEXT DEFAULT '', ciudad TEXT DEFAULT 'Cajamarca', notas TEXT DEFAULT '', creado TEXT);
    CREATE TABLE IF NOT EXISTS trabajos(id INTEGER PRIMARY KEY AUTOINCREMENT, numero TEXT UNIQUE, titulo TEXT NOT NULL, cliente_id INTEGER, cliente_nombre TEXT DEFAULT '', tipo TEXT, estado TEXT DEFAULT 'Programado', prioridad TEXT DEFAULT 'Media', responsable TEXT DEFAULT '', ubicacion TEXT DEFAULT '', fecha_inicio TEXT, fecha_fin TEXT, avance INTEGER DEFAULT 0, descripcion TEXT DEFAULT '', alcance TEXT DEFAULT '', cotizacion_id INTEGER, presupuesto REAL DEFAULT 0, creado TEXT, FOREIGN KEY(cliente_id) REFERENCES clientes(id) ON DELETE SET NULL, FOREIGN KEY(cotizacion_id) REFERENCES cotizaciones(id) ON DELETE SET NULL);
    CREATE TABLE IF NOT EXISTS informes(id INTEGER PRIMARY KEY AUTOINCREMENT, trabajo_id INTEGER NOT NULL, numero TEXT UNIQUE, titulo TEXT NOT NULL, fecha TEXT, tecnico TEXT DEFAULT '', tipo TEXT DEFAULT 'Informe técnico', objetivo TEXT DEFAULT '', actividades TEXT DEFAULT '', equipos TEXT DEFAULT '', pruebas TEXT DEFAULT '', hallazgos TEXT DEFAULT '', conclusiones TEXT DEFAULT '', recomendaciones TEXT DEFAULT '', mantenimiento TEXT DEFAULT '', creado TEXT, FOREIGN KEY(trabajo_id) REFERENCES trabajos(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS fotos(id INTEGER PRIMARY KEY AUTOINCREMENT, trabajo_id INTEGER NOT NULL, informe_id INTEGER, archivo TEXT NOT NULL, nombre_original TEXT DEFAULT '', ubicacion TEXT DEFAULT '', descripcion TEXT DEFAULT '', etapa TEXT DEFAULT 'Durante', creado TEXT, FOREIGN KEY(trabajo_id) REFERENCES trabajos(id) ON DELETE CASCADE, FOREIGN KEY(informe_id) REFERENCES informes(id) ON DELETE SET NULL);
    CREATE TABLE IF NOT EXISTS actividades(id INTEGER PRIMARY KEY AUTOINCREMENT, modulo TEXT, descripcion TEXT, creado TEXT);
    CREATE TABLE IF NOT EXISTS usuarios(id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, usuario TEXT NOT NULL UNIQUE, correo TEXT DEFAULT '', telefono TEXT DEFAULT '', rol TEXT NOT NULL DEFAULT 'Tecnico', clave_hash TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1, creado TEXT);
    ''')
    quote_columns = {r[1] for r in con.execute('pragma table_info(cotizaciones)')}
    migrations = {
        'tipo_documento': "TEXT DEFAULT 'Cotización'", 'cliente_ruc': "TEXT DEFAULT ''",
        'cliente_direccion': "TEXT DEFAULT ''", 'numero_factura': "TEXT DEFAULT ''",
        'tipo_comprobante': "TEXT DEFAULT 'Boleta'", 'cliente_id': 'INTEGER',
    }
    for name, definition in migrations.items():
        if name not in quote_columns:
            con.execute(f'alter table cotizaciones add column {name} {definition}')
    item_columns = {r[1] for r in con.execute('pragma table_info(items)')}
    if 'unidad' not in item_columns:
        con.execute("alter table items add column unidad TEXT DEFAULT 'UND'")
    job_columns = {r[1] for r in con.execute('pragma table_info(trabajos)')}
    if 'tecnico_id' not in job_columns:
        con.execute('alter table trabajos add column tecnico_id INTEGER references usuarios(id) on delete set null')
    if con.execute('select count(*) from usuarios').fetchone()[0] == 0:
        con.execute('insert into usuarios(nombre,usuario,correo,telefono,rol,clave_hash,activo,creado) values(?,?,?,?,?,?,?,?)',
                    ('Nestor Velásquez Linares', 'admin', EMPRESA['correo'], EMPRESA['celular'], 'Administrador', hash_password('admin123'), 1, datetime.now().isoformat(timespec='seconds')))
    if con.execute('select count(*) from productos').fetchone()[0] == 0:
        with open(BASE / 'data' / 'productos.csv', encoding='utf-8-sig') as source:
            rows = list(csv.DictReader(source))
        con.executemany('insert or ignore into productos values(?,?,?,?,?,?)', [
            (r['codigo'], r['descripcion'], float(r['precio'] or 0), r['clasificacion'], r['categoria'], r['marca']) for r in rows
        ])
    con.commit()
    con.close()


def register_activity(con, module, description):
    con.execute('insert into actividades(modulo,descripcion,creado) values(?,?,?)', (module, description, datetime.now().isoformat(timespec='seconds')))


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), 260000).hex()
    return f'pbkdf2_sha256$260000${salt}${digest}'


def verify_password(password, stored):
    try:
        algorithm, rounds, salt, digest = stored.split('$', 3)
        if algorithm != 'pbkdf2_sha256':
            return False
        candidate = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), int(rounds)).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, TypeError):
        return False


def current_user():
    user_id = session.get('usuario_id')
    if not user_id:
        return None
    con = db()
    user = con.execute('select id,nombre,usuario,correo,telefono,rol,activo from usuarios where id=? and activo=1', (user_id,)).fetchone()
    con.close()
    return user


def is_admin():
    user = current_user()
    return bool(user and user['rol'] == 'Administrador')


def ensure_job_access(con, job_id):
    job = get_or_404(con, 'trabajos', job_id)
    user = current_user()
    if not user or (user['rol'] != 'Administrador' and job['tecnico_id'] != user['id']):
        con.close()
        abort(403)
    return job


def following_number(con, table, prefix, suffix=''):
    number = con.execute(f'select count(*) from {table}').fetchone()[0] + 1
    while con.execute(f'select 1 from {table} where numero=?', (f'{prefix}{number:05d}{suffix}',)).fetchone():
        number += 1
    return f'{prefix}{number:05d}{suffix}'


def siguiente_numero(con):
    return following_number(con, 'cotizaciones', 'CN', '-C')


def quote_total(items, receipt='Boleta'):
    base = sum(float(item['cantidad']) * float(item['precio']) for item in items)
    return round(base * (1.18 if receipt == 'Factura' else 1), 2)


def as_text(value):
    return escape(str(value or '')).replace('\n', '<br/>')


def get_or_404(con, table, item_id):
    result = con.execute(f'select * from {table} where id=?', (item_id,)).fetchone()
    if result is None:
        abort(404)
    return result


@app.context_processor
def inject_globals():
    user = current_user()
    return {'empresa': EMPRESA, 'today': date.today().isoformat(), 'estados_trabajo': ESTADOS_TRABAJO, 'tipos_trabajo': TIPOS_TRABAJO, 'prioridades': PRIORIDADES, 'current_user': user, 'es_admin': bool(user and user['rol'] == 'Administrador')}


@app.before_request
def require_access():
    endpoint = request.endpoint
    if endpoint in ('login', 'static', 'health') or endpoint is None:
        return None
    user = current_user()
    if not user:
        session.clear()
        return redirect(url_for('login'))
    admin_only = {'cotizaciones', 'nueva', 'editar', 'guardar', 'eliminar', 'productos', 'catalogo', 'clientes', 'cliente_form', 'cliente_eliminar', 'pdf', 'usuarios', 'usuario_form', 'usuario_eliminar', 'trabajo_eliminar'}
    if endpoint in admin_only and user['rol'] != 'Administrador':
        abort(403)
    return None


@app.route('/acceso', methods=['GET', 'POST'])
def login():
    if current_user():
        return redirect(url_for('index' if is_admin() else 'trabajos'))
    if request.method == 'POST':
        username = request.form.get('usuario', '').strip().lower()
        password = request.form.get('clave', '')
        con = db()
        user = con.execute('select * from usuarios where lower(usuario)=?', (username,)).fetchone()
        if user and user['activo'] and verify_password(password, user['clave_hash']):
            session.clear()
            session['usuario_id'] = user['id']
            register_activity(con, 'Accesos', f"{user['nombre']} inició sesión como {user['rol']}")
            con.commit()
            con.close()
            return redirect(url_for('index' if user['rol'] == 'Administrador' else 'trabajos'))
        con.close()
        flash('Usuario o contraseña incorrectos, o cuenta desactivada.', 'error')
    return render_template('login.html')


@app.route('/salir')
def logout():
    session.clear()
    return redirect(url_for('login'))


@app.route('/health')
def health():
    con = db()
    con.execute('select 1').fetchone()
    con.close()
    return jsonify({'status': 'ok'}), 200


@app.route('/evidencias/<path:filename>')
def evidencia_archivo(filename):
    con = db()
    photo = con.execute('select * from fotos where archivo=?', (filename,)).fetchone()
    if not photo:
        con.close()
        abort(404)
    ensure_job_access(con, photo['trabajo_id'])
    con.close()
    return send_from_directory(UPLOADS, filename)


@app.route('/usuarios')
def usuarios():
    con = db()
    rows = con.execute('''select u.*,(select count(*) from trabajos t where t.tecnico_id=u.id) trabajos_asignados from usuarios u order by case when u.rol='Administrador' then 0 else 1 end,u.nombre''').fetchall()
    con.close()
    return render_template('usuarios/list.html', rows=rows)


@app.route('/usuarios/nuevo', methods=['GET', 'POST'])
@app.route('/usuarios/<int:id>/editar', methods=['GET', 'POST'])
def usuario_form(id=None):
    con = db()
    user = get_or_404(con, 'usuarios', id) if id else None
    if request.method == 'POST':
        form = request.form
        username = form.get('usuario', '').strip().lower()
        password = form.get('clave', '')
        role = form.get('rol', 'Tecnico')
        active = 1 if form.get('activo') == '1' else 0
        if not username or (not id and len(password) < 6) or (password and len(password) < 6):
            con.close()
            flash('El usuario es obligatorio y la contraseña debe tener al menos 6 caracteres.', 'error')
            return render_template('usuarios/form.html', user=user)
        duplicate = con.execute('select id from usuarios where lower(usuario)=? and id<>?', (username, id or 0)).fetchone()
        if duplicate:
            con.close()
            flash('El nombre de usuario ya existe.', 'error')
            return render_template('usuarios/form.html', user=user)
        if id and id == session.get('usuario_id') and (role != 'Administrador' or not active):
            con.close()
            flash('No puedes desactivar tu propia cuenta ni quitarte el perfil administrador.', 'error')
            return render_template('usuarios/form.html', user=user)
        values = (form.get('nombre', '').strip(), username, form.get('correo', '').strip(), form.get('telefono', '').strip(), role, active)
        if id:
            con.execute('update usuarios set nombre=?,usuario=?,correo=?,telefono=?,rol=?,activo=? where id=?', values + (id,))
            if password:
                con.execute('update usuarios set clave_hash=? where id=?', (hash_password(password), id))
        else:
            con.execute('insert into usuarios(nombre,usuario,correo,telefono,rol,activo,clave_hash,creado) values(?,?,?,?,?,?,?,?)', values + (hash_password(password), datetime.now().isoformat(timespec='seconds')))
        register_activity(con, 'Usuarios', f"Usuario {username} guardado con perfil {role}")
        con.commit()
        con.close()
        flash('Usuario guardado correctamente.', 'ok')
        return redirect(url_for('usuarios'))
    con.close()
    return render_template('usuarios/form.html', user=user)


@app.route('/usuarios/<int:id>/eliminar', methods=['POST'])
def usuario_eliminar(id):
    if id == session.get('usuario_id'):
        flash('No puedes eliminar tu propia cuenta.', 'error')
        return redirect(url_for('usuarios'))
    con = db()
    user = get_or_404(con, 'usuarios', id)
    con.execute('update trabajos set tecnico_id=null where tecnico_id=?', (id,))
    con.execute('delete from usuarios where id=?', (id,))
    register_activity(con, 'Usuarios', f"Usuario {user['usuario']} eliminado")
    con.commit()
    con.close()
    flash('Usuario eliminado.', 'ok')
    return redirect(url_for('usuarios'))


@app.route('/')
def index():
    if not is_admin():
        return redirect(url_for('trabajos'))
    con = db()
    quote_rows = con.execute("select c.*,coalesce(sum(i.cantidad*i.precio),0)*case when c.tipo_comprobante='Factura' then 1.18 else 1 end total from cotizaciones c left join items i on i.cotizacion_id=c.id group by c.id order by c.id desc limit 6").fetchall()
    jobs = con.execute('select * from trabajos order by id desc limit 6').fetchall()
    metrics = {
        'clientes': con.execute('select count(*) from clientes').fetchone()[0],
        'cotizaciones': con.execute('select count(*) from cotizaciones').fetchone()[0],
        'trabajos_activos': con.execute("select count(*) from trabajos where estado not in ('Finalizado','Entregado')").fetchone()[0],
        'informes': con.execute('select count(*) from informes').fetchone()[0],
        'fotos': con.execute('select count(*) from fotos').fetchone()[0],
        'facturado': con.execute("select coalesce(sum(s.total),0) from (select coalesce(sum(i.cantidad*i.precio),0)*case when c.tipo_comprobante='Factura' then 1.18 else 1 end total from cotizaciones c left join items i on i.cotizacion_id=c.id where c.estado='Aprobada' group by c.id) s").fetchone()[0],
    }
    recent = con.execute('select * from actividades order by id desc limit 8').fetchall()
    con.close()
    return render_template('dashboard.html', metrics=metrics, quotes=quote_rows, jobs=jobs, recent=recent)


@app.route('/cotizaciones')
def cotizaciones():
    con = db()
    rows = con.execute("select c.*,coalesce(sum(i.cantidad*i.precio),0)*case when c.tipo_comprobante='Factura' then 1.18 else 1 end total from cotizaciones c left join items i on i.cotizacion_id=c.id group by c.id order by c.id desc").fetchall()
    con.close()
    return render_template('index.html', rows=rows)


@app.route('/nueva')
def nueva():
    con = db()
    number = siguiente_numero(con)
    clients = con.execute('select * from clientes order by nombre').fetchall()
    con.close()
    return render_template('form.html', q=None, items=[], numero=number, hoy=date.today().isoformat(), clients=clients)


@app.route('/editar/<int:id>')
def editar(id):
    con = db()
    quote = get_or_404(con, 'cotizaciones', id)
    items = con.execute('select * from items where cotizacion_id=? order by id', (id,)).fetchall()
    clients = con.execute('select * from clientes order by nombre').fetchall()
    con.close()
    return render_template('form.html', q=quote, items=items, numero=quote['numero'], hoy=quote['fecha'], clients=clients)


@app.route('/guardar', methods=['POST'])
def guardar():
    form = request.form
    con = db()
    client_id = form.get('cliente_id') or None
    values = (form['numero'], form['fecha'], form['cliente'], form.get('atencion', ''), form.get('telefono', ''), form.get('referencia', ''), form.get('garantia', '1 año'), int(form.get('validez', 30)), form.get('entrega_equipos', ''), form.get('entrega_instalacion', ''), form.get('asistencia', '5x7x365'), form.get('observaciones', ''), form.get('forma_pago', '100% contra entrega'), form.get('estado', 'Borrador'), 'Cotización', form.get('cliente_ruc', ''), form.get('cliente_direccion', ''), form.get('numero_factura', ''), form.get('tipo_comprobante', 'Boleta'), client_id)
    quote_id = form.get('id')
    if quote_id:
        con.execute('''update cotizaciones set numero=?,fecha=?,cliente=?,atencion=?,telefono=?,referencia=?,garantia=?,validez=?,entrega_equipos=?,entrega_instalacion=?,asistencia=?,observaciones=?,forma_pago=?,estado=?,tipo_documento=?,cliente_ruc=?,cliente_direccion=?,numero_factura=?,tipo_comprobante=?,cliente_id=? where id=?''', values + (quote_id,))
        con.execute('delete from items where cotizacion_id=?', (quote_id,))
    else:
        cursor = con.execute('''insert into cotizaciones(numero,fecha,cliente,atencion,telefono,referencia,garantia,validez,entrega_equipos,entrega_instalacion,asistencia,observaciones,forma_pago,estado,tipo_documento,cliente_ruc,cliente_direccion,numero_factura,tipo_comprobante,cliente_id,creado) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', values + (datetime.now().isoformat(timespec='seconds'),))
        quote_id = cursor.lastrowid
    lists = [form.getlist(name) for name in ('codigo[]', 'descripcion[]', 'marca[]', 'clasificacion[]', 'unidad[]', 'cantidad[]', 'precio[]')]
    for code, description, brand, category, unit, amount, price in zip(*lists):
        if description.strip():
            con.execute('insert into items(cotizacion_id,codigo,descripcion,marca,clasificacion,unidad,cantidad,precio) values(?,?,?,?,?,?,?,?)', (quote_id, code, description, brand, category, unit or 'UND', float(amount or 0), float(price or 0)))
    register_activity(con, 'Cotizaciones', f"Cotización {form['numero']} guardada para {form['cliente']}")
    con.commit()
    con.close()
    flash('Cotización guardada correctamente.', 'ok')
    return redirect(url_for('editar', id=quote_id))


@app.route('/eliminar/<int:id>', methods=['POST'])
def eliminar(id):
    con = db()
    quote = get_or_404(con, 'cotizaciones', id)
    con.execute('delete from cotizaciones where id=?', (id,))
    register_activity(con, 'Cotizaciones', f"Cotización {quote['numero']} eliminada")
    con.commit()
    con.close()
    flash('Cotización eliminada.', 'ok')
    return redirect(url_for('cotizaciones'))


@app.route('/api/productos')
def productos():
    term = '%' + request.args.get('q', '').strip() + '%'
    con = db()
    rows = con.execute('select * from productos where codigo like ? or descripcion like ? or marca like ? order by descripcion limit 30', (term, term, term)).fetchall()
    con.close()
    return jsonify([dict(row) for row in rows])


@app.route('/catalogo')
def catalogo():
    term = request.args.get('q', '').strip()
    con = db()
    pattern = '%' + term + '%'
    rows = con.execute('select * from productos where codigo like ? or descripcion like ? or marca like ? order by descripcion limit 150', (pattern, pattern, pattern)).fetchall()
    count = con.execute('select count(*) from productos').fetchone()[0]
    con.close()
    return render_template('catalogo.html', rows=rows, count=count, term=term)


@app.route('/clientes')
def clientes():
    con = db()
    rows = con.execute('''select c.*,(select count(*) from trabajos t where t.cliente_id=c.id) trabajos,(select count(*) from cotizaciones q where q.cliente_id=c.id) cotizaciones from clientes c order by c.nombre''').fetchall()
    con.close()
    return render_template('clientes/list.html', rows=rows)


@app.route('/clientes/nuevo', methods=['GET', 'POST'])
@app.route('/clientes/<int:id>/editar', methods=['GET', 'POST'])
def cliente_form(id=None):
    con = db()
    client = get_or_404(con, 'clientes', id) if id else None
    if request.method == 'POST':
        form = request.form
        values = (form['nombre'], form.get('ruc', ''), form.get('contacto', ''), form.get('telefono', ''), form.get('correo', ''), form.get('direccion', ''), form.get('ciudad', 'Cajamarca'), form.get('notas', ''))
        if id:
            con.execute('update clientes set nombre=?,ruc=?,contacto=?,telefono=?,correo=?,direccion=?,ciudad=?,notas=? where id=?', values + (id,))
        else:
            con.execute('insert into clientes(nombre,ruc,contacto,telefono,correo,direccion,ciudad,notas,creado) values(?,?,?,?,?,?,?,?,?)', values + (datetime.now().isoformat(timespec='seconds'),))
        register_activity(con, 'Clientes', f"Cliente {form['nombre']} actualizado")
        con.commit()
        con.close()
        flash('Cliente guardado correctamente.', 'ok')
        return redirect(url_for('clientes'))
    con.close()
    return render_template('clientes/form.html', client=client)


@app.route('/clientes/<int:id>/eliminar', methods=['POST'])
def cliente_eliminar(id):
    con = db()
    client = get_or_404(con, 'clientes', id)
    con.execute('delete from clientes where id=?', (id,))
    register_activity(con, 'Clientes', f"Cliente {client['nombre']} eliminado")
    con.commit()
    con.close()
    flash('Cliente eliminado.', 'ok')
    return redirect(url_for('clientes'))


@app.route('/trabajos')
def trabajos():
    con = db()
    user = current_user()
    query = '''select t.*,u.nombre tecnico_nombre,(select count(*) from informes i where i.trabajo_id=t.id) informes,(select count(*) from fotos f where f.trabajo_id=t.id) fotos from trabajos t left join usuarios u on u.id=t.tecnico_id'''
    if user['rol'] == 'Administrador':
        rows = con.execute(query + ' order by t.id desc').fetchall()
    else:
        rows = con.execute(query + ' where t.tecnico_id=? order by t.id desc', (user['id'],)).fetchall()
    con.close()
    return render_template('trabajos/list.html', rows=rows)


@app.route('/trabajos/nuevo', methods=['GET', 'POST'])
@app.route('/trabajos/<int:id>/editar', methods=['GET', 'POST'])
def trabajo_form(id=None):
    con = db()
    user = current_user()
    if not id and user['rol'] != 'Administrador':
        con.close()
        abort(403)
    job = ensure_job_access(con, id) if id else None
    quote_id = request.args.get('cotizacion_id')
    linked_quote = get_or_404(con, 'cotizaciones', quote_id) if quote_id else None
    if request.method == 'POST':
        form = request.form
        client_id = form.get('cliente_id') or None
        client = get_or_404(con, 'clientes', client_id) if client_id else None
        client_name = client['nombre'] if client else form.get('cliente_nombre', '')
        status = form.get('estado', 'Programado')
        progress = int(form.get('avance') or (100 if status in ('Finalizado', 'Entregado') else 0))
        if status in ('Finalizado', 'Entregado'):
            progress = 100
        selected_quote_id = form.get('cotizacion_id') or None
        budget = float(form.get('presupuesto') or 0)
        if selected_quote_id and not budget:
            selected_quote = get_or_404(con, 'cotizaciones', selected_quote_id)
            selected_items = con.execute('select * from items where cotizacion_id=? order by id', (selected_quote_id,)).fetchall()
            budget = quote_total(selected_items, selected_quote['tipo_comprobante'])
        technician_id = (form.get('tecnico_id') or None) if user['rol'] == 'Administrador' else job['tecnico_id']
        technician = get_or_404(con, 'usuarios', technician_id) if technician_id else None
        responsible = technician['nombre'] if technician else form.get('responsable', '')
        values = (form['numero'], form['titulo'], client_id, client_name, form.get('tipo', 'Videovigilancia'), status, form.get('prioridad', 'Media'), responsible, form.get('ubicacion', ''), form.get('fecha_inicio', ''), form.get('fecha_fin', ''), max(0, min(100, progress)), form.get('descripcion', ''), form.get('alcance', ''), selected_quote_id, budget, technician_id)
        if id:
            con.execute('''update trabajos set numero=?,titulo=?,cliente_id=?,cliente_nombre=?,tipo=?,estado=?,prioridad=?,responsable=?,ubicacion=?,fecha_inicio=?,fecha_fin=?,avance=?,descripcion=?,alcance=?,cotizacion_id=?,presupuesto=?,tecnico_id=? where id=?''', values + (id,))
            job_id = id
        else:
            cursor = con.execute('''insert into trabajos(numero,titulo,cliente_id,cliente_nombre,tipo,estado,prioridad,responsable,ubicacion,fecha_inicio,fecha_fin,avance,descripcion,alcance,cotizacion_id,presupuesto,tecnico_id,creado) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', values + (datetime.now().isoformat(timespec='seconds'),))
            job_id = cursor.lastrowid
        register_activity(con, 'Trabajos', f"Orden {form['numero']}: {form['titulo']}")
        con.commit()
        con.close()
        flash('Trabajo guardado correctamente.', 'ok')
        return redirect(url_for('trabajo_detalle', id=job_id))
    if user['rol'] == 'Administrador':
        clients = con.execute('select * from clientes order by nombre').fetchall()
    else:
        clients = con.execute('select * from clientes where id=?', (job['cliente_id'],)).fetchall() if job['cliente_id'] else []
    quote_query = """select c.id,c.numero,c.cliente,c.cliente_id,c.referencia,c.tipo_comprobante,
        round(coalesce(sum(i.cantidad*i.precio),0)*case when c.tipo_comprobante='Factura' then 1.18 else 1 end,2) total
        from cotizaciones c left join items i on i.cotizacion_id=c.id"""
    if user['rol'] == 'Administrador':
        quotes = con.execute(quote_query + ' group by c.id order by c.id desc').fetchall()
    else:
        quotes = con.execute(quote_query + ' where c.id=? group by c.id', (job['cotizacion_id'],)).fetchall() if job['cotizacion_id'] else []
    technicians = con.execute("select id,nombre,usuario from usuarios where rol='Tecnico' and activo=1 order by nombre").fetchall()
    number = job['numero'] if job else following_number(con, 'trabajos', 'OT-')
    con.close()
    return render_template('trabajos/form.html', job=job, clients=clients, quotes=quotes, linked_quote=linked_quote, number=number, technicians=technicians)


@app.route('/trabajos/<int:id>')
def trabajo_detalle(id):
    con = db()
    job = ensure_job_access(con, id)
    reports = con.execute('select * from informes where trabajo_id=? order by id desc', (id,)).fetchall()
    photos = con.execute('select * from fotos where trabajo_id=? order by id desc', (id,)).fetchall()
    quote = get_or_404(con, 'cotizaciones', job['cotizacion_id']) if job['cotizacion_id'] else None
    con.close()
    return render_template('trabajos/detail.html', job=job, reports=reports, photos=photos, quote=quote)


@app.route('/trabajos/<int:id>/eliminar', methods=['POST'])
def trabajo_eliminar(id):
    con = db()
    job = get_or_404(con, 'trabajos', id)
    photo_rows = con.execute('select archivo from fotos where trabajo_id=?', (id,)).fetchall()
    for photo in photo_rows:
        (UPLOADS / photo['archivo']).unlink(missing_ok=True)
    con.execute('delete from trabajos where id=?', (id,))
    register_activity(con, 'Trabajos', f"Orden {job['numero']} eliminada")
    con.commit()
    con.close()
    flash('Trabajo eliminado.', 'ok')
    return redirect(url_for('trabajos'))


@app.route('/trabajos/<int:id>/fotos', methods=['POST'])
def subir_fotos(id):
    con = db()
    job = ensure_job_access(con, id)
    files = request.files.getlist('fotos')
    saved = 0
    for file in files:
        if not file or not file.filename:
            continue
        extension = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
        if extension not in ALLOWED_IMAGES:
            continue
        filename = f"{id}_{uuid.uuid4().hex}.{extension}"
        file.save(UPLOADS / filename)
        con.execute('''insert into fotos(trabajo_id,informe_id,archivo,nombre_original,ubicacion,descripcion,etapa,creado) values(?,?,?,?,?,?,?,?)''', (id, request.form.get('informe_id') or None, filename, file.filename, request.form.get('ubicacion', ''), request.form.get('descripcion', ''), request.form.get('etapa', 'Durante'), datetime.now().isoformat(timespec='seconds')))
        saved += 1
    if saved:
        register_activity(con, 'Evidencias', f"{saved} foto(s) añadidas a {job['numero']}")
    con.commit()
    con.close()
    flash(f'{saved} fotografía(s) cargada(s) correctamente.', 'ok' if saved else 'error')
    return redirect(url_for('trabajo_detalle', id=id))


@app.route('/fotos/<int:id>/eliminar', methods=['POST'])
def foto_eliminar(id):
    con = db()
    photo = get_or_404(con, 'fotos', id)
    job_id = photo['trabajo_id']
    ensure_job_access(con, job_id)
    (UPLOADS / photo['archivo']).unlink(missing_ok=True)
    con.execute('delete from fotos where id=?', (id,))
    con.commit()
    con.close()
    flash('Fotografía eliminada.', 'ok')
    return redirect(url_for('trabajo_detalle', id=job_id))


@app.route('/informes')
def informes():
    con = db()
    user = current_user()
    query = '''select i.*,t.numero trabajo_numero,t.titulo trabajo_titulo,t.cliente_nombre from informes i join trabajos t on t.id=i.trabajo_id'''
    if user['rol'] == 'Administrador':
        rows = con.execute(query + ' order by i.id desc').fetchall()
    else:
        rows = con.execute(query + ' where t.tecnico_id=? order by i.id desc', (user['id'],)).fetchall()
    con.close()
    return render_template('informes/list.html', rows=rows)


@app.route('/trabajos/<int:trabajo_id>/informes/nuevo', methods=['GET', 'POST'])
@app.route('/informes/<int:id>/editar', methods=['GET', 'POST'])
def informe_form(trabajo_id=None, id=None):
    con = db()
    report = get_or_404(con, 'informes', id) if id else None
    if report:
        trabajo_id = report['trabajo_id']
    job = ensure_job_access(con, trabajo_id)
    if request.method == 'POST':
        form = request.form
        values = (trabajo_id, form['numero'], form['titulo'], form.get('fecha', date.today().isoformat()), form.get('tecnico', ''), form.get('tipo', 'Informe técnico'), form.get('objetivo', ''), form.get('actividades', ''), form.get('equipos', ''), form.get('pruebas', ''), form.get('hallazgos', ''), form.get('conclusiones', ''), form.get('recomendaciones', ''), form.get('mantenimiento', ''))
        if id:
            con.execute('''update informes set trabajo_id=?,numero=?,titulo=?,fecha=?,tecnico=?,tipo=?,objetivo=?,actividades=?,equipos=?,pruebas=?,hallazgos=?,conclusiones=?,recomendaciones=?,mantenimiento=? where id=?''', values + (id,))
        else:
            con.execute('''insert into informes(trabajo_id,numero,titulo,fecha,tecnico,tipo,objetivo,actividades,equipos,pruebas,hallazgos,conclusiones,recomendaciones,mantenimiento,creado) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', values + (datetime.now().isoformat(timespec='seconds'),))
        register_activity(con, 'Informes', f"Informe {form['numero']} generado para {job['numero']}")
        con.commit()
        con.close()
        flash('Informe técnico guardado correctamente.', 'ok')
        return redirect(url_for('trabajo_detalle', id=trabajo_id))
    number = report['numero'] if report else following_number(con, 'informes', 'INF-')
    con.close()
    return render_template('informes/form.html', report=report, job=job, number=number)


@app.route('/informes/<int:id>/eliminar', methods=['POST'])
def informe_eliminar(id):
    con = db()
    report = get_or_404(con, 'informes', id)
    job_id = report['trabajo_id']
    ensure_job_access(con, job_id)
    con.execute('delete from informes where id=?', (id,))
    register_activity(con, 'Informes', f"Informe {report['numero']} eliminado")
    con.commit()
    con.close()
    flash('Informe eliminado.', 'ok')
    return redirect(url_for('trabajo_detalle', id=job_id))


@app.route('/agenda')
def agenda():
    year = int(request.args.get('year', date.today().year))
    month = int(request.args.get('month', date.today().month))
    first = date(year, month, 1)
    previous = date(year - 1 if month == 1 else year, 12 if month == 1 else month - 1, 1)
    following = date(year + 1 if month == 12 else year, 1 if month == 12 else month + 1, 1)
    months = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']
    con = db()
    user = current_user()
    if user['rol'] == 'Administrador':
        jobs = con.execute("select * from trabajos where substr(fecha_inicio,1,7)=? or substr(fecha_fin,1,7)=? order by fecha_inicio", (first.strftime('%Y-%m'), first.strftime('%Y-%m'))).fetchall()
    else:
        jobs = con.execute("select * from trabajos where tecnico_id=? and (substr(fecha_inicio,1,7)=? or substr(fecha_fin,1,7)=?) order by fecha_inicio", (user['id'], first.strftime('%Y-%m'), first.strftime('%Y-%m'))).fetchall()
    con.close()
    by_day = {}
    for job in jobs:
        if job['fecha_inicio'] and job['fecha_inicio'].startswith(first.strftime('%Y-%m')):
            by_day.setdefault(int(job['fecha_inicio'][-2:]), []).append(job)
        if job['fecha_fin'] and job['fecha_fin'].startswith(first.strftime('%Y-%m')) and job['fecha_fin'] != job['fecha_inicio']:
            by_day.setdefault(int(job['fecha_fin'][-2:]), []).append(job)
    weeks = calendar.Calendar(firstweekday=0).monthdayscalendar(year, month)
    return render_template('agenda.html', year=year, month=month, month_name=months[month - 1].capitalize(), weeks=weeks, by_day=by_day, previous=previous, following=following)


@app.route('/pdf/<int:id>')
def pdf(id):
    con = db()
    quote = get_or_404(con, 'cotizaciones', id)
    items = con.execute('select * from items where cotizacion_id=? order by id', (id,)).fetchall()
    con.close()
    return send_file(io.BytesIO(crear_pdf(quote, items)), mimetype='application/pdf', as_attachment=True, download_name=f"Cotizacion_{quote['numero']}.pdf")


def pdf_styles():
    styles = getSampleStyleSheet()
    normal = ParagraphStyle('nesvel-normal', parent=styles['Normal'], fontName='Helvetica', fontSize=8.3, leading=10.5)
    small = ParagraphStyle('nesvel-small', parent=normal, fontSize=7, leading=8.5)
    white = ParagraphStyle('nesvel-white', parent=normal, textColor=colors.white, fontName='Helvetica-Bold')
    title = ParagraphStyle('nesvel-title', parent=normal, fontSize=14, leading=17, fontName='Helvetica-Bold', alignment=TA_CENTER, textColor=colors.HexColor('#17345b'))
    section = ParagraphStyle('nesvel-section', parent=normal, fontSize=9.5, leading=12, fontName='Helvetica-Bold', textColor=colors.HexColor('#17345b'), spaceBefore=8, spaceAfter=4)
    return normal, small, white, title, section


def pdf_header(normal):
    logo = Image(str(BASE / 'static' / 'img' / 'logo.png'), width=48 * mm, height=33.4 * mm)
    info = Paragraph(f"<b>{as_text(EMPRESA['nombre'])}</b><br/>{as_text(EMPRESA['direccion'])}<br/>{as_text(EMPRESA['ciudad'])}<br/>Cel. {as_text(EMPRESA['celular'])}<br/>RUC: {as_text(EMPRESA['ruc'])}<br/>{as_text(EMPRESA['correo'])}", normal)
    return Table([[logo, info]], colWidths=[55 * mm, 120 * mm], style=[('VALIGN', (0, 0), (-1, -1), 'MIDDLE')])


def pdf_footer(canvas, doc):
    canvas.saveState()
    canvas.setFont('Helvetica', 7)
    canvas.setFillColor(colors.grey)
    canvas.drawString(14 * mm, 7 * mm, EMPRESA['nombre'])
    canvas.drawRightString(A4[0] - 14 * mm, 7 * mm, f'Página {doc.page}')
    canvas.restoreState()


def crear_pdf(quote, items):
    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, rightMargin=14 * mm, leftMargin=14 * mm, topMargin=10 * mm, bottomMargin=12 * mm)
    normal, small, white, title, section = pdf_styles()
    receipt = quote['tipo_comprobante'] or 'Boleta'
    story = [pdf_header(normal), Spacer(1, 3 * mm), Paragraph(f"Cotización {as_text(quote['numero'])}", title), Spacer(1, 2 * mm)]
    client_extra = f"<br/>RUC/DNI: {as_text(quote['cliente_ruc'])}<br/>Dirección: {as_text(quote['cliente_direccion'])}" if quote['cliente_ruc'] or quote['cliente_direccion'] else ''
    header = Table([[Paragraph('<b>CLIENTE:</b>', white), Paragraph('<b>EMISOR:</b>', white)], [Paragraph(f"<b>{as_text(quote['cliente'])}</b>{client_extra}<br/>Atención: {as_text(quote['atencion'])}<br/>Teléfono: {as_text(quote['telefono'])}", normal), Paragraph(f"<b>{as_text(EMPRESA['nombre'])}</b><br/><b>REFERENCIA:</b> {as_text(quote['referencia'])}<br/><b>FECHA:</b> {as_text(quote['fecha'])}<br/><b>COMPROBANTE:</b> {as_text(receipt)}", normal)]], colWidths=[88 * mm, 88 * mm])
    header.setStyle(TableStyle([('BOX', (0, 0), (-1, -1), .5, colors.HexColor('#243b64')), ('INNERGRID', (0, 0), (-1, -1), .3, colors.HexColor('#9ca8ba')), ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#243b64')), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('PADDING', (0, 0), (-1, -1), 5)]))
    story += [header, Spacer(1, 3 * mm)]
    rows = [[Paragraph('<b>CÓDIGO</b>', white), Paragraph('<b>Descripción</b>', white), Paragraph('<b>U.M.</b>', white), Paragraph('<b>Cant.</b>', white), Paragraph('<b>P. Unit. S/.</b>', white), Paragraph('<b>Total S/.</b>', white)]]
    for item in items:
        subtotal = item['cantidad'] * item['precio']
        rows.append([Paragraph(as_text(item['codigo']), small), Paragraph(as_text(item['descripcion']), small), Paragraph(as_text(item['unidad'] or 'UND'), small), f"{item['cantidad']:g}", f"{item['precio']:,.2f}", f"{subtotal:,.2f}"])
    total = quote_total(items, receipt)
    rows.append(['', Paragraph('<b>TOTAL S/.</b>', normal), '', '', '', f'{total:,.2f}'])
    table = Table(rows, repeatRows=1, colWidths=[21 * mm, 78 * mm, 15 * mm, 14 * mm, 24 * mm, 24 * mm])
    table.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#243b64')), ('GRID', (0, 0), (-1, -1), .35, colors.HexColor('#77849a')), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('ALIGN', (3, 1), (-1, -1), 'RIGHT'), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#e9eef6')), ('SPAN', (1, -1), (4, -1)), ('ALIGN', (1, -1), (-1, -1), 'RIGHT'), ('FONTNAME', (5, -1), (5, -1), 'Helvetica-Bold'), ('PADDING', (0, 0), (-1, -1), 4)]))
    story += [table, Spacer(1, 3 * mm)]
    conditions = f"<b>IMPORTE TOTAL S/.: S/ {total:,.2f}</b><br/><b>Comprobante:</b> {as_text(receipt)}<br/><br/><b>Forma de pago:</b> {as_text(quote['forma_pago'])}<br/><b>Garantía:</b> {as_text(quote['garantia'])}<br/><br/><b>CONDICIONES GENERALES</b><br/>• Precios expresados en Soles.<br/>• Equipos: {as_text(quote['entrega_equipos'])}<br/>• Instalación: {as_text(quote['entrega_instalacion'])}<br/>• Validez de la oferta: {as_text(quote['validez'])} días<br/>• Asistencia Técnica Local: {as_text(quote['asistencia'])}<br/><br/><b>NOTAS / OBSERVACIONES</b><br/>{as_text(quote['observaciones'])}"
    story.append(Table([[Paragraph(conditions, normal)]], colWidths=[176 * mm], style=[('BOX', (0, 0), (-1, -1), .5, colors.HexColor('#243b64')), ('PADDING', (0, 0), (-1, -1), 7)]))
    story += [Spacer(1, 3 * mm), Paragraph('<b>INFORMACIÓN BANCARIA — NESVEL SOLUCIONES INTEGRALES S.R.L</b><br/>• CTA. CTE. SOLES, BANCO DE CRÉDITO DEL PERÚ<br/>Beneficiario: Nestor Velásquez Linares | N° Cuenta: 19370785285085 | CCI: 00219317078528508517<br/><br/>• CTA. CTE. SOLES, BBVA<br/>Beneficiario: Nestor Velásquez Linares | N° Cuenta: 0011-0814-0249005210 | CCI: 0118140002400521013', small), Spacer(1, 4 * mm), Paragraph('Atentamente,<br/><br/><b>Nestor Velásquez Linares</b><br/>Gerente General<br/>NESVEL SOLUCIONES INTEGRALES S.R.L', normal)]
    document.build(story, onFirstPage=pdf_footer, onLaterPages=pdf_footer)
    return output.getvalue()


@app.route('/informes/<int:id>/pdf')
def informe_pdf(id):
    con = db()
    report = get_or_404(con, 'informes', id)
    job = ensure_job_access(con, report['trabajo_id'])
    photos = con.execute('select * from fotos where trabajo_id=? and (informe_id=? or informe_id is null) order by id', (job['id'], id)).fetchall()
    con.close()
    return send_file(io.BytesIO(crear_informe_pdf(report, job, photos)), mimetype='application/pdf', as_attachment=True, download_name=f"Informe_{report['numero']}.pdf")


def crear_informe_pdf(report, job, photos):
    output = io.BytesIO()
    document = SimpleDocTemplate(output, pagesize=A4, rightMargin=16 * mm, leftMargin=16 * mm, topMargin=10 * mm, bottomMargin=14 * mm)
    normal, small, white, title, section = pdf_styles()
    story = [pdf_header(normal), Spacer(1, 4 * mm), Paragraph(as_text(report['tipo']).upper(), title), Spacer(1, 2 * mm), Paragraph(f"{as_text(report['numero'])} — {as_text(report['titulo'])}", ParagraphStyle('report-subtitle', parent=normal, alignment=TA_CENTER, fontName='Helvetica-Bold')), Spacer(1, 4 * mm)]
    meta = Table([[Paragraph('<b>CLIENTE</b>', white), Paragraph('<b>ORDEN DE TRABAJO</b>', white)], [Paragraph(as_text(job['cliente_nombre']), normal), Paragraph(f"{as_text(job['numero'])} — {as_text(job['titulo'])}", normal)], [Paragraph(f"<b>Ubicación:</b> {as_text(job['ubicacion'])}<br/><b>Fecha:</b> {as_text(report['fecha'])}", normal), Paragraph(f"<b>Técnico:</b> {as_text(report['tecnico'])}<br/><b>Especialidad:</b> {as_text(job['tipo'])}", normal)]], colWidths=[86 * mm, 86 * mm])
    meta.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#243b64')), ('GRID', (0, 0), (-1, -1), .4, colors.HexColor('#aab5c5')), ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('PADDING', (0, 0), (-1, -1), 6)]))
    story += [meta, Spacer(1, 3 * mm)]
    blocks = [('1. OBJETIVO', report['objetivo']), ('2. ACTIVIDADES REALIZADAS', report['actividades']), ('3. EQUIPOS Y MATERIALES', report['equipos']), ('4. PRUEBAS Y VALIDACIONES', report['pruebas']), ('5. HALLAZGOS', report['hallazgos']), ('6. CONCLUSIONES', report['conclusiones']), ('7. RECOMENDACIONES', report['recomendaciones']), ('8. PLAN DE MANTENIMIENTO', report['mantenimiento'])]
    for label, content in blocks:
        if content:
            story += [Paragraph(label, section), Paragraph(as_text(content), normal), Spacer(1, 2 * mm)]
    if photos:
        story += [Paragraph('9. EVIDENCIA FOTOGRÁFICA', section)]
        for index, photo in enumerate(photos, 1):
            image_path = UPLOADS / photo['archivo']
            if not image_path.exists():
                continue
            try:
                image = Image(str(image_path), width=130 * mm, height=85 * mm, kind='proportional')
                caption = Paragraph(f"<b>Foto {index} — {as_text(photo['etapa'])}</b><br/><b>Ubicación:</b> {as_text(photo['ubicacion'])}<br/>{as_text(photo['descripcion'])}", small)
                story += [KeepTogether([image, Spacer(1, 2 * mm), caption, Spacer(1, 5 * mm)])]
            except Exception:
                continue
    story += [Spacer(1, 8 * mm), Paragraph('<b>Responsable técnico:</b> ' + as_text(report['tecnico']), normal), Paragraph('<b>NESVEL SOLUCIONES INTEGRALES S.R.L</b>', normal)]
    document.build(story, onFirstPage=pdf_footer, onLaterPages=pdf_footer)
    return output.getvalue()


if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=True)
else:
    init_db()
