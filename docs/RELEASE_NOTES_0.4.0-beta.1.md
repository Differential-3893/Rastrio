# Rastrio 0.4.0-beta.1

This prerelease adds the first Windows x64 build of Rastrio. It is intended for
testing on Windows 10 version 1809 or later and Windows 11. Native Windows
ARM64 is not supported.

## Download

To run Rastrio on Windows, download these two files:

- `Rastrio-0.4.0-beta.1-Windows-x64.zip`
- `SHA256SUMS.txt`

The same prerelease also provides the corresponding source materials:

- `Rastrio-0.4.0-beta.1-source.zip`
- `Rastrio-0.4.0-beta.1-third-party-source.zip`
- `THIRD_PARTY_SOURCE_SHA256SUMS.txt`

Verify the ZIP against `SHA256SUMS.txt`, extract the entire portable folder,
scan it with the installed antivirus, and then start `Rastrio.exe`. Python,
Poppler, and Microsoft PowerPoint are not required for conversion.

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

## Important beta notice

The Windows build is unsigned. Microsoft Defender SmartScreen may show
**Windows protected your PC** or **Unknown publisher**. That reputation warning
is different from a malware detection. Verify the GitHub source and SHA-256
checksum before proceeding. Do not disable SmartScreen, Defender, Smart App
Control, or an organization's security policy. Stop and report any actual
malware or threat detection.

This release remains a prerelease until the downloaded archive passes the
[Windows beta testing checklist](WINDOWS_BETA_TESTING.md) on a normal Windows
desktop, including PowerPoint or LibreOffice interoperability, display scaling,
Explorer integration, Korean and space-containing paths, cancellation,
overwrite protection, and OneDrive output.

The macOS build remains ad-hoc signed and is not notarized by Apple. macOS users
who prefer the previously tested public build can continue using Rastrio
0.3.1.
