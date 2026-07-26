# Third-Party Notices

This notice applies to Rastrio 0.4.0-beta.1 platform binaries only after the
final bundle for that platform has passed the inventory gate below. The
macOS arm64 and Windows x64 portable build targets share the application
dependencies listed here, but platform runtimes and native libraries can
differ. Rastrio is licensed separately under the GNU Affero General Public
License, version 3 or later, as stated in `LICENSE`.

The versions below come from the locked build inputs and must be confirmed
against each final packaged application before publication. Copyright remains
with the respective authors. A project name or trademark is used only to
identify the software that Rastrio includes.

## Platform bundle inventory gate

Before any Windows binary is published, the final extracted portable directory
must be inspected after PyInstaller has completed. The release verifier must
record and review:

- every `.exe`, `.dll`, and `.pyd`, including architecture and version where
  available;
- the embedded CPython runtime and its native dependencies;
- every PySide6, Shiboken6, and Qt DLL and plug-in, including
  `platforms/qwindows.dll`;
- Pillow image-codec libraries and other native wheel contents;
- PyMuPDF and MuPDF runtime version identifiers and source provenance; and
- any Microsoft runtime or other system-adjacent library actually copied into
  the portable folder.

The inventory must be compared with this notice, the bundled texts under
`legal/licenses/`, and `legal/THIRD_PARTY_SOURCE.md`. A missing notice,
unexpected binary, architecture mismatch, or unaccounted dependency blocks
publication even if the application self-test passes. The Windows ZIP,
inventory result, source ZIP, and notices must all come from the same clean
tagged source tree. Windows CI artifacts are beta inputs until the downloaded
archive also passes `docs/WINDOWS_BETA_TESTING.md`.

## Runtime components

| Component | Version | License used for this distribution | Upstream source and license information |
| --- | ---: | --- | --- |
| CPython | 3.14.6 | Python Software Foundation License Version 2 and the historical Python license stack | <https://docs.python.org/3/license.html> |
| PyMuPDF | 1.28.0 | GNU Affero General Public License 3.0 | <https://github.com/pymupdf/PyMuPDF>, <https://pymupdf.readthedocs.io/en/latest/> |
| MuPDF engine | 1.28.0 | GNU Affero General Public License 3.0 or later | <https://mupdf.com/releases/history> |
| PySide6 Essentials | 6.11.1 | LGPL-3.0-only | <https://code.qt.io/cgit/pyside/pyside-setup.git/>, <https://doc.qt.io/qtforpython-6/licenses.html> |
| Shiboken6 | 6.11.1 | LGPL-3.0-only | <https://code.qt.io/cgit/pyside/pyside-setup.git/>, <https://doc.qt.io/qtforpython-6/licenses.html> |
| Pillow | 12.2.0 | MIT-CMU, plus the licenses of native libraries included by its wheel | <https://github.com/python-pillow/Pillow>, <https://github.com/python-pillow/Pillow/blob/12.2.0/LICENSE> |
| python-pptx | 1.0.2 | MIT | <https://github.com/scanny/python-pptx> |
| lxml | 6.1.1 | BSD-3-Clause, with separately licensed bundled resources | <https://github.com/lxml/lxml>, <https://github.com/lxml/lxml/tree/lxml-6.1.1/doc/licenses> |
| XlsxWriter | 3.2.9 | BSD-2-Clause | <https://github.com/jmcnamara/XlsxWriter> |
| typing_extensions | 4.15.0 | PSF-2.0 | <https://github.com/python/typing_extensions> |
| PyInstaller bootloader and runtime hooks | 6.21.0 | GPL-2.0-or-later WITH PyInstaller Bootloader Exception; runtime hooks are Apache-2.0 | <https://github.com/pyinstaller/pyinstaller>, <https://pyinstaller.org/en/stable/license.html> |

The application also contains dynamically loaded Qt 6.11.1 libraries and the
third-party components shipped in the Qt for Python wheels. Qt publishes the
applicable component-by-component notices at
<https://doc.qt.io/qt-6/licenses-used-in-qt.html> and the Qt for Python notices
at <https://doc.qt.io/qtforpython-6/licenses.html>.

The Pillow 12.2.0 wheel supplies image codecs and supporting libraries,
including builds of libavif, Brotli, Little CMS, libjpeg-turbo, FreeType,
HarfBuzz, OpenJPEG, libpng, libwebp, libtiff, XZ/liblzma, X11 Xau/XCB, and
zlib-ng. Their copyright and license notices are collected in Pillow's
upstream `LICENSE` linked in the table above. Those component licenses, rather
than the Pillow license alone, govern the corresponding native libraries.

The packaged Homebrew CPython runtime in the macOS arm64 build also links the
following independently licensed libraries observed in that Rastrio
0.4.0-beta.1 bundle:

| Library | Bundled version | License | Upstream |
| --- | ---: | --- | --- |
| OpenSSL | 3.6.2 | Apache-2.0 | <https://openssl-library.org/source/> |
| Zstandard | 1.5.7 | BSD-3-Clause and additional licenses for bundled source portions | <https://github.com/facebook/zstd> |
| mpdecimal | 4.0.1 | BSD-2-Clause | <https://www.bytereef.org/mpdecimal/> |
| XZ Utils / liblzma | 5.8.3 | 0BSD and GPL-2.0-or-later, depending on the source portion | <https://tukaani.org/xz/> |

## Required notices

### PyMuPDF 1.28.0 and MuPDF 1.28.0

The installed PyMuPDF distribution states exactly:

> Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License

Rastrio's open-source distribution uses the GNU AGPL 3.0 option. The complete
GNU AGPL version 3 text is reproduced in `LICENSE`. The corresponding source
arrangements for Rastrio and bundled AGPL-covered components are described in
`SOURCE_OFFER.md`.

The verified macOS arm64 package and Windows x64 beta both build PyMuPDF from
the conveyed PyMuPDF and MuPDF source archives. The Windows build creates its
own x64 wheel from those verified sources, records that wheel's SHA-256 in the
final wheelhouse inventory, and verifies the PyMuPDF version, MuPDF version,
and stable source-build provenance before packaging. Two conveyed,
hash-verified compatibility patches make the MuPDF linker and PyMuPDF wheel
assembler use Visual Studio's upgraded build tree; they are applied only to a
temporary extraction after exact upstream-file verification. Neither platform
release path substitutes an unrelated prebuilt PyMuPDF binary. A source,
patch, runtime, or inventory mismatch blocks publication.

Artifex, MuPDF, and their logos and marks belong to their respective owners.
No commercial Artifex license is asserted by this distribution.

### Qt for Python, PySide6, Shiboken6, and Qt 6.11.1

The installed PySide6 Essentials and Shiboken6 metadata states:

> LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only

Rastrio uses these components under LGPL-3.0-only. The GNU LGPL version 3 and
the GNU GPL version 3 incorporated by it are bundled under
`legal/licenses/LGPL-3.0.txt` and `legal/licenses/GPL-3.0.txt`. The same texts
are published by GNU at <https://www.gnu.org/licenses/lgpl-3.0.html> and
<https://www.gnu.org/licenses/gpl-3.0.html>.

Recipients may replace or modify the LGPL-covered libraries and reverse
engineer the combined work when necessary to debug those modifications, as
required by LGPLv3. Rastrio's license does not impose an additional restriction
on those rights. The exact Qt and Qt for Python source archives conveyed with
this release are recorded in `legal/THIRD_PARTY_SOURCE.md`.
`legal/LGPL_RELINKING.md` gives practical macOS framework replacement, Windows
DLL replacement, signing-impact, and full-rebuild instructions.

### CPython 3.14.6

Python was created by Guido van Rossum and is maintained by the Python Software
Foundation and contributors. Python software and documentation are licensed
under the Python Software Foundation License Version 2, with historical and
component-specific licenses reproduced in the CPython source distribution:
<https://docs.python.org/3/license.html>.

The PSF license requires retention of the PSF license agreement and copyright
notice when Python is redistributed. Rastrio does not claim ownership of the
bundled Python runtime.

### Pillow 12.2.0

Copyright (c) 1997-2011 by Secret Labs AB

Copyright (c) 1995-2011 by Fredrik Lundh and contributors

Copyright (c) 2010 by Jeffrey 'Alex' Clark and contributors

Pillow is licensed under the MIT-CMU License. Permission to use, copy, modify,
and distribute Pillow and its documentation for any purpose and without fee is
granted provided that its copyright and permission notices appear in copies
and supporting documentation, and the names of Secret Labs AB or the author
are not used in advertising or publicity without prior written permission.
Pillow and its authors provide the software without warranty. The complete
Pillow and native-library notices are in the upstream `LICENSE` identified
above and must accompany a public binary release.

### python-pptx 1.0.2

The MIT License

Copyright (c) 2013 Steve Canny, <https://github.com/scanny>

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

### lxml 6.1.1

BSD 3-Clause License

Copyright (c) 2004 Infrae. All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
   this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.
3. Neither the name of Infrae nor the names of its contributors may be used to
   endorse or promote products derived from this software without specific
   prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.

lxml also contains ElementTree-derived code, lxml.html/cssselect code, and ISO
Schematron XSL and RelaxNG resources under their respective notices. The exact
resource notices for version 6.1.1 are part of the upstream source tree linked
above and must remain available with the distributed corresponding source.

### XlsxWriter 3.2.9

BSD 2-Clause License

Copyright (c) 2013-2025, John McNamara <jmcnamara@cpan.org>

All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice,
   this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.

### typing_extensions 4.15.0

typing_extensions is licensed under the Python Software Foundation License
Version 2. Its complete license text is available in the upstream source at
<https://github.com/python/typing_extensions/blob/4.15.0/LICENSE> and in the
Python license stack linked above.

### PyInstaller 6.21.0

Copyright (c) 2010-2023, PyInstaller Development Team

Copyright (c) 2005-2009, Giovanni Bajo

Based on previous work copyright (c) 2002 McMillan Enterprises, Inc.

PyInstaller is GPL-2.0-or-later. Its Bootloader Exception grants unlimited
permission to link or embed the compiled bootloader and related files into
combinations with other programs and to distribute those combinations without
restriction arising solely from those embedded files. PyInstaller runtime
hooks are Apache-2.0. The complete terms are at
<https://pyinstaller.org/en/stable/license.html>.

Rastrio includes the PyInstaller notice for transparency. The Bootloader
Exception does not replace or weaken the AGPL and LGPL obligations of Rastrio,
PyMuPDF/MuPDF, Qt, PySide6, Shiboken6, or any other bundled dependency. If a
modified PyInstaller bootloader is distributed to reduce antivirus false
positives, the corresponding modifications to PyInstaller itself must also be
handled under PyInstaller's applicable GPL terms.

## No endorsement

The upstream authors and organizations listed here do not endorse Rastrio.
Rastrio is not affiliated with Microsoft, Apple, The Qt Company, Artifex, the
Python Software Foundation, or the other upstream projects.
