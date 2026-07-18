# Rastrio for macOS

Rastrio turns each page of a PDF into a full-slide image in a PowerPoint
(`.pptx`) file. It accepts ordinary PDF files regardless of which application
created them.

**License: [GNU AGPL version 3 or later (`AGPL-3.0-or-later`)](LICENSE)**

## Install the app

Download the binary ZIP and `SHA256SUMS.txt` from the repository's Releases
page, verify the checksum, extract `Rastrio.app`, and move it to Applications.
See [Installation](docs/INSTALL.md) for the exact steps.

The downloadable app requires:

- macOS 26 or later
- Apple Silicon (`arm64`)

It does **not** require Python, Homebrew, Poppler, or Microsoft PowerPoint to
perform a conversion. PowerPoint or Keynote is needed only if you want to open
or edit the resulting `.pptx` file.

> [!IMPORTANT]
> Current release builds are ad-hoc signed and are **not notarized by Apple**.
> macOS may block the first launch. Follow the documented
> [Apple “Open Anyway” procedure](docs/INSTALL.md#first-launch-of-the-current-unnotarized-build)
> only after checking that the download is from the expected release and its
> checksum matches.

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

PDF conversion is local to your Mac. Rastrio has no account, analytics,
telemetry, upload service, or application-level network feature. PDF pages are
rendered to images in memory; intermediate page images are not written as PNG
files. While saving, Rastrio creates a temporary `.pptx` in the selected output
folder and then promotes it to the final visible file.

macOS may independently perform its normal Gatekeeper and security checks.
Those operating-system checks are separate from Rastrio's PDF processing. See
[the full privacy statement](PRIVACY.md).

## Build from source

Building is a developer workflow and has different requirements from running
the downloaded app. A native Apple Silicon Mac, macOS 26+, Homebrew
`python@3.14`, and the Xcode Command Line Tools are required.

The canonical commands are:

```bash
./setup_env.sh
./check_env.sh
./run_app.sh
./build_app.sh
```

See [Building](docs/BUILD.md) for environment and verification details, and
[Releasing](docs/RELEASING.md) for the versioned binary ZIP, source ZIP,
checksum manifest, and GitHub publication workflow.

## License and source

Rastrio's own source is licensed under
[`AGPL-3.0-or-later`](LICENSE). A corresponding source ZIP is published with
each binary release. Third-party components retain their own licenses; see
[Third-party notices](THIRD_PARTY_NOTICES.md) and the
[source offer](SOURCE_OFFER.md). Exact AGPL/LGPL dependency sources are listed
in [Third-party corresponding source](legal/THIRD_PARTY_SOURCE.md), and
[LGPL relinking instructions](legal/LGPL_RELINKING.md) explain how to replace
or rebuild the dynamically linked Qt components.

PyMuPDF is offered under the GNU AGPL or a commercial license. Anyone
redistributing Rastrio, especially as part of a closed-source product, should
review the AGPL and all third-party terms before distribution.
