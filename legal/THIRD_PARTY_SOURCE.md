# Third-Party Corresponding Source for Rastrio 0.4.0-beta.1

Rastrio 0.4.0-beta.1 platform binaries are distributed with
`Rastrio-0.4.0-beta.1-third-party-source.zip`. That archive preserves the
unchanged official source archives and the two Windows compatibility patches
listed below. `UPSTREAM_SOURCE_SHA256SUMS.txt` inside the ZIP records the source
archive and patch filenames and SHA-256 hashes; the adjacent
`THIRD_PARTY_SOURCE_SHA256SUMS.txt` release asset verifies the outer ZIP.

The PyMuPDF and MuPDF archives below are verified build inputs for both the
macOS arm64 and Windows x64 binaries. The final Windows portable-directory
inventory must additionally confirm that the listed Qt, PySide6, Shiboken6,
and Qt plug-in sources cover every conveyed module. If Windows packaging adds
a module or native dependency whose corresponding source is not represented
below, the source bundle and this manifest must be updated before publication.

| Component | Official source archive | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| PyMuPDF 1.28.0 | [pymupdf-1.28.0.tar.gz](https://files.pythonhosted.org/packages/8e/e9/6d6c5d6c0a3551bffd47681a6240caf941727f195b45593cf20ab36f018f/pymupdf-1.28.0.tar.gz) | 87,637,751 | `e53f3567403a92da15caa9e7ae0164327fff48817e9f40175367fb9de524258d` |
| MuPDF 1.28.0 | [mupdf-1.28.0-source.tar.gz](https://mupdf.com/downloads/archive/mupdf-1.28.0-source.tar.gz) | 68,923,736 | `21c7f064903154f1c3a7458bee81f130fc36f9b5147ea13328f9980e02d2dea2` |
| PySide6/Shiboken6 6.11.1 | [pyside-setup-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.1-src/pyside-setup-everywhere-src-6.11.1.tar.xz) | 17,963,432 | `6ffd9835bb0dd2c56f061d62f1616bb1707cfc0202b80e3165d6be087f3965e2` |
| Qt Base 6.11.1 | [qtbase-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtbase-everywhere-src-6.11.1.tar.xz) | 50,648,500 | `d9594a31228aa23ad6b531719a29b45f0f3989fe6c136d45767ea179f233c1ac` |
| Qt SVG 6.11.1 | [qtsvg-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtsvg-everywhere-src-6.11.1.tar.xz) | 2,336,944 | `7f3cf02f4824bf03c2c5859ea6db173bf1482a1daf24e6cdf7bc78cfa26a8a94` |
| Qt Image Formats 6.11.1 | [qtimageformats-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtimageformats-everywhere-src-6.11.1.tar.xz) | 2,032,792 | `b2bf6c6845ac175ed7f819145483ba4676f617aaa6a5012c8efee63c8bbac413` |
| Qt Translations 6.11.1 | [qttranslations-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qttranslations-everywhere-src-6.11.1.tar.xz) | 1,684,616 | `37c02c81206594c7bb4edca85ac93e8e55a9836b70c960fde6cb0f8623ec5677` |

| Windows compatibility patch | Target | SHA-256 |
| --- | --- | --- |
| `pymupdf-1.28.0-windows-vs-upgrade-lib-path.patch` | `pymupdf-1.28.0/setup.py` | `868c2296f3fcf871bb2e962e5753274742db591db349370aa017a8c8a619910f` |
| `mupdf-1.28.0-windows-vs-upgrade-link-path.patch` | `mupdf-1.28.0-source/scripts/wrap/__main__.py` | `e3fc34f2dd3189e4b97e5775006e012ac277711153830a6e607033a32f0a007c` |

Both release builds compile PyMuPDF 1.28.0 locally from the listed PyMuPDF
source distribution and MuPDF 1.28.0 source release. The Windows workflow
downloads and hash-verifies both archives, checks their pinned sizes,
archive layouts, and version headers, and then compiles one x64 wheel offline
from those verified local sources. Before compilation it verifies both patch
files, requires the exact upstream target-file SHA-256 and every exact patch
hunk preimage, applies the patches only inside the temporary extraction, and
verifies the resulting target-file SHA-256. The patches make the MuPDF linker
and PyMuPDF wheel assembler consistently use Visual Studio's upgraded parallel
build tree, and canonicalize PyMuPDF's package root before pipcl calculates
wheel member paths. Cached official archives remain unchanged. The final
wheelhouse inventory records the resulting wheel, and the installed and
packaged runtime must report PyMuPDF 1.28.0, MuPDF 1.28.0, and the expected
relative MuPDF source location. The PyMuPDF source distribution does not
contain MuPDF's source, so both
AGPL-covered archives are included. The official MuPDF source release is used
instead of an automatically generated Git tag archive because the upstream
repository uses submodules.

For macOS arm64, the Qt subset matches the code actually conveyed in Rastrio:
QtCore, QtDBus, QtGui, QtNetwork, QtSvg, and QtWidgets; the packaged platform,
image-format, icon, style, TLS, and network plug-ins; the distributed
translations; and the PySide/Shiboken bindings. No Qt QML, Quick, or QtHelp
binary is included. The Windows verifier must separately confirm its Qt DLL
and plug-in subset, including `qwindows.dll`, rather than assuming the macOS
inventory.

The source bundle is created and verified by
`scripts/prepare_third_party_sources.py`. `LGPL_RELINKING.md` explains how to
replace the LGPL-covered libraries or rebuild the application against modified
versions. Upstream links remain provenance references; the release attachment
is the source-conveyance mechanism for this binary release.
