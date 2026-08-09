# Rastrio 0.4.0-beta.1

This cross-platform prerelease provides macOS arm64 and Windows x64 builds from
the same tagged source. It adds Rastrio's first Windows x64 build while keeping
the macOS application available on the same download page.

## Download

Download `SHA256SUMS.txt` and exactly one archive for the computer that will
run Rastrio:

- `Rastrio-0.4.0-beta.1-macOS-arm64.zip` — macOS 26 or later on Apple Silicon
- `Rastrio-0.4.0-beta.1-Windows-x64.zip` — Windows 10 version 1809 or later,
  or Windows 11 on an x64 processor
- `SHA256SUMS.txt`

The same prerelease also provides the corresponding source materials:

- `Rastrio-0.4.0-beta.1-source.zip`
- `Rastrio-0.4.0-beta.1-third-party-source.zip`
- `THIRD_PARTY_SOURCE_SHA256SUMS.txt`

Verify the selected ZIP against `SHA256SUMS.txt`. On macOS, extract the macOS
ZIP, move `Rastrio.app` to Applications, and follow the documented first-launch
procedure. On Windows, extract the entire portable folder, scan it with the
installed antivirus, and then start `Rastrio.exe`. See the
[platform installation guide](https://github.com/Differential-3893/Rastrio/blob/v0.4.0-beta.1/docs/INSTALL.md)
for complete instructions. Python, Poppler, and Microsoft PowerPoint are not
required for conversion.

## What is new

- Native Windows x64 portable packaging with a Windows taskbar icon.
- Windows Explorer integration and Windows-safe output-file handling.
- Responsive light and dark interfaces down to a 500 x 400 window.
- Automated Windows Server 2022 build verification and an independent Windows
  Server 2025 fresh-extraction smoke test.
- PE architecture, manifest, version, icon, legal-resource, and native-binary
  inventory checks.
- Deterministic archive creation, executable JSON self-tests, exact dependency
  pins, source-built PyMuPDF wheel SHA-256 provenance, and release checksums.
- Hash-pinned MuPDF and PyMuPDF compatibility patches for consistent Visual
  Studio upgraded-tree linking and wheel assembly.

Rastrio continues to preserve the first PDF page's aspect ratio in the
PowerPoint deck and centers differently shaped pages without distortion.
Conversion remains local, with no account, analytics, telemetry, or upload
service.

## Platform security notices

### macOS arm64

The macOS build is ad-hoc signed and is **not notarized by Apple**. After
checking the published SHA-256, first launch may require Apple's documented
**Open Anyway** procedure in System Settings. Do not disable Gatekeeper or
override an alert that identifies malware or says the app is damaged.

### Windows x64 beta

The Windows build is unsigned. Microsoft Defender SmartScreen may show
**Windows protected your PC** or **Unknown publisher**. That reputation warning
is different from a malware detection. Verify the GitHub source and SHA-256
checksum before proceeding. Do not disable SmartScreen, Defender, Smart App
Control, or an organization's security policy. Stop and report any actual
malware or threat detection.

This release remains a prerelease because Windows support is still a beta lane.
The Windows archive has passed the automated Windows pipeline and an external
normal-desktop test. Additional testers can use the
[Windows beta checklist](https://github.com/Differential-3893/Rastrio/blob/v0.4.0-beta.1/docs/WINDOWS_BETA_TESTING.md)
to evaluate PowerPoint or LibreOffice interoperability and real desktop edge
cases.
