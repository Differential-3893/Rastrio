# Release Rastrio

This checklist preserves the current ad-hoc signed, unnotarized macOS arm64
release workflow and adds a separate unsigned Windows x64 portable beta lane.
It does not constitute an Apple Developer ID, notarization, Authenticode, or
Microsoft Store workflow.

PyInstaller is not a cross-compiler. macOS and Windows binaries must be built
and verified on their respective operating systems from the same clean tagged
source tree. A Windows CI pass is necessary but not sufficient for a stable
release; the downloaded archive must also pass
`docs/WINDOWS_BETA_TESTING.md` on a normal Windows desktop.

## 1. Prepare the release commit

1. Update the version in `pyproject.toml` and `rastrio_app/__init__.py`.
2. Update any exact version assertions in tests.
3. Review `LICENSE`, `THIRD_PARTY_NOTICES.md`, `PRIVACY.md`, and
   `SOURCE_OFFER.md`.
4. Review `legal/THIRD_PARTY_SOURCE.md`, `legal/LGPL_RELINKING.md`, and the
   final platform bundle inventories.
5. Review user-facing changes, platform support statements, unsigned-build
   warnings, and release notes.
6. Run the complete checks and commit the release preparation.

The package and application versions must agree. Read the version used by the
build with:

```bash
VERSION="$(./.venv/bin/python -c \
  'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
printf '%s\n' "$VERSION"
```

For this beta, the exact raw release version is `0.4.0-beta.1`. Use that same
string in `pyproject.toml`, `rastrio_app.__version__`, About and self-test
output, Windows PE string metadata, archive names and roots, the Git tag
`v0.4.0-beta.1`, and the GitHub prerelease title. The macOS plist is the
platform-required exception: `scripts/versioning.py` derives
`CFBundleShortVersionString` `0.4.0` and numeric `CFBundleVersion` `0.4.201`.
Python package metadata may display the PEP 440-normalized equivalent
`0.4.0b1`; dependency checks must compare parsed versions, not require that
normalized display string in user-facing release labels.

Before making final assets, make sure the intended release commit is checked
out and the working tree is clean:

```bash
git status --short
```

The Python distribution metadata must be named `rastrio-desktop`; the app and
project version must remain consistent. A Windows beta filename or release
note does not authorize a version change by itself.

## 2. Build and verify platform assets

### macOS arm64

From that clean commit:

```bash
./setup_env.sh
./check_env.sh
./build_app.sh
./.venv/bin/python scripts/verify_release.py .
(cd dist && shasum -a 256 -c SHA256SUMS.txt)
git status --short
```

The last command must still produce no tracked changes. If deterministic source
assets changed, review and commit them, then rebuild from the new clean commit.

`dist/` must contain exactly:

```text
Rastrio-VERSION-macOS-arm64.zip
Rastrio-VERSION-source.zip
SHA256SUMS.txt
```

For example, version `0.4.0-beta.1` produces
`Rastrio-0.4.0-beta.1-macOS-arm64.zip` and
`Rastrio-0.4.0-beta.1-source.zip`.
`SHA256SUMS.txt` must contain one hash for each ZIP and no other entries.

Inspect the binary ZIP and source ZIP before publishing. The binary must contain
one `Rastrio.app`. The source ZIP must open under `Rastrio-VERSION/` and contain
the license, notices, privacy statement, source offer, build scripts, source,
tests, and documentation.

### Windows x64 portable beta

Run the Windows pipeline from the same clean commit. The canonical local
PowerShell entry point is:

```powershell
.\build_windows.ps1
```

The Windows build stages these files under `dist/windows/`:

```text
Rastrio-VERSION-Windows-x64.zip
SHA256SUMS.txt
windows-verification-report.json
```

The GitHub Actions artifact also preserves
`WINDOWS_WHEELHOUSE_SHA256SUMS.txt`. Treat the report and wheelhouse manifest as
build evidence, not substitutes for the release source ZIP or third-party
corresponding source.

The Windows ZIP must contain one complete portable directory with
`Rastrio.exe`, its `_internal` runtime, and the bundled legal resources. It must
not contain an installer, require administrator access, or register a service,
startup item, PDF association, or uninstaller.

Before any upload:

1. Verify the native x64 Python 3.14 environment, locked dependencies, and the
   locally source-built PyMuPDF 1.28.0 / MuPDF 1.28.0 runtime provenance.
2. Verify both distributed Windows compatibility patch hashes and the logged
   upstream pre/post target-file hashes.
3. Run unit tests, offscreen GUI checks, and the packaged self-test.
4. Extract the generated ZIP into a fresh directory and verify that copy.
5. Confirm the PE manifest is `asInvoker`, DPI-aware, long-path-aware, and
   declares Windows 10/11 compatibility.
6. Inventory every `.exe`, `.dll`, `.pyd`, Python runtime, PyMuPDF/MuPDF
   binary, PySide6/Shiboken6/Qt DLL and plug-in, Pillow codec, and copied
   Microsoft runtime.
7. Reconcile the inventory with `THIRD_PARTY_NOTICES.md`,
   `legal/THIRD_PARTY_SOURCE.md`, and the bundled license texts.
8. Download the CI artifact and recheck its SHA-256 independently.

An unexpected binary, a missing legal resource, an unaccounted native
dependency, an architecture mismatch, or a failing checksum blocks release
even when conversion tests pass.

For a combined prerelease, collect the verified macOS and Windows binaries plus
one project source ZIP made from the same clean tagged tree. Generate a new
unified `SHA256SUMS.txt` covering exactly those three archives. Never
concatenate the independently generated platform checksum files or retain a
manifest that omits an attached project-generated binary.

### Third-party source gate for a public binary

The two platform binaries, project source ZIP, and unified checksum manifest
cover Rastrio's own source and notices, but they do not by themselves supply
every upstream corresponding-source item described in `SOURCE_OFFER.md`.
Before making the binary release public:

- preserve and make available the exact PyMuPDF 1.28.0 and MuPDF 1.28.0
  corresponding source and the two applied Windows patches used under AGPLv3;
- confirm the Windows PyMuPDF wheel was built from those verified archives and
  that its SHA-256 appears in the final wheelhouse inventory;
- preserve and make available the exact Qt/PySide6/Shiboken6 6.11.1 source used
  under LGPLv3, together with the installation/relinking information recipients
  need to exercise their LGPL rights; and
- for Windows, verify that the attached source set covers the exact Qt DLL and
  plug-in subset actually conveyed, including `qwindows.dll`, and provide the
  Windows DLL/PYD replacement instructions in `legal/LGPL_RELINKING.md`; and
- record durable download locations for those materials in the draft release
  description and recheck them before publication.

Prepare the exact source set in a staging directory outside the strict `dist/`
directory. The script downloads seven official archives, checks their pinned
byte sizes, SHA-256 hashes, archive roots, and required members, then creates a
deterministic outer ZIP and its release-asset checksum:

```bash
SUPPORT_DIR="$(mktemp -d /private/tmp/Rastrio-third-party-source.XXXXXX)"
./.venv/bin/python scripts/prepare_third_party_sources.py "$SUPPORT_DIR"
(cd "$SUPPORT_DIR" && \
  shasum -a 256 -c THIRD_PARTY_SOURCE_SHA256SUMS.txt)
```

The successful output is:

```text
Rastrio-VERSION-third-party-source.zip
THIRD_PARTY_SOURCE_SHA256SUMS.txt
```

The script also keeps the seven verified upstream downloads under
`$SUPPORT_DIR/downloads/` as a local cache. The cache is roughly the same size
as the outer ZIP and is not a release asset.

The ZIP retains the seven upstream archives unchanged and includes their
individual checksums, source provenance, and the LGPL replacement guide. Keep
the verified download cache until the uploaded asset has been rechecked.

Do not treat an upstream project homepage as a replacement for a required exact
source artifact. If these materials are not ready, keep the binary release as a
draft and publish only Rastrio's source until the source-conveyance arrangement
has been completed. This checklist is an engineering release gate, not legal
advice.

Do not modify or rename a ZIP after generating its checksum manifest. If
anything changes, rebuild that platform asset and regenerate the complete
manifest. A source homepage or automatically generated GitHub source archive is
not a replacement for an exact corresponding-source attachment.

## 3. Tag the verified commit

Use a `v` prefix for the Git tag; release filenames intentionally use the plain
version number:

```bash
TAG="v${VERSION}"
git tag -a "$TAG" -m "Rastrio ${VERSION}"
git push origin HEAD
git push origin "$TAG"
```

Use the repository's normal reviewed branch and remote if they are named
differently. Never tag a commit that differs from the clean source tree used to
build the attached release set.

## 4. Create the GitHub draft or prerelease

Collect both verified platform archives in a staging directory outside each
platform's strict `dist/` directory. Add the project source ZIP, generate one
unified checksum manifest for both binaries and the source ZIP, then attach the
complete six release assets with an authenticated GitHub CLI:

```bash
MAC_ARCHIVE="/absolute/path/to/Rastrio-${VERSION}-macOS-arm64.zip"
WINDOWS_ARCHIVE="/absolute/path/to/Rastrio-${VERSION}-Windows-x64.zip"
SOURCE_ARCHIVE="/absolute/path/to/Rastrio-${VERSION}-source.zip"
RELEASE_DIR="$(mktemp -d /private/tmp/Rastrio-release.XXXXXX)"

cp "$MAC_ARCHIVE" "$WINDOWS_ARCHIVE" "$SOURCE_ARCHIVE" \
  "$SUPPORT_DIR/Rastrio-${VERSION}-third-party-source.zip" \
  "$SUPPORT_DIR/THIRD_PARTY_SOURCE_SHA256SUMS.txt" \
  "$RELEASE_DIR/"

(cd "$RELEASE_DIR" && \
  shasum -a 256 \
    "Rastrio-${VERSION}-macOS-arm64.zip" \
    "Rastrio-${VERSION}-Windows-x64.zip" \
    "Rastrio-${VERSION}-source.zip" > SHA256SUMS.txt && \
  shasum -a 256 -c SHA256SUMS.txt && \
  shasum -a 256 -c THIRD_PARTY_SOURCE_SHA256SUMS.txt)

gh release create "$TAG" \
  "$RELEASE_DIR/Rastrio-${VERSION}-macOS-arm64.zip" \
  "$RELEASE_DIR/Rastrio-${VERSION}-Windows-x64.zip" \
  "$RELEASE_DIR/Rastrio-${VERSION}-source.zip" \
  "$RELEASE_DIR/SHA256SUMS.txt" \
  "$RELEASE_DIR/Rastrio-${VERSION}-third-party-source.zip" \
  "$RELEASE_DIR/THIRD_PARTY_SOURCE_SHA256SUMS.txt" \
  --title "Rastrio ${VERSION}" \
  --notes-file "docs/RELEASE_NOTES_0.4.0-beta.1.md" \
  --verify-tag \
  --prerelease \
  --latest=false \
  --draft
```

This command uses the current repository configuration and does not require a
hard-coded repository URL. The same files can instead be attached through the
repository's Releases page.

### Combined macOS and Windows prerelease

Publish the combined build as a **prerelease**, not as `Latest`. Keep it as a
draft until both platform gates, the uploaded-download checksum check, and one
normal Windows desktop acceptance run pass. The prerelease asset set must
include:

```text
Rastrio-VERSION-macOS-arm64.zip
Rastrio-VERSION-Windows-x64.zip
Rastrio-VERSION-source.zip
SHA256SUMS.txt
Rastrio-VERSION-third-party-source.zip
THIRD_PARTY_SOURCE_SHA256SUMS.txt
```

For this candidate, the platform assets are
`Rastrio-0.4.0-beta.1-macOS-arm64.zip` and
`Rastrio-0.4.0-beta.1-Windows-x64.zip`. The macOS ZIP contains one
`Rastrio.app`; the Windows ZIP's only top-level extracted directory is
`Rastrio-0.4.0-beta.1-Windows-x64/`.

Keep `windows-verification-report.json` and
`WINDOWS_WHEELHOUSE_SHA256SUMS.txt` with the CI evidence; attach them publicly
only if the release notes explain their purpose. They do not replace either
source archive.

The release title and notes must label the macOS binary ad-hoc signed and not
notarized, and the Windows binary an **unsigned beta**. Do not mark the release
stable or latest while Windows support remains a beta lane. The combined
release must include both platform archives and the unified checksum manifest
listed above.

GitHub also displays automatically generated “Source code” archives. Those are
not substitutes for `Rastrio-VERSION-source.zip`: the project-generated source
asset is the exact file named in `SHA256SUMS.txt` and checked by the release
pipeline.

The release description must clearly state:

- the operating-system and architecture requirement for every attached binary;
- the macOS binary is ad-hoc signed and **not notarized by Apple**;
- first launch may require Apple's
  [Open Anyway procedure](https://support.apple.com/102445);
- the Windows x64 beta is portable and unsigned, so SmartScreen may display
  **Windows protected your PC** and `Unknown publisher`;
- users must not disable SmartScreen, Defender, Smart App Control, or
  organization policy; an actual malware/threat detection requires stopping,
  not choosing an allow-list exception;
- native Windows ARM64 is not supported, even if Windows 11 on ARM can emulate
  an x64 user-mode application;
- the license is `AGPL-3.0-or-later`;
- conversion is local and the app does not upload presentation data;
- `SHA256SUMS.txt` covers both attached platform binaries and the Rastrio
  source ZIP;
- `THIRD_PARTY_SOURCE_SHA256SUMS.txt` covers the exact third-party source
  bundle; and
- the third-party source attachment contains the pinned PyMuPDF 1.28.0,
  MuPDF 1.28.0, their two Windows compatibility patches, and the
  Qt/PySide6/Shiboken6 6.11.1 source set plus LGPL relinking instructions.

Review the draft, filenames, disclosure, and checksum instructions before
publishing it.

## 5. Verify the uploaded assets

While the release is still a draft, download the assets into a fresh directory
and verify the copies served by GitHub:

```bash
VERIFY_DIR="$(mktemp -d)"
gh release download "$TAG" --dir "$VERIFY_DIR"
(cd "$VERIFY_DIR" && shasum -a 256 -c SHA256SUMS.txt)
(cd "$VERIFY_DIR" && \
  shasum -a 256 -c THIRD_PARTY_SOURCE_SHA256SUMS.txt)
```

Confirm that the directory contains the expected six release assets and that
all four checksum results are `OK`: three from the unified manifest and one
from the third-party manifest. On a clean compatible Mac, also extract the
downloaded binary, follow the documented first-launch flow, convert a test PDF,
and open the result in PowerPoint or Keynote. Publish the draft only after this
downloaded-asset check and the third-party source gate both pass.

For a Windows prerelease, download the served assets onto a normal Windows x64
computer, then verify the binary against the downloaded manifest:

```powershell
$Version = "0.4.0-beta.1"
$Zip = "Rastrio-$Version-Windows-x64.zip"
$Line = Get-Content .\SHA256SUMS.txt |
  Where-Object { $_ -match ([regex]::Escape($Zip) + "$") }
if (-not $Line) { throw "$Zip is missing from SHA256SUMS.txt" }
$Expected = ($Line -split "\s+")[0].ToLowerInvariant()
$Actual = (Get-FileHash ".\$Zip" -Algorithm SHA256).Hash.ToLowerInvariant()
if ($Actual -ne $Expected) { throw "Windows release checksum failed" }
```

Extract the entire portable folder, scan it with the installed antivirus, and
complete `docs/WINDOWS_BETA_TESTING.md`. Record the Windows build, system type,
display scale, SmartScreen or Defender result, PowerPoint version, conversion
matrix, overwrite/cancel behavior, Explorer integration, and OneDrive result.

A simple SmartScreen unrecognized-publisher warning is expected for an unsigned
beta after checksum verification. A malware or threat detection, Smart App
Control block, organization-policy block, missing **Run anyway** option,
crash, or failed conversion is a stop condition. Do not tell a tester to turn
off protection.

## Notarized distribution is a separate pipeline

A future externally trusted build requires an Apple Developer ID Application
certificate, hardened runtime, secure timestamps, notarization, ticket
stapling, and Gatekeeper testing of a quarantined download. None of those steps
is performed by `build_app.sh`; do not add a notarization claim to a release
until a credentialed pipeline performs and verifies all of them.

## Trusted Windows signing is a separate pipeline

The free beta workflow produces an unsigned portable ZIP. A self-signed
certificate does not establish a publicly trusted publisher and does not avoid
SmartScreen reputation warnings. A future Authenticode or Store workflow must
sign the final executable and relevant DLLs before archive hashing, preserve
the verified publisher identity, re-run downloaded-file testing, and update the
release notes. Do not claim the current beta is signed, trusted, or
SmartScreen-reputation-established.
