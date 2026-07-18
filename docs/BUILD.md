# Build Rastrio

This is the developer workflow for building from source. These requirements do
not apply to people running the packaged app.

## Build requirements

- macOS 26 or later
- Apple Silicon (`arm64`) and a native, non-Rosetta Terminal session
- Homebrew with `python@3.14`
- Xcode Command Line Tools, used for Mach-O inspection and macOS packaging

Confirm the native architecture with:

```bash
uname -m
```

The output must be `arm64`. Install the required interpreter and, if needed,
the command-line tools:

```bash
brew install python@3.14
xcode-select --install
```

The build scripts deliberately select Homebrew Python 3.14. Python 3.13, Python
3.15, an Intel interpreter, and a Rosetta shell are unsupported build inputs.

## Create the development environment

From the project root:

```bash
./setup_env.sh
```

`setup_env.sh` creates `.venv` from the native Homebrew interpreter, installs
the exact versions recorded in `requirements-lock.txt`, and installs Rastrio in
editable mode. It also regenerates the deterministic PNG and ICNS app-icon
artifacts from `assets/Rastrio-artwork-1024.png`, so a fresh source ZIP is ready
for the checks below. The setup step downloads Python packages and therefore
needs network access to the configured package index.

If an extracted source archive did not preserve executable permissions, run:

```bash
chmod +x setup_env.sh run_app.sh check_env.sh build_app.sh
```

## Check and run

Use the repository entry points rather than invoking `app.py` directly:

```bash
./check_env.sh
./run_app.sh
```

`check_env.sh` verifies Python 3.14 and `arm64`, imports the required packages,
checks installed versions against the lock, runs `pip check`, confirms release
version agreement, and executes the test suite. Perform the final visible GUI
check from your normal macOS Terminal session.

## Build the app and release set

```bash
./build_app.sh
```

For project version `VERSION`, a successful build atomically publishes exactly
these files under `dist/`:

```text
Rastrio-VERSION-macOS-arm64.zip
Rastrio-VERSION-source.zip
SHA256SUMS.txt
```

The checksum manifest covers both ZIP files. The binary ZIP contains one
`Rastrio.app`; the source ZIP has one top-level `Rastrio-VERSION/` directory and
includes the corresponding license and source files.

The build regenerates the deterministic icon assets, runs the environment and
test checks, packages an `arm64` PyInstaller app, checks the bundle and every
Mach-O file, creates the source archive, verifies both checksums, extracts the
binary into a fresh temporary directory, and runs the packaged self-test.

Repeat the pre-handoff verification at any time with:

```bash
./.venv/bin/python scripts/verify_release.py .
(cd dist && shasum -a 256 -c SHA256SUMS.txt)
```

## Signing status

`build_app.sh` uses local ad-hoc code signing. This detects post-signing bundle
changes during the build checks, but it does not establish a Developer ID and
does not notarize the app. Never describe this output as Apple-notarized. See
[Releasing](RELEASING.md) for the required disclosure and the current GitHub
asset workflow.

## Reproducibility limits

Python dependencies are exactly version-pinned and verified, and the source
ZIP and icon generation are deterministic for a given source tree and runtime.
The lock is not a wheel-hash lock. Homebrew Python, native wheels, the macOS SDK,
ZIP timestamps in the binary archive, and ad-hoc signing metadata remain host
build inputs, so builds on different machines are not promised to be
byte-identical.

When updating dependencies, use native CPython 3.14 arm64 or universal2 wheels,
update `requirements-lock.txt` deliberately, and rerun the complete check,
build, extraction, and GUI validation sequence.
