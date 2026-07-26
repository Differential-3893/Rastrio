# Build Rastrio

This is the developer workflow for building from source. These requirements do
not apply to people running a packaged app.

PyInstaller is not a cross-compiler. Build the macOS app on macOS and the
Windows app on Windows. Do not copy a macOS virtual environment into a Windows
job or describe a cross-created archive as platform-tested.

Both platform builds use Python 3.14 and must verify:

- exact dependency versions;
- PyMuPDF and MuPDF runtime versions plus source-build provenance or the
  pinned Windows wheel hash, as applicable;
- unit tests and an offscreen GUI self-test;
- packaged legal resources;
- the extracted release archive, not only the build directory; and
- SHA-256 checksums created after all binary checks pass.

## macOS arm64

### Requirements

- macOS 26 or later
- Apple Silicon (`arm64`) and a native, non-Rosetta Terminal session
- Homebrew `python@3.14`
- Xcode Command Line Tools

Confirm the architecture with `uname -m`; it must print `arm64`. Install the
inputs if needed:

```bash
brew install python@3.14
xcode-select --install
```

The macOS scripts deliberately reject Python 3.13, Python 3.15, an Intel
interpreter, and a Rosetta shell.

### Set up, check, run, and build

```bash
./setup_env.sh
./check_env.sh
./run_app.sh
./build_app.sh
```

`setup_env.sh` creates `.venv`, installs `requirements-lock.txt`, installs
Rastrio in editable mode, and regenerates deterministic PNG and ICNS assets
from `assets/Rastrio-artwork-1024.png`.

If executable permissions were lost when extracting a source archive:

```bash
chmod +x setup_env.sh run_app.sh check_env.sh build_app.sh
```

`check_env.sh` verifies Python 3.14 and arm64, checks dependency versions,
executes `pip check`, confirms application-version agreement, and runs the
tests. Perform the final visible GUI check from a normal macOS Terminal.

For project version `VERSION`, `build_app.sh` atomically publishes:

```text
dist/
  Rastrio-VERSION-macOS-arm64.zip
  Rastrio-VERSION-source.zip
  SHA256SUMS.txt
```

The binary ZIP contains one `Rastrio.app`. The build verifies every Mach-O,
legal resource, ad-hoc signature, extracted archive, and packaged self-test.
Repeat the final checks with:

```bash
./.venv/bin/python scripts/verify_release.py .
(cd dist && shasum -a 256 -c SHA256SUMS.txt)
```

## Windows x64 portable beta

### Supported build target

- native Windows x64
- Windows 10 1809 or later, Windows 11, or the pinned Windows GitHub Actions
  runner used by `.github/workflows/windows-ci.yml`
- native x64 Python 3.14
- PowerShell
- network access while preparing the verified Windows wheelhouse

Check the interpreter before building:

```powershell
py -3.14 -c "import platform, struct, sys; print(sys.version); print(platform.machine()); print(struct.calcsize('P') * 8)"
```

The architecture output must identify AMD64/x86-64 and `64`. A Windows ARM64
Python or 32-bit interpreter is not a supported input. Native Windows ARM64 is
outside this beta; a separate build would require a complete ARM64 dependency
and verification pipeline.

### Build

The repository's GitHub Actions workflow is the canonical clean build
environment. It downloads only wheels that implement
`requirements-lock-windows-x64.txt`, records their SHA-256 hashes, installs
from that verified local wheelhouse, runs the tests, and then calls:

```powershell
.\build_windows.ps1 -Python (Get-Command python).Source `
  -ProvenanceInventory .\WINDOWS_WHEELHOUSE_SHA256SUMS.txt
```

For a local reproduction, first create and populate the same environment:

```powershell
py -3.14 -m venv .venv
$Python = (Resolve-Path .\.venv\Scripts\python.exe).Path
New-Item -ItemType Directory -Path wheelhouse | Out-Null
& $Python -m pip download --only-binary=:all: `
  --dest wheelhouse `
  --requirement requirements-lock-windows-x64.txt
& $Python -I -S scripts\verify_windows_release.py wheelhouse-inventory `
  wheelhouse `
  requirements-lock-windows-x64.txt `
  WINDOWS_WHEELHOUSE_SHA256SUMS.txt
& $Python -I -S scripts\verify_windows_release.py wheelhouse-inventory `
  wheelhouse `
  requirements-lock-windows-x64.txt `
  WINDOWS_WHEELHOUSE_SHA256SUMS.txt `
  --check
& $Python -m pip install --no-index --find-links wheelhouse `
  --requirement requirements-lock-windows-x64.txt
& $Python -m pip install --no-index --find-links wheelhouse `
  --no-build-isolation --no-deps --editable .
& $Python scripts\verify_windows_release.py wheelhouse-inventory `
  wheelhouse `
  requirements-lock-windows-x64.txt `
  WINDOWS_WHEELHOUSE_SHA256SUMS.txt `
  --check `
  --require-packaging
& $Python -u scripts\run_with_timeout.py `
  --timeout-seconds 600 `
  --grace-seconds 8 `
  -- `
  $Python -u -m pytest `
  --verbosity=2 `
  -ra `
  --tb=long `
  --showlocals `
  --full-trace `
  --capture=no `
  --durations=25 `
  --durations-min=1.0 `
  -o faulthandler_timeout=540
.\build_windows.ps1 -Python $Python `
  -ProvenanceInventory .\WINDOWS_WHEELHOUSE_SHA256SUMS.txt
```

`build_windows.ps1` deliberately does not create or mutate the Python
environment. It rejects an interpreter, installed distribution, or locked
dependency that differs from the required Windows x64 configuration. It
creates the initial wheel inventory with a dependency-free parser before
installation, then cross-checks the same wheel names, versions, platforms, and
hashes with the locked `packaging` implementation after the offline install. It
streams verbose test diagnostics through a standard-library timeout wrapper,
dumps all Python thread stacks after nine minutes, and terminates the test
process tree after ten minutes instead of leaving a headless modal dialog
blocked until the runner-level timeout. It
validates the deterministic ICO, packages `Rastrio.exe` with
`Rastrio-Windows.spec`, checks the portable folder, creates the ZIP, extracts
that ZIP into a fresh directory, reruns the packaged self-test, and writes the
release checksum and verification report.

The expected binary asset is:

```text
Rastrio-VERSION-Windows-x64.zip
```

It must contain one complete portable `Rastrio-VERSION-Windows-x64/` folder
with `Rastrio.exe`, its `_internal` runtime, and bundled legal resources. It is
not an MSI, MSIX, one-file executable, or administrator-level installer.

The Windows build must use a PE manifest with `asInvoker`, Windows 10/11
compatibility, DPI awareness, and long-path awareness. It must not register a
service, startup item, PDF file association, or uninstaller.

### Mandatory Windows bundle inventory

Before publication, inspect the final extracted portable folder and account
for every:

- `.exe`, `.dll`, and `.pyd`;
- CPython runtime and native dependency;
- PyMuPDF/MuPDF binary and reported runtime version;
- PySide6, Shiboken6, Qt DLL, and Qt plug-in, including `qwindows.dll`;
- Pillow codec and other native wheel library; and
- copied Microsoft runtime or other system-adjacent library.

The verified inventory must match `THIRD_PARTY_NOTICES.md`,
`legal/THIRD_PARTY_SOURCE.md`, the bundled license texts, and the source
archives attached to the release. An unexpected or unaccounted binary blocks
release even when all functional tests pass.

GitHub Actions provides a real Windows build and headless test environment, but
it cannot complete desktop acceptance. A downloaded archive must also pass
[Windows beta testing](WINDOWS_BETA_TESTING.md) on a normal Windows computer,
including Defender/SmartScreen behavior, display scaling, Explorer integration,
OneDrive saving, and PowerPoint interoperability.

## Signing status

`build_app.sh` uses local ad-hoc macOS signing. That is not a Developer ID and
does not notarize the app.

The Windows beta is unsigned. It has no Authenticode publisher identity and may
show a SmartScreen warning. Self-signing does not establish public Windows
trust. Do not claim that either platform build is trusted, notarized, or
reputation-established unless a later credentialed pipeline performs and
verifies the applicable process.

## Reproducibility limits

Python dependencies are exact-version pinned and verified. The source ZIP and
icon generation are deterministic for a given source tree and runtime, but the
locks are not complete wheel-hash locks. Homebrew or python.org runtimes,
GitHub runner images, native wheels, platform SDKs, binary ZIP timestamps, and
signing metadata remain host inputs. Builds on different hosts are not promised
to be byte-identical.

Dependency changes require deliberate updates to the applicable platform lock,
legal inventory, license texts, third-party source manifest, full automated
checks, archive extraction checks, and visible target-platform validation.
