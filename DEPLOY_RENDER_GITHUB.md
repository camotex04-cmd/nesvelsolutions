# Publicar NESVEL Business Suite en GitHub y Render

El proyecto está preparado para desplegarse desde la raíz del repositorio. Incluye `gunicorn`, `Procfile`, `render.yaml`, comprobación de salud y almacenamiento persistente para SQLite y fotografías.

## 1. Subir el proyecto a GitHub

1. Crea un repositorio nuevo y privado en GitHub, por ejemplo `nesvel-business-suite`.
2. No agregues README, licencia ni `.gitignore` desde GitHub porque el proyecto ya los incluye.
3. Descomprime el ZIP y abre una terminal dentro de la carpeta `cotizador_nesvel`.
4. Ejecuta, reemplazando la URL por la de tu repositorio:

```bash
git init
git add .
git commit -m "NESVEL Business Suite listo para Render"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/nesvel-business-suite.git
git push -u origin main
```

También puedes usar **GitHub Desktop**: elige `Add Existing Repository`, selecciona la carpeta, publica el repositorio como privado y realiza `Push origin`.

## 2. Desplegar en Render con persistencia (recomendado)

1. En Render, selecciona **New > Blueprint**.
2. Conecta GitHub y elige el repositorio.
3. Render detectará automáticamente `render.yaml`.
4. Confirma la creación de `nesvel-business-suite`.
5. Espera a que finalicen el build y el despliegue.
6. Abre la URL `https://nesvel-business-suite.onrender.com` que Render asigne.
7. Ingresa con usuario `admin` y contraseña `admin123`, y cambia la contraseña inmediatamente.

La configuración recomendada usa un servicio Starter con un disco de 1 GB montado en `/var/data`. Allí se guardan `cotizaciones.db`, usuarios, órdenes de trabajo, informes y fotografías. El disco evita que se pierdan los datos al volver a desplegar.

## 3. Si configuras el servicio manualmente

- Runtime: `Python 3`
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120`
- Health Check Path: `/health`
- Variable `SECRET_KEY`: una cadena larga y aleatoria
- Variable `DATA_DIR`: `/var/data`
- Persistent Disk Mount Path: `/var/data`
- Disk Size: `1 GB`

## 4. Plan gratuito: solo para demostración

Render Free no permite discos persistentes. El sistema puede iniciar, pero las cotizaciones nuevas, usuarios, órdenes y fotografías podrían desaparecer después de un reinicio o despliegue. Para trabajo real usa el servicio con disco persistente.

## 5. Actualizaciones posteriores

Después de modificar archivos:

```bash
git add .
git commit -m "Actualizar NESVEL Business Suite"
git push
```

Render volverá a desplegar el sistema automáticamente. La base y las fotografías permanecerán en `/var/data`.

## Solución del error de Gunicorn

El error `gunicorn: command not found` queda corregido porque `gunicorn==23.0.0` está incluido en `requirements.txt` y Render lo instalará durante el build.
