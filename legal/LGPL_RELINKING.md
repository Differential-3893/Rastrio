# Replacing the LGPL-Covered Qt Libraries in Rastrio 0.4.0-beta.1

Rastrio uses Qt 6.11.1, PySide6 Essentials 6.11.1, and Shiboken6 6.11.1
under the GNU Lesser General Public License, version 3 only. The application
uses dynamically loaded libraries: `@rpath` frameworks on macOS and replaceable
DLL/PYD files in the Windows portable directory. You may study, modify,
replace, and reverse engineer the LGPL-covered parts as needed to debug those
modifications. Rastrio imposes no additional restriction on those rights.

The LGPLv3 and the GPLv3 text that it incorporates are supplied in
`legal/licenses/LGPL-3.0.txt` and `legal/licenses/GPL-3.0.txt`. The exact source
archives used for this release are identified in `THIRD_PARTY_SOURCE.md` and
are distributed with the binary as
`Rastrio-0.4.0-beta.1-third-party-source.zip`.

These are engineering instructions, not legal advice. Work on a copy of the
application and keep the original release ZIP so that you can restore it.

## Direct library replacement on macOS

Set the path to the copy you want to modify:

```bash
APP="/path/to/Rastrio.app"
PYSIDE="$APP/Contents/Frameworks/PySide6"
SHIBOKEN="$APP/Contents/Frameworks/shiboken6"
QT_LIB="$PYSIDE/Qt/lib"
QT_PLUGINS="$PYSIDE/Qt/plugins"
QT_TRANSLATIONS="$APP/Contents/Resources/PySide6/Qt/translations"
```

Interface-compatible arm64 replacements can be installed at the same relative
paths. The Rastrio 0.4.0-beta.1 bundle contains these Qt frameworks:

```text
QtCore.framework
QtDBus.framework
QtGui.framework
QtNetwork.framework
QtSvg.framework
QtWidgets.framework
```

Replace a modified framework under `$QT_LIB`, a modified Qt plug-in under the
matching path in `$QT_PLUGINS`, and modified `.qm` translation files under
`$QT_TRANSLATIONS`.

For PySide or Shiboken modifications, replace the applicable files while
preserving their bundle-relative names. The corresponding entries under
`Contents/Resources` are PyInstaller symlinks to these `Contents/Frameworks`
locations and do not require a second copy:

```text
PySide6/QtCore.abi3.so
PySide6/QtDBus.abi3.so
PySide6/QtGui.abi3.so
PySide6/QtNetwork.abi3.so
PySide6/QtWidgets.abi3.so
PySide6/libpyside6.abi3.6.11.dylib
shiboken6/Shiboken.abi3.so
shiboken6/libshiboken6.abi3.6.11.dylib
```

The replacements must retain arm64 architecture, Qt 6.11 ABI compatibility,
framework layout, install names, and `@rpath` dependencies. Inspect them with:

```bash
file "/path/to/replacement"
lipo -info "/path/to/replacement"
otool -L "/path/to/replacement"
```

Rastrio's public build is ad-hoc signed. After replacing a library, re-sign the
modified copy with macOS's free ad-hoc identity and verify it:

```bash
/usr/bin/codesign --force --deep --sign - --timestamp=none "$APP"
/usr/bin/codesign --verify --deep --strict --verbose=2 "$APP"
"$APP/Contents/MacOS/Rastrio" --self-test
```

Then launch the copy and convert a test PDF. A downloaded, modified app may
still trigger Gatekeeper because it is not Apple-notarized. Follow the
documented **System Settings > Privacy & Security > Open Anyway** procedure;
neither a paid Developer ID nor removal of quarantine metadata is required to
exercise these replacement rights.

## Direct library replacement on Windows

The unsigned Windows x64 beta is distributed as a portable one-folder
PyInstaller application. Work on an extracted copy and keep the original ZIP.
A typical layout places bundled runtime files under `_internal`, but the exact
layout is recorded by the release's verified bundle inventory. Locate the
LGPL-covered files in PowerShell:

```powershell
$App = (Resolve-Path "C:\path\to\Rastrio").Path
Get-ChildItem $App -Recurse -File |
  Where-Object {
    $_.Name -like "Qt6*.dll" -or
    $_.Name -like "pyside6*.dll" -or
    $_.Name -like "shiboken6*.dll" -or
    $_.Name -like "Qt*.pyd" -or
    $_.Name -like "Shiboken*.pyd" -or
    $_.Name -eq "qwindows.dll"
  } |
  Select-Object FullName
```

Depending on the verified PyInstaller layout, the replaceable files include:

```text
_internal\PySide6\Qt\bin\Qt6Core.dll
_internal\PySide6\Qt\bin\Qt6Gui.dll
_internal\PySide6\Qt\bin\Qt6Network.dll
_internal\PySide6\Qt\bin\Qt6Svg.dll
_internal\PySide6\Qt\bin\Qt6Widgets.dll
_internal\PySide6\Qt\plugins\platforms\qwindows.dll
_internal\PySide6\QtCore.pyd
_internal\PySide6\QtGui.pyd
_internal\PySide6\QtWidgets.pyd
_internal\PySide6\pyside6.abi3.dll
_internal\shiboken6\Shiboken.pyd
_internal\shiboken6\shiboken6.abi3.dll
```

This list is illustrative, not a substitute for the final inventory. Replace
only files actually present in the release and preserve their bundle-relative
names. Replacements must be Windows x64, interface-compatible with Qt 6.11.1,
and built against compatible compiler and runtime ABIs. Qt plug-ins must remain
under the matching plug-in subdirectory.

The public beta is unsigned, so no paid certificate or re-signing step is
required after replacement. If a future Rastrio build is Authenticode-signed,
changing any signed executable or DLL invalidates that signature; test the
modified copy as an explicitly modified, unsigned build. Do not disable
Microsoft Defender, SmartScreen, Smart App Control, or organization policy.

Run the packaged self-test from PowerShell, then perform a visible conversion:

```powershell
$Process = Start-Process "$App\Rastrio.exe" `
  -ArgumentList "--self-test" -Wait -PassThru
if ($Process.ExitCode -ne 0) {
  throw "Rastrio self-test failed with exit code $($Process.ExitCode)"
}
```

An unsigned downloaded application may show a SmartScreen
“Windows protected your PC” warning. That reputation warning is separate from
the right to replace LGPL components. Proceed only after verifying the release
source and checksum. If Defender or another security product reports malware
or a threat, stop and report the detection rather than disabling protection.

## Full rebuild with modified Qt or PySide

For changes that are not binary-compatible on macOS:

1. Build shared arm64 Qt 6.11.1 libraries from the supplied `qtbase`, `qtsvg`,
   `qtimageformats`, and `qttranslations` source archives.
2. Build `pyside-setup` 6.11.1 against that Qt using the matching `qtpaths`,
   `--ignore-git`, `--parallel`, and `--standalone` options, then create the
   PySide6 Essentials and Shiboken6 wheels.
3. Create Rastrio's normal Python 3.14 environment with `./setup_env.sh`.
4. Force-install both locally built 6.11.1 wheels with `pip --no-deps`, replacing
   the official wheels selected by the lock file.
5. Run `./check_env.sh` and `./build_app.sh`.

Qt documents the detailed platform build procedures at:

- <https://doc.qt.io/qt-6/build-sources.html>
- <https://doc.qt.io/qtforpython-6/building_from_source/macOS.html>
- <https://doc.qt.io/qtforpython-6/package_details.html>

For Windows x64, build shared x64 Qt 6.11.1 and matching PySide6/Shiboken6
wheels with MSVC 2022 from the supplied source archives. Create the normal
Python 3.14 x64 environment described in `docs/BUILD.md`, replace the official
PySide6/Shiboken6 packages with the locally built wheels using `pip --no-deps`,
then run the Windows tests and `build_windows.ps1`. The Windows build and
relinking references are:

- <https://doc.qt.io/qt-6/windows-building.html>
- <https://doc.qt.io/qtforpython-6/building_from_source/windows.html>
- <https://doc.qt.io/qtforpython-6/package_details.html>

The resulting portable directory must pass the complete Windows binary
inventory, legal-resource, packaged self-test, archive-extraction, and manual
beta acceptance gates before redistribution.

If an incompatible change also requires application changes, modify Rastrio's
AGPL-covered source and rebuild the combined work. The corresponding Rastrio
source is supplied separately as `Rastrio-0.4.0-beta.1-source.zip`.
