# Rastrio

Rastrio turns each page of a PDF into a full-slide image in a PowerPoint
(`.pptx`) file. It accepts ordinary PDF files regardless of which application
created them.

**License: [GNU AGPL version 3 or later (`AGPL-3.0-or-later`)](LICENSE)**

## Download and install

The current cross-platform prerelease is
[Rastrio 0.4.0-beta.1](https://github.com/Differential-3893/Rastrio/releases/tag/v0.4.0-beta.1).
It provides both platform archives from the same tagged source:

- `Rastrio-0.4.0-beta.1-macOS-arm64.zip` — macOS 26 or later on Apple Silicon
- `Rastrio-0.4.0-beta.1-Windows-x64.zip` — Windows 10 1809 or later, or
  Windows 11 on an x64 processor

Download exactly one platform archive and `SHA256SUMS.txt` from that release.
Use only an archive actually attached to an official GitHub Release; source
support for a platform does not by itself mean that a verified binary has been
published.

The Windows archive is a portable folder rather than an installer. Extract the
whole folder before starting `Rastrio.exe`; do not run the executable from
inside the ZIP. Native Windows ARM64 is not currently a supported release
target. Windows 11 on ARM may run the x64 build under emulation, but that is not
an ARM64-native or fully validated configuration.

The packaged app does **not** require Python, Homebrew, Poppler, or Microsoft
PowerPoint to perform a conversion. PowerPoint, Keynote, or a compatible
presentation application is needed only to open or edit the resulting
`.pptx`.

See [Installation](docs/INSTALL.md) for checksum and first-launch instructions.

> [!IMPORTANT]
> macOS builds are ad-hoc signed and are **not notarized by Apple**. Windows
> beta builds are unsigned and may show a Microsoft Defender SmartScreen
> “Windows protected your PC” warning. Proceed only after checking the GitHub
> source and SHA-256 checksum. Never disable Gatekeeper, SmartScreen, Microsoft
> Defender, Smart App Control, or an organization’s security policy to run
> Rastrio. A malware or threat detection is not the same as an
> unrecognized-publisher warning: stop and report an actual detection.

## Use Rastrio

1. Open Rastrio and drop a PDF onto the window, or click the selection area.
2. Choose a quality preset.
3. Confirm the output path and click **Convert to PPTX**.

The default output is `source-name.pptx` beside the source PDF. Available
presets are 150, 220, 300, and 450 DPI; 220 DPI is the recommended default.

Rastrio uses the first PDF page's aspect ratio for the deck. Pages with a
different ratio are centered on a white background without distortion. Each
slide is an image, so its text, equations, and shapes are not individually
editable in PowerPoint. Password-protected PDFs are not currently supported.

## Privacy

PDF conversion is local to the computer. Rastrio has no account, analytics,
telemetry, upload service, or application-level network feature. PDF pages are
rendered to images in memory; intermediate page images are not written as PNG
files. While saving, Rastrio creates a temporary `.pptx` in the selected output
folder and then promotes it to the selected final filename.

The operating system, antivirus software, a cloud-synced folder, or a network
filesystem may independently scan, synchronize, or retain files. Those actions
are separate from Rastrio's PDF processing. See
[the full privacy statement](PRIVACY.md).

## Build from source

PyInstaller is not a cross-compiler. Build the macOS archive on macOS and the
Windows archive on Windows. Both workflows use Python 3.14 and run platform
checks, tests, packaged self-tests, archive extraction checks, legal-resource
checks, and checksum verification.

- macOS: `./setup_env.sh`, `./check_env.sh`, `./run_app.sh`,
  `./build_app.sh`
- Windows x64: use the pinned Windows lock and `build_windows.ps1`; the
  canonical automated environment is the repository's Windows GitHub Actions
  workflow

See [Building](docs/BUILD.md) for exact requirements. A Windows binary must not
be published until its final `.exe`, `.dll`, `.pyd`, Qt plugin, and bundled
runtime inventory has been reviewed against the notices and corresponding
source set.

## Release safety

Windows support is beta until a downloaded release archive has passed both the
automated Windows pipeline and the
[Windows beta acceptance checklist](docs/WINDOWS_BETA_TESTING.md) on a normal
Windows desktop. Headless CI cannot validate SmartScreen, desktop antivirus
behavior, Explorer integration, display scaling, or PowerPoint interoperability.

See [Releasing](docs/RELEASING.md) for the versioned binary ZIPs, corresponding
source ZIP, checksum manifests, exact third-party source bundle, and draft or
prerelease workflow.

## License and source

Rastrio's own source is licensed under
[`AGPL-3.0-or-later`](LICENSE). A corresponding source ZIP is published beside
each binary release at no additional charge. Third-party components retain
their own licenses; see [Third-party notices](THIRD_PARTY_NOTICES.md) and
[source availability](SOURCE_OFFER.md).

Exact AGPL/LGPL dependency sources are listed in
[Third-party corresponding source](legal/THIRD_PARTY_SOURCE.md).
[LGPL relinking instructions](legal/LGPL_RELINKING.md) explain how recipients
can replace or rebuild the dynamically linked Qt components on macOS and
Windows. PyMuPDF is offered under the GNU AGPL or a commercial license; this
open-source distribution uses the AGPL option.
