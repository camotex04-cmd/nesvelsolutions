#!/bin/bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"

printf '\nNESVEL Business Suite · Inicio en macOS\n\n'

if ! command -v python3 >/dev/null 2>&1; then
  printf 'No se encontró Python 3. Instálalo desde https://www.python.org/downloads/macos/\n'
  read -r -p 'Presiona Enter para cerrar...' unused_input
  exit 1
fi

if [ ! -x "$APP_DIR/.venv-mac/bin/python" ]; then
  printf 'Primera ejecución: creando entorno e instalando dependencias...\n'
  python3 -m venv "$APP_DIR/.venv-mac"
  "$APP_DIR/.venv-mac/bin/python" -m pip install --upgrade pip
  "$APP_DIR/.venv-mac/bin/python" -m pip install -r "$APP_DIR/requirements.txt"
fi

PYTHON_BIN="$APP_DIR/.venv-mac/bin/python"
if ! "$PYTHON_BIN" -c 'import flask, reportlab' >/dev/null 2>&1; then
  printf 'Completando instalación de dependencias...\n'
  "$PYTHON_BIN" -m pip install -r "$APP_DIR/requirements.txt"
fi

if "$PYTHON_BIN" -c 'import socket,sys; s=socket.socket(); s.settimeout(0.5); result=s.connect_ex(("127.0.0.1",5000)); s.close(); sys.exit(0 if result==0 else 1)' >/dev/null 2>&1; then
  printf 'El sistema ya está iniciado. Abriendo el navegador...\n'
  open 'http://127.0.0.1:5000'
  exit 0
fi

( sleep 2 && open 'http://127.0.0.1:5000' ) &
printf 'Sistema disponible en http://127.0.0.1:5000\n'
printf 'Mantén esta ventana abierta mientras utilizas NESVEL.\n\n'
exec "$PYTHON_BIN" "$APP_DIR/app.py"
