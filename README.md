# NESVEL Business Suite

Sistema profesional desarrollado en Flask para gestionar clientes, cotizaciones, órdenes de trabajo, informes técnicos, evidencias fotográficas y agenda de operaciones.

## Funciones

- Inicio de sesión seguro con perfiles Administrador y Técnico.
- El administrador crea usuarios, cambia contraseñas, activa/desactiva accesos y asigna órdenes.
- Cada técnico únicamente ve y modifica sus órdenes, informes y evidencias asignados.
- Panel ejecutivo con métricas, trabajos activos, cotizaciones aprobadas y actividad reciente.
- Clientes con RUC, contactos, teléfono, correo y dirección.
- Cotizaciones con comprobante boleta o factura, catálogo de 1.006 productos, unidades de medida y productos ordenables.
- La opción factura agrega el 18 % al monto final; el PDF no muestra texto sobre IGV.
- Órdenes de trabajo para videovigilancia, redes, MikroTik, fibra, mantenimiento y soporte.
- Responsable, fechas, ubicación, prioridad, presupuesto, estado y porcentaje de avance.
- Al seleccionar una cotización en un trabajo, se cargan automáticamente su cliente y monto.
- Diseño adaptable a celulares y tabletas con navegación móvil y controles táctiles.
- Informes técnicos con objetivos, actividades, equipos, pruebas, hallazgos, conclusiones y mantenimiento.
- Carga múltiple de fotografías por etapa, ubicación y descripción.
- Informes técnicos en PDF con fotografías incorporadas.
- Agenda mensual de instalaciones, mantenimientos y entregas.
- Catálogo de productos y registro de actividad.

## Instalación en Windows

1. Instala Python 3.11 o superior.
2. Descomprime el proyecto.
3. Ejecuta `instalar.bat` una sola vez.
4. Ejecuta `iniciar.bat`.
5. Abre http://127.0.0.1:5000
6. Accede con usuario `admin` y contraseña `admin123`. Cambia esta contraseña desde Usuarios y accesos.

El proyecto incluye `cotizaciones.db` con los 1.006 productos cargados desde la base de datos proporcionada. Las fotografías se guardan en `static/uploads/trabajos`. Si ya tienes una base anterior, el sistema la actualiza automáticamente sin borrar las cotizaciones.
