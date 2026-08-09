# Install Rastrio

This guide is for packaged macOS arm64 and Windows x64 builds. Python and build
tools are not required.

## Choose the correct archive

[Rastrio 0.4.0-beta.1](https://github.com/Differential-3893/Rastrio/releases/tag/v0.4.0-beta.1)
provides both verified platform archives from the same tagged source:

- `Rastrio-0.4.0-beta.1-macOS-arm64.zip`: macOS 26 or later on Apple Silicon
- `Rastrio-0.4.0-beta.1-Windows-x64.zip`: Windows 10 1809 or later, or
  Windows 11 on an x64 processor

Download exactly one platform archive and `SHA256SUMS.txt` from that release.
Only use an archive that is actually attached to the selected GitHub Release.
Native Windows ARM64 is not currently supported. Windows 11 on ARM may emulate
the x64 build, but that configuration is not ARM64-native or part of the normal
release acceptance gate.

Rastrio performs conversion without Python, Homebrew, Poppler, Microsoft
PowerPoint, or Keynote. A compatible presentation application is needed only
to open or edit the finished `.pptx`.

Each public binary release also provides:

- `Rastrio-VERSION-source.zip` — corresponding Rastrio source
- `SHA256SUMS.txt` — SHA-256 hashes for all attached platform binary ZIPs and
  the project source ZIP
- `Rastrio-VERSION-third-party-source.zip` — exact AGPL/LGPL-covered sources
- `THIRD_PARTY_SOURCE_SHA256SUMS.txt` — checksum for that source bundle

GitHub's automatically generated “Source code” links are not substitutes for
the project-generated `Rastrio-VERSION-source.zip`.

## macOS: verify and install

In Terminal, change to the folder containing both downloads and replace the
example release label if needed:

```bash
VERSION=0.4.0-beta.1
grep "Rastrio-${VERSION}-macOS-arm64.zip$" SHA256SUMS.txt \
  | shasum -a 256 -c -
```

The result must end with `OK`. A matching checksum confirms that the archive
matches the published manifest; it does not make an unnotarized app
Apple-trusted.

Then:

1. Double-click `Rastrio-VERSION-macOS-arm64.zip`.
2. Move `Rastrio.app` to Applications.
3. Start `Rastrio.app`.

### First launch of the current unnotarized macOS build

Current macOS builds are ad-hoc signed and **not notarized by Apple**.
Gatekeeper may say that Apple cannot check the app or that the developer cannot
be verified.

Proceed only if the checksum matched and you trust the release source. Apple
documents this exception flow in
[Safely open apps on your Mac](https://support.apple.com/102445):

1. Try to open `Rastrio.app` once, then dismiss the warning.
2. Open **System Settings > Privacy & Security**.
3. Scroll down and click **Open Anyway**.
4. Authenticate if requested and click **Open**.

On a managed Mac, policy may prevent this exception. Contact the administrator
instead of weakening system-wide security. Do not override an alert saying the
app will damage the computer, contains malware, or is damaged. The project does
not recommend clearing quarantine attributes or disabling Gatekeeper.

## Windows: verify and use the portable ZIP

Download the Windows ZIP and `SHA256SUMS.txt` from the same release. Open
PowerShell in that folder, replace the version if needed, and run:

```powershell
$Version = "0.4.0-beta.1"
$Zip = "Rastrio-$Version-Windows-x64.zip"
$Line = Get-Content .\SHA256SUMS.txt |
  Where-Object { $_ -match ([regex]::Escape($Zip) + "$") }
if (-not $Line) {
  throw "$Zip is not listed in SHA256SUMS.txt"
}
$Expected = ($Line -split "\s+")[0].ToLowerInvariant()
$Actual = (Get-FileHash ".\$Zip" -Algorithm SHA256).Hash.ToLowerInvariant()
if ($Actual -ne $Expected) {
  throw "SHA-256 FAILED. Delete the downloads and do not run the app."
}
"SHA-256 OK: $Zip"
```

Continue only if the final line says `SHA-256 OK`.

1. Extract the entire ZIP into its own folder. Do not start `Rastrio.exe` from
   inside the ZIP viewer.
2. Scan the extracted folder with Microsoft Defender or the installed
   antivirus.
3. Start `Rastrio.exe`. It must not request administrator privileges.

### SmartScreen and antivirus

The Windows beta is unsigned. SmartScreen may show **Windows protected your
PC** because the executable has no established publisher reputation. After
verifying the GitHub source and checksum, a personal, unmanaged computer may
offer **More info > Run anyway**.

Do not treat every security message as the same:

- An **unrecognized app/publisher** message is a SmartScreen reputation
  warning.
- A **malware, Trojan, or threat detection** from Defender or another
  antivirus means stop. Do not restore or allow the file; record the detection
  and report it.
- Smart App Control or an organization policy may block unsigned code without
  an override. Do not turn off that protection to run Rastrio; this unsigned
  beta cannot support that computer.

Do not disable SmartScreen, Defender, Smart App Control, or organization policy
globally. Windows beta testers should follow
[the complete acceptance checklist](WINDOWS_BETA_TESTING.md).

## Convert a PDF

Drop a PDF onto the Rastrio window, choose the desired quality, confirm the
output path, and click **Convert to PPTX**. The app saves the output beside the
PDF by default.

All presentation processing stays on the computer. Rastrio does not upload the
PDF or resulting presentation and does not include analytics or telemetry. See
[Privacy](../PRIVACY.md).

## Update or remove

On macOS, quit Rastrio and replace the existing app in Applications. Remove it
by moving `Rastrio.app` to the Trash.

On Windows, quit Rastrio and replace the entire extracted portable folder with
the newly verified folder. Remove it by deleting that folder. The portable
build does not register an uninstaller, service, startup item, PDF association,
or separate converter runtime.
