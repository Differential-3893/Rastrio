#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$ROOT/.venv/bin/python"
ICON_ARTWORK="$ROOT/assets/Rastrio-artwork-1024.png"
ICON_MASTER="$ROOT/assets/Rastrio-1024.png"
ICON="$ROOT/assets/Rastrio.icns"
LEGAL_DOCUMENTS=(
  LICENSE
  THIRD_PARTY_NOTICES.md
  PRIVACY.md
  SOURCE_OFFER.md
)
export PYINSTALLER_CONFIG_DIR="$ROOT/.pyinstaller-cache"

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

cd "$ROOT"
mkdir -p "$PYINSTALLER_CONFIG_DIR"

BUILD_ROOT="$(mktemp -d /private/tmp/Rastrio-build.XXXXXX)"
trap 'rm -rf "$BUILD_ROOT"' EXIT

PROJECT_VERSION="$("$PYTHON" - "$ROOT/pyproject.toml" <<'PY'
from pathlib import Path
import sys
import tomllib

project = tomllib.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
print(project["project"]["version"])
PY
)"
PACKAGE_VERSION="$("$PYTHON" -c 'from rastrio_app import __version__; print(__version__)')"
if [[ "$PROJECT_VERSION" != "$PACKAGE_VERSION" ]]; then
  echo "Version mismatch: pyproject.toml=$PROJECT_VERSION, package=$PACKAGE_VERSION" >&2
  exit 1
fi
EXPECTED_VERSION="$PROJECT_VERSION"
MAC_VERSION_PAIR="$("$PYTHON" "$ROOT/scripts/versioning.py" "$EXPECTED_VERSION")"
IFS=$'\t' read -r EXPECTED_MAC_SHORT_VERSION EXPECTED_MAC_BUILD_VERSION \
  <<< "$MAC_VERSION_PAIR"
if [[ -z "$EXPECTED_MAC_SHORT_VERSION" || -z "$EXPECTED_MAC_BUILD_VERSION" ]]; then
  echo "Unable to derive macOS bundle versions from $EXPECTED_VERSION." >&2
  exit 1
fi
BINARY_ARCHIVE_NAME="Rastrio-${EXPECTED_VERSION}-macOS-arm64.zip"
SOURCE_ARCHIVE_NAME="Rastrio-${EXPECTED_VERSION}-source.zip"

validate_icns() {
  local icns="$1"
  local label="$2"
  local iconset="$BUILD_ROOT/icon-check-$label.iconset"
  local slot width height expected_width expected_height count

  if ! file "$icns" | grep -q "Mac OS X icon"; then
    echo "Not a valid ICNS file: $icns" >&2
    exit 1
  fi

  rm -rf "$iconset"
  /usr/bin/iconutil -c iconset "$icns" -o "$iconset"
  count="$(find "$iconset" -maxdepth 1 -type f -name '*.png' | wc -l | tr -d ' ')"
  if [[ "$count" != "10" ]]; then
    echo "Unexpected ICNS slot count ($label): $count" >&2
    exit 1
  fi

  while read -r slot expected_width expected_height; do
    if [[ ! -f "$iconset/$slot" ]]; then
      echo "Missing ICNS slot ($label): $slot" >&2
      exit 1
    fi
    width="$(/usr/bin/sips -g pixelWidth "$iconset/$slot" 2>/dev/null | awk '/pixelWidth:/{print $2; exit}')"
    height="$(/usr/bin/sips -g pixelHeight "$iconset/$slot" 2>/dev/null | awk '/pixelHeight:/{print $2; exit}')"
    if [[ "$width" != "$expected_width" || "$height" != "$expected_height" ]]; then
      echo "Unexpected ICNS slot size ($label): $slot ($width x $height)" >&2
      exit 1
    fi
  done <<'EOF'
icon_16x16.png 16 16
icon_16x16@2x.png 32 32
icon_32x32.png 32 32
icon_32x32@2x.png 64 64
icon_128x128.png 128 128
icon_128x128@2x.png 256 256
icon_256x256.png 256 256
icon_256x256@2x.png 512 512
icon_512x512.png 512 512
icon_512x512@2x.png 1024 1024
EOF
}

validate_bundled_icon() {
  local app="$1"
  local label="$2"
  local info_plist="$app/Contents/Info.plist"
  local icon_file icon_resource runtime_icon runtime_artwork version build_version

  icon_file="$(/usr/bin/plutil -extract CFBundleIconFile raw -o - "$info_plist")"
  if [[ -z "$icon_file" ]]; then
    echo "CFBundleIconFile is empty ($label)." >&2
    exit 1
  fi
  icon_resource="$app/Contents/Resources/$icon_file"
  if [[ ! -f "$icon_resource" ]]; then
    echo "Bundled icon was not found ($label): $icon_resource" >&2
    exit 1
  fi
  if ! cmp -s "$ICON" "$icon_resource"; then
    echo "Bundled icon does not match the generated ICNS ($label)." >&2
    exit 1
  fi
  runtime_icon="$app/Contents/Resources/assets/Rastrio-1024.png"
  if [[ ! -f "$runtime_icon" ]] || ! cmp -s "$ICON_MASTER" "$runtime_icon"; then
    echo "Runtime brand icon is missing or does not match ($label)." >&2
    exit 1
  fi
  runtime_artwork="$app/Contents/Resources/assets/Rastrio-artwork-1024.png"
  if [[ ! -f "$runtime_artwork" ]] || ! cmp -s "$ICON_ARTWORK" "$runtime_artwork"; then
    echo "Runtime brand artwork is missing or does not match ($label)." >&2
    exit 1
  fi
  version="$(/usr/bin/plutil -extract CFBundleShortVersionString raw -o - "$info_plist")"
  if [[ "$version" != "$EXPECTED_MAC_SHORT_VERSION" ]]; then
    echo "Unexpected app version ($label): $version" >&2
    exit 1
  fi
  build_version="$(/usr/bin/plutil -extract CFBundleVersion raw -o - "$info_plist")"
  if [[ "$build_version" != "$EXPECTED_MAC_BUILD_VERSION" ]]; then
    echo "Unexpected app build version ($label): $build_version" >&2
    exit 1
  fi
  validate_icns "$icon_resource" "$label"
}

validate_legal_resources() {
  local app="$1"
  local label="$2"
  local document bundled source relative

  for document in "${LEGAL_DOCUMENTS[@]}"; do
    bundled="$app/Contents/Resources/legal/$document"
    if [[ ! -s "$ROOT/$document" ]]; then
      echo "Required legal document is missing or empty: $ROOT/$document" >&2
      exit 1
    fi
    if [[ ! -f "$bundled" ]] || ! cmp -s "$ROOT/$document" "$bundled"; then
      echo "Bundled legal document is missing or differs ($label): $document" >&2
      exit 1
    fi
  done

  while IFS= read -r -d '' source; do
    relative="${source#"$ROOT/legal/"}"
    bundled="$app/Contents/Resources/legal/$relative"
    if [[ ! -s "$source" ]]; then
      echo "Required bundled license file is empty: $source" >&2
      exit 1
    fi
    if [[ ! -f "$bundled" ]] || ! cmp -s "$source" "$bundled"; then
      echo "Bundled license file is missing or differs ($label): $relative" >&2
      exit 1
    fi
  done < <(find "$ROOT/legal" -type f -print0)
}

run_with_timeout() {
  local timeout_seconds="$1"
  shift
  "$PYTHON" - "$timeout_seconds" "$@" <<'PY'
import subprocess
import sys

timeout_seconds = int(sys.argv[1])
command = sys.argv[2:]
try:
    result = subprocess.run(command, timeout=timeout_seconds)
except subprocess.TimeoutExpired as exc:
    print(
        f"Command timed out after {timeout_seconds} seconds: {' '.join(command)}",
        file=sys.stderr,
    )
    raise SystemExit(124) from exc
raise SystemExit(result.returncode)
PY
}

if [[ ! -f "$ICON_ARTWORK" ]]; then
  echo "Icon artwork was not found: $ICON_ARTWORK" >&2
  exit 1
fi
for document in "${LEGAL_DOCUMENTS[@]}"; do
  if [[ ! -s "$ROOT/$document" ]]; then
    echo "Required legal document is missing or empty: $ROOT/$document" >&2
    exit 1
  fi
done
if [[ ! -d "$ROOT/legal/licenses" ]]; then
  echo "Bundled license directory is missing: $ROOT/legal/licenses" >&2
  exit 1
fi
"$PYTHON" "$ROOT/scripts/make_app_icon.py" "$ICON_ARTWORK" "$ICON_MASTER"
"$PYTHON" "$ROOT/scripts/make_icns.py" "$ICON_MASTER" "$ICON"
validate_icns "$ICON" "source"
"$ROOT/check_env.sh"
/usr/bin/chflags -R nohidden "$ROOT/.venv"

"$PYTHON" -m PyInstaller \
  --clean \
  --noconfirm \
  --workpath "$BUILD_ROOT/build" \
  --distpath "$BUILD_ROOT/dist" \
  "$ROOT/Rastrio.spec"

APP="$BUILD_ROOT/dist/Rastrio.app"
if [[ ! -d "$APP" ]]; then
  echo "App build output was not found: $APP" >&2
  exit 1
fi

run_with_timeout 120 "$APP/Contents/MacOS/Rastrio" --self-test
plutil -lint "$APP/Contents/Info.plist"
file "$APP/Contents/MacOS/Rastrio"
"$PYTHON" "$ROOT/scripts/check_macos_compat.py" "$APP"
validate_bundled_icon "$APP" "bundle"
validate_legal_resources "$APP" "bundle"

if ! find "$APP" -name libqcocoa.dylib -print -quit | grep -q .; then
  echo "Qt Cocoa platform plugin was not found." >&2
  exit 1
fi

/usr/bin/xattr -cr "$APP"
find "$APP" -xattrname com.apple.FinderInfo \
  -exec /usr/bin/xattr -d com.apple.FinderInfo {} +
find "$APP" -xattrname com.apple.ResourceFork \
  -exec /usr/bin/xattr -d com.apple.ResourceFork {} +
/usr/bin/codesign --force --deep --sign - --timestamp=none "$APP"
codesign --verify --deep --strict --verbose=1 "$APP"

RELEASE_ROOT="$BUILD_ROOT/release"
mkdir -p "$RELEASE_ROOT"
BINARY_ARCHIVE="$RELEASE_ROOT/$BINARY_ARCHIVE_NAME"
SOURCE_ARCHIVE="$RELEASE_ROOT/$SOURCE_ARCHIVE_NAME"
/usr/bin/ditto -c -k --keepParent --norsrc --noextattr --noqtn --noacl \
  "$APP" "$BINARY_ARCHIVE"
/usr/bin/unzip -tq "$BINARY_ARCHIVE"

"$PYTHON" "$ROOT/scripts/publish_release.py" --create-source \
  --version "$EXPECTED_VERSION" "$ROOT" "$SOURCE_ARCHIVE"
/usr/bin/unzip -tq "$SOURCE_ARCHIVE"

EXTRACT_ROOT="$BUILD_ROOT/archive-test"
mkdir -p "$EXTRACT_ROOT"
/usr/bin/ditto -x -k "$BINARY_ARCHIVE" "$EXTRACT_ROOT"
EXTRACTED_APP="$EXTRACT_ROOT/Rastrio.app"
codesign --verify --deep --strict --verbose=1 "$EXTRACTED_APP"
"$PYTHON" "$ROOT/scripts/check_macos_compat.py" "$EXTRACTED_APP"
validate_bundled_icon "$EXTRACTED_APP" "archive"
validate_legal_resources "$EXTRACTED_APP" "archive"
run_with_timeout 120 "$EXTRACTED_APP/Contents/MacOS/Rastrio" --self-test
codesign --verify --deep --strict --verbose=1 "$EXTRACTED_APP"
(cd "$RELEASE_ROOT" && shasum -a 256 \
  "$BINARY_ARCHIVE_NAME" "$SOURCE_ARCHIVE_NAME" > SHA256SUMS.txt)
(cd "$RELEASE_ROOT" && shasum -a 256 -c SHA256SUMS.txt)

"$PYTHON" "$ROOT/scripts/publish_release.py" --verify-root "$ROOT" \
  --version "$EXPECTED_VERSION" \
  "$RELEASE_ROOT" "$ROOT/dist"

echo
echo "Build and extracted-archive verification completed:"
echo "  $ROOT/dist/$BINARY_ARCHIVE_NAME"
echo "  $ROOT/dist/$SOURCE_ARCHIVE_NAME"
echo "  $ROOT/dist/SHA256SUMS.txt"
echo "Signing mode: local ad-hoc (not notarized for external distribution)"
