#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BREW_BIN="$(command -v brew || true)"
export PIP_CACHE_DIR="$ROOT/.pip-cache"
export PIP_CONSTRAINT="$ROOT/requirements-lock.txt"
PINNED_PIP_VERSION="26.1.2"
SOURCE_CACHE="${RASTRIO_SOURCE_CACHE:-$PIP_CACHE_DIR/source-archives}"
SOURCE_OFFLINE="${RASTRIO_SOURCE_OFFLINE:-0}"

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
FILTERED_LOCK="$(mktemp "${TMPDIR:-/private/tmp}/Rastrio-lock.XXXXXX")"
cleanup() {
  rm -f "$FILTERED_LOCK"
}
trap cleanup EXIT
.venv/bin/python - "$PIP_CONSTRAINT" "$FILTERED_LOCK" <<'PY'
from pathlib import Path
import re
import sys

source = Path(sys.argv[1])
destination = Path(sys.argv[2])
lines: list[str] = []
for raw_line in source.read_text(encoding="utf-8").splitlines():
    line = raw_line.strip()
    if line and not line.startswith("#") and "==" in line:
        name = line.split("==", 1)[0]
        normalized = re.sub(r"[-_.]+", "-", name).lower()
        if normalized == "pymupdf":
            continue
    lines.append(raw_line)
destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
.venv/bin/python -m pip install --requirement "$FILTERED_LOCK"
SOURCE_BUILD_ARGS=(--cache-directory "$SOURCE_CACHE")
if [[ "$SOURCE_OFFLINE" == "1" ]]; then
  SOURCE_BUILD_ARGS+=(--offline)
elif [[ "$SOURCE_OFFLINE" != "0" ]]; then
  echo "RASTRIO_SOURCE_OFFLINE must be 0 or 1." >&2
  exit 1
fi
.venv/bin/python scripts/install_pymupdf_from_source.py "${SOURCE_BUILD_ARGS[@]}"
# Remove the pre-0.4 macOS-specific distribution metadata before installing
# the platform-neutral package name into an existing developer environment.
if .venv/bin/python -m pip show rastrio-macos >/dev/null 2>&1; then
  .venv/bin/python -m pip uninstall --yes rastrio-macos
fi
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
