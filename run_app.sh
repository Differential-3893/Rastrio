#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$ROOT/.venv/bin/python"

unset QT_QPA_PLATFORM_PLUGIN_PATH
unset QT_PLUGIN_PATH
unset QT_QPA_PLATFORM

if [[ ! -x "$PYTHON" ]]; then
  echo ".venv was not found. Run ./setup_env.sh first." >&2
  exit 1
fi

if [[ "$($PYTHON -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" != "3.14" ]]; then
  echo "This project requires Python 3.14." >&2
  exit 1
fi
if [[ "$($PYTHON -c 'import platform; print(platform.machine())')" != "arm64" ]]; then
  echo "This project requires an arm64 Python interpreter." >&2
  exit 1
fi

# Keep FileProvider's hidden flag from making Qt's platform plug-ins invisible.
/usr/bin/chflags -R nohidden "$ROOT/.venv"

cd "$ROOT"
exec "$PYTHON" "$ROOT/app.py" "$@"
