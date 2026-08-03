# Bundled license texts

This directory contains license texts collected for the exact pinned Rastrio
0.4.0-beta.1 build inputs. After the applicable bundle inventory confirms
them, they accompany the macOS binary in
`Rastrio.app/Contents/Resources/legal/licenses/`, accompany the Windows
portable directory under its bundled `legal/licenses/` resources, and are
also included in the matching source archive.

The files cover Rastrio's AGPL license and the principal runtimes, Python
packages, and native libraries identified in `THIRD_PARTY_NOTICES.md`. A
license text remains the property of its respective copyright holders and does
not change the license of any other component.

The Qt for Python wheels identify PySide6 Essentials and Shiboken6 as available
under LGPL-3.0-only, GPL-2.0-only, or GPL-3.0-only. Rastrio uses the
LGPL-3.0-only option, so both `LGPL-3.0.txt` and the incorporated
`GPL-3.0.txt` are included.

`THIRD_PARTY_SOURCE.md` identifies the exact corresponding-source archives for
the AGPL- and LGPL-covered runtime components. `LGPL_RELINKING.md` documents
how recipients can replace those dynamically linked components or rebuild the
app against modified versions on macOS or Windows without a paid signing
identity.

When dependencies, a platform Python runtime, or the final Windows DLL
inventory changes, regenerate and review this directory together with
`THIRD_PARTY_NOTICES.md` before distributing a new binary. A Windows self-test
does not replace the required final `.exe`/`.dll`/`.pyd` inventory review.
