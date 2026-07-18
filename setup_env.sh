#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BREW_BIN="$(command -v brew || true)"
export PIP_CACHE_DIR="$ROOT/.pip-cache"
export PIP_CONSTRAINT="$ROOT/requirements-lock.txt"
PINNED_PIP_VERSION="26.1.2"

if [[ -z "$BREW_BIN" ]]; then
  echo "Homebrew was not found. Install Homebrew and python@3.14 first." >&2
  exit 1
fi

PYTHON="$($BREW_BIN --prefix python@3.14)/bin/python3.14"
if [[ ! -x "$PYTHON" ]]; then
  echo "Homebrew Python 3.14 was not found." >&2
  echo "Install it with: brew install python@3.14" >&2
  exit 1
fi

if [[ ! -f "$PIP_CONSTRAINT" ]]; then
  echo "Dependency lock file was not found: $PIP_CONSTRAINT" >&2
  exit 1
fi

if [[ "$($PYTHON -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" != "3.14" ]]; then
  echo "The selected interpreter is not Python 3.14: $PYTHON" >&2
  exit 1
fi
if [[ "$($PYTHON -c 'import platform; print(platform.machine())')" != "arm64" ]]; then
  echo "Homebrew Python 3.14 must be an arm64 build on Apple Silicon: $PYTHON" >&2
  exit 1
fi

cd "$ROOT"
mkdir -p "$PIP_CACHE_DIR"
if [[ -d .venv ]]; then
  VENV_VERSION="$(.venv/bin/python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || true)"
  if [[ "$VENV_VERSION" != "3.14" ]]; then
    echo "The existing .venv does not use Python 3.14. Move it aside, then run this script again." >&2
    exit 1
  fi
  if [[ "$(.venv/bin/python -c 'import platform; print(platform.machine())')" != "arm64" ]]; then
    echo "The existing .venv is not arm64. Move it aside, then run this script again." >&2
    exit 1
  fi
else
  "$PYTHON" -m venv .venv
fi

.venv/bin/python -m pip install --upgrade "pip==$PINNED_PIP_VERSION"
.venv/bin/python -m pip install --requirement "$PIP_CONSTRAINT"
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python scripts/make_app_icon.py \
  assets/Rastrio-artwork-1024.png assets/Rastrio-1024.png
.venv/bin/python scripts/make_icns.py \
  assets/Rastrio-1024.png assets/Rastrio.icns
/usr/bin/chflags -R nohidden .venv

echo
echo "Environment setup is complete."
echo "Run: ./run_app.sh"
echo "Check: ./check_env.sh"
