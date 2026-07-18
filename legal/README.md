# Bundled license texts

This directory contains license texts copied from the exact Rastrio 0.3.1 build
environment. They accompany the binary app in
`Rastrio.app/Contents/Resources/legal/licenses/` and are also included in the
matching source archive.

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
app against modified versions without a paid Apple signing identity.

When dependencies or the Homebrew Python runtime change, regenerate and review
this directory together with `THIRD_PARTY_NOTICES.md` before distributing a
new binary.
