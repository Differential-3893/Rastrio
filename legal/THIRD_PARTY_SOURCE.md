# Third-Party Corresponding Source for Rastrio 0.3.1

The Rastrio 0.3.1 macOS arm64 binary is distributed with
`Rastrio-0.3.1-third-party-source.zip`. That archive preserves the unchanged
official source archives listed below. `UPSTREAM_SOURCE_SHA256SUMS.txt` inside
the ZIP records the same filenames and SHA-256 hashes; the adjacent
`THIRD_PARTY_SOURCE_SHA256SUMS.txt` release asset verifies the outer ZIP.

| Component | Official source archive | Bytes | SHA-256 |
| --- | --- | ---: | --- |
| PyMuPDF 1.28.0 | [pymupdf-1.28.0.tar.gz](https://files.pythonhosted.org/packages/8e/e9/6d6c5d6c0a3551bffd47681a6240caf941727f195b45593cf20ab36f018f/pymupdf-1.28.0.tar.gz) | 87,637,751 | `e53f3567403a92da15caa9e7ae0164327fff48817e9f40175367fb9de524258d` |
| MuPDF 1.28.0 | [mupdf-1.28.0-source.tar.gz](https://mupdf.com/downloads/archive/mupdf-1.28.0-source.tar.gz) | 68,923,736 | `21c7f064903154f1c3a7458bee81f130fc36f9b5147ea13328f9980e02d2dea2` |
| PySide6/Shiboken6 6.11.1 | [pyside-setup-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.1-src/pyside-setup-everywhere-src-6.11.1.tar.xz) | 17,963,432 | `6ffd9835bb0dd2c56f061d62f1616bb1707cfc0202b80e3165d6be087f3965e2` |
| Qt Base 6.11.1 | [qtbase-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtbase-everywhere-src-6.11.1.tar.xz) | 50,648,500 | `d9594a31228aa23ad6b531719a29b45f0f3989fe6c136d45767ea179f233c1ac` |
| Qt SVG 6.11.1 | [qtsvg-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtsvg-everywhere-src-6.11.1.tar.xz) | 2,336,944 | `7f3cf02f4824bf03c2c5859ea6db173bf1482a1daf24e6cdf7bc78cfa26a8a94` |
| Qt Image Formats 6.11.1 | [qtimageformats-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtimageformats-everywhere-src-6.11.1.tar.xz) | 2,032,792 | `b2bf6c6845ac175ed7f819145483ba4676f617aaa6a5012c8efee63c8bbac413` |
| Qt Translations 6.11.1 | [qttranslations-everywhere-src-6.11.1.tar.xz](https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qttranslations-everywhere-src-6.11.1.tar.xz) | 1,684,616 | `37c02c81206594c7bb4edca85ac93e8e55a9836b70c960fde6cb0f8623ec5677` |

Rastrio builds PyMuPDF 1.28.0 locally from the listed PyMuPDF source
distribution and the listed MuPDF 1.28.0 source release, then verifies both
runtime version identifiers before packaging. The PyMuPDF source distribution
does not contain MuPDF's source, so both AGPL-covered archives are included.
The official MuPDF source release is used instead of an automatically generated
Git tag archive because the upstream repository uses submodules.

The Qt subset matches the code actually conveyed in Rastrio: QtCore, QtDBus,
QtGui, QtNetwork, QtSvg, and QtWidgets; the packaged platform, image-format,
icon, style, TLS, and network plug-ins; the distributed translations; and the
PySide/Shiboken bindings. No Qt QML, Quick, or QtHelp binary is included.

The source bundle is created and verified by
`scripts/prepare_third_party_sources.py`. `LGPL_RELINKING.md` explains how to
replace the LGPL-covered libraries or rebuild the application against modified
versions. Upstream links remain provenance references; the release attachment
is the source-conveyance mechanism for this binary release.
