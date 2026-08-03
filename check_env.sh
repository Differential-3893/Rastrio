#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$ROOT/.venv/bin/python"
export PIP_CACHE_DIR="$ROOT/.pip-cache"
LOCK_FILE="$ROOT/requirements-lock.txt"

if [[ ! -x "$PYTHON" ]]; then
  echo ".venv was not found. Run ./setup_env.sh first." >&2
  exit 1
fi
if [[ ! -f "$LOCK_FILE" ]]; then
  echo "Dependency lock file was not found: $LOCK_FILE" >&2
  exit 1
fi

# FileProvider can propagate UF_HIDDEN from the dot-prefixed virtual environment
# to Qt's plug-ins. Qt then skips those files while discovering a platform.
/usr/bin/chflags -R nohidden "$ROOT/.venv"

cd "$ROOT"
mkdir -p "$PIP_CACHE_DIR"
echo "Python executable: $PYTHON"
"$PYTHON" --version
"$PYTHON" - <<'PY'
import platform
import sys

if sys.version_info[:2] != (3, 14):
    raise SystemExit("Expected Python 3.14.")
if platform.machine() != "arm64":
    raise SystemExit("Expected an arm64 Python interpreter.")

import PIL
import PySide6
import pymupdf
import pptx
from importlib.metadata import version
from packaging.version import Version
from pathlib import Path
import tomllib

from rastrio_app import __version__

expected_pdf_engine = ("1.28.0", "1.28.0")
expected_mupdf_location = "../../mupdf/mupdf-1.28.0-source"
if pymupdf.version[:2] != expected_pdf_engine:
    raise SystemExit(
        "Unexpected PyMuPDF/MuPDF versions: "
        f"{pymupdf.version[:2]!r}; expected {expected_pdf_engine!r}"
    )
if pymupdf.mupdf_location != expected_mupdf_location:
    raise SystemExit(
        "Unexpected PyMuPDF build provenance: "
        f"{pymupdf.mupdf_location!r}; expected {expected_mupdf_location!r}"
    )

project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
project_version = project["project"]["version"]
installed_version = version("rastrio-desktop")
if (
    __version__ != project_version
    or Version(installed_version) != Version(project_version)
):
    raise SystemExit(
        "Version mismatch: "
        f"package={__version__}, pyproject={project_version}, "
        f"installed={installed_version}"
    )

print(f"Pillow {PIL.__version__}")
print(f"PyMuPDF {pymupdf.version[0]} / MuPDF {pymupdf.version[1]}")
print(f"PySide6 {PySide6.__version__}")
print(f"python-pptx {pptx.__version__}")
print(f"Rastrio {project_version}")
print("Required imports: OK")
PY

"$PYTHON" -m pip check
"$PYTHON" - "$LOCK_FILE" <<'PY'
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys

lock_file = Path(sys.argv[1])
expected: dict[str, str] = {}
for raw_line in lock_file.read_text(encoding="utf-8").splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#"):
        continue
    if "==" not in line or line.count("==") != 1:
        raise SystemExit(f"Lock entries must use one exact == pin: {line}")
    name, pinned = line.split("==", 1)
    expected[name] = pinned

problems: list[str] = []
for name, pinned in expected.items():
    try:
        installed = version(name)
    except PackageNotFoundError:
        problems.append(f"{name}: missing (expected {pinned})")
        continue
    if installed != pinned:
        problems.append(f"{name}: installed {installed}, expected {pinned}")

if problems:
    raise SystemExit("Locked dependency check failed:\n- " + "\n- ".join(problems))
print(f"Locked dependencies: OK ({len(expected)} packages)")
PY
QT_QPA_PLATFORM=offscreen "$PYTHON" -m pytest -q
