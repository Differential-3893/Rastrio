# Install Rastrio

This guide is for people using the packaged macOS app. Python and build tools
are not required.

## Requirements

- macOS 26 or later
- An Apple Silicon Mac (`arm64`)

Rastrio performs conversion without Python, Homebrew, Poppler, Microsoft
PowerPoint, or Keynote. PowerPoint or Keynote is needed only to open or edit the
finished `.pptx` file.

## Download and verify

Each release provides these project-generated assets, where `VERSION` is the
release number (for example, `0.3.1`):

- `Rastrio-VERSION-macOS-arm64.zip` — the packaged app
- `Rastrio-VERSION-source.zip` — corresponding source code
- `SHA256SUMS.txt` — SHA-256 hashes for both ZIP files
- `Rastrio-VERSION-third-party-source.zip` — exact source for the bundled
  AGPL- and LGPL-covered dependencies, plus LGPL replacement instructions
- `THIRD_PARTY_SOURCE_SHA256SUMS.txt` — SHA-256 hash for that source bundle

Open this repository's **Releases** page and download the macOS binary ZIP and
`SHA256SUMS.txt`. Download the source ZIP as well if you want to verify the
entire release set or inspect the corresponding source.

In Terminal, change to the folder containing the downloads and verify the
binary. Replace `0.3.1` with the release version you downloaded:

```bash
VERSION=0.3.1
grep "Rastrio-${VERSION}-macOS-arm64.zip$" SHA256SUMS.txt \
  | shasum -a 256 -c -
```

The result should end with `OK`. If it does not, delete the downloads and do
not open the app. A matching checksum confirms that the file matches the
published manifest; it does not make an unnotarized app Apple-trusted.

If you downloaded all three files, verify both archives together:

```bash
shasum -a 256 -c SHA256SUMS.txt
```

## Install

1. Double-click `Rastrio-VERSION-macOS-arm64.zip` to extract it.
2. Move `Rastrio.app` to the Applications folder.
3. Double-click `Rastrio.app` in Applications.

## First launch of the current unnotarized build

Current Rastrio releases are ad-hoc signed and **not notarized by Apple**.
Gatekeeper may therefore say that Apple cannot check the app for malicious
software or that the developer cannot be verified.

Proceed only if you trust the release source and the checksum matched. Apple
documents the following exception flow in
[Safely open apps on your Mac](https://support.apple.com/102445):

1. Try to open `Rastrio.app` once, then dismiss the warning.
2. Open **System Settings**.
3. Select **Privacy & Security**, scroll down, and click **Open Anyway**.
4. When the warning appears again, authenticate if requested and click
   **Open**.

macOS saves the app as an exception after this confirmation. On a managed Mac,
your organization may prevent the exception; contact its administrator rather
than weakening system-wide security.

Do **not** override an alert saying the app will damage your computer, contains
malware, or is damaged. Delete that copy, download it again from the expected
release, recheck the checksum, and report the problem if the alert remains.
This project does not recommend clearing quarantine attributes or disabling
Gatekeeper.

## Convert a PDF

Drop a PDF onto the Rastrio window, choose the desired quality, confirm the
output path, and click **Convert to PPTX**. The app saves the output beside the
PDF by default.

All presentation processing stays on the Mac. Rastrio does not upload the PDF
or resulting presentation and does not include analytics or telemetry. See
[Privacy](../PRIVACY.md) for details.

## Update or remove

To update, quit Rastrio and replace the existing app in Applications with the
new verified release. To uninstall, quit the app and move `Rastrio.app` from
Applications to the Trash. Rastrio does not install a background service or a
separate converter runtime.
