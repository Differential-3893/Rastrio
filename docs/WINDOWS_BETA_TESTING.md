# Rastrio Windows Beta Testing

Use this checklist only for an official Rastrio GitHub prerelease. The Windows
beta is unsigned. Do not disable Microsoft Defender, SmartScreen, Smart App
Control, or an organization’s security policy.

## 1. Record the test computer

Open **Settings > System > About** and record:

- Windows edition, version, and OS build:
- System type (`x64-based processor` or `ARM-based processor`):
- Display scale (**Settings > System > Display > Scale**):
- PowerPoint or LibreOffice Impress version:
- Smart App Control state, if shown under **Windows Security > App & browser
  control**:

The supported beta target is Windows 10 1809 or later or Windows 11 on an x64
processor. Windows ARM64 is not a native supported target.

## 2. Download and verify the ZIP

From the same GitHub prerelease, download:

- `Rastrio-VERSION-Windows-x64.zip`
- `SHA256SUMS.txt`

Open PowerShell in the download folder, set the version, and run:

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

## 3. Scan and start safely

1. Extract the entire ZIP. Do not run `Rastrio.exe` from inside the ZIP viewer.
2. Scan the extracted folder with Microsoft Defender or the installed
   antivirus.
3. Start `Rastrio.exe`.

Interpret security messages carefully:

- **SmartScreen says “Windows protected your PC” or “unrecognized app”:** this
  is an unsigned-publisher/reputation warning. Recheck the GitHub source and
  SHA-256 before deciding whether to select **More info > Run anyway**.
- **Defender or another antivirus reports malware, a Trojan, or a threat:**
  stop. Do not restore, allow, or disable protection. Record the exact
  detection name and take a screenshot.
- **Smart App Control or organization policy blocks the app with no allowed
  continuation:** stop and report the block. Do not weaken the computer’s
  policy for this beta.

Record whether SmartScreen appeared and the exact publisher text shown.

## 4. Check the interface

- [ ] Rastrio starts without Python installed and without requesting
      administrator privileges.
- [ ] The window and taskbar icons look correct.
- [ ] Text and buttons are not clipped at the recorded display scale.
- [ ] Light and dark system themes remain readable.
- [ ] `Ctrl+O`, `Ctrl+Enter`, and **Show in Folder** work.

## 5. Convert representative PDFs

Use non-confidential test files and check:

- [ ] a normal 16:9 PDF at 220 DPI;
- [ ] a 4:3 PDF;
- [ ] a PDF containing mixed page ratios;
- [ ] a PDF stored in a path containing Korean characters, spaces, and
      parentheses;
- [ ] a multi-page PDF at 450 DPI; and
- [ ] a password-protected PDF, which should show a clear unsupported-file
      message rather than crash.

For every successful conversion:

- [ ] the PPTX slide count equals the PDF page count;
- [ ] the first page controls the deck aspect ratio;
- [ ] differently shaped pages are centered without stretching;
- [ ] the output opens in PowerPoint or LibreOffice Impress; and
- [ ] text, equations, colors, annotations, and image quality look correct.

## 6. Test saving and cancellation

- [ ] Convert to a filename that already exists. **Replace** must be explicit,
      and canceling the prompt must preserve the old file.
- [ ] Keep the existing PPTX open in PowerPoint and try to replace it. Rastrio
      should report a useful error without corrupting the old file.
- [ ] Cancel a long conversion. No completed output should be claimed.
- [ ] After success, failure, and cancellation, check the output folder for a
      leftover temporary `.pptx`.
- [ ] Repeat one conversion in a local folder and one in a OneDrive folder.
- [ ] Close the app during conversion and confirm that it asks before
      canceling.

## 7. Report the result

Send this completed summary:

```text
Rastrio version:
ZIP SHA-256: OK / FAILED
Windows edition, version, build:
System type:
Display scale:
PowerPoint/LibreOffice version:
Smart App Control state:
SmartScreen shown: yes / no
Antivirus result:

16:9: pass / fail
4:3: pass / fail
Mixed ratios: pass / fail
Korean path: pass / fail
450 DPI multi-page: pass / fail
Overwrite: pass / fail
Cancel: pass / fail
OneDrive: pass / fail
Show in Folder: pass / fail

Unexpected temporary files:
Exact error text:
Steps to reproduce:
Screenshots or sample output:
Overall: pass / fail
```

Do not publish the beta as a stable or latest release until this checklist and
the automated Windows release verification both pass.
