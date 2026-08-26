#!/bin/bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$APP_DIR"

printf '\nNESVEL Business Suite · Instalación para macOS\n\n'

if ! command -v python3 >/dev/null 2>&1; then
  printf 'No se encontró Python 3. Instala Python 3.11 o superior desde https://www.python.org/downloads/macos/\n'
  read -r -p 'Presiona Enter para cerrar...' unused_input
  exit 1
fi

if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)'; then
  printf 'La versión de Python es antigua. Instala Python 3.11 o superior.\n'
  read -r -p 'Presiona Enter para cerrar...' unused_input
  exit 1
fi

if [ ! -x "$APP_DIR/.venv-mac/bin/python" ]; then
  printf 'Creando entorno virtual...\n'
  python3 -m venv "$APP_DIR/.venv-mac"
fi

printf 'Instalando dependencias del sistema...\n'
"$APP_DIR/.venv-mac/bin/python" -m pip install --upgrade pip
"$APP_DIR/.venv-mac/bin/python" -m pip install -r "$APP_DIR/requirements.txt"
printf '\nInstalación completada. Ahora abre Iniciar_Mac.command.\n'
read -r -p 'Presiona Enter para cerrar...' unused_input
