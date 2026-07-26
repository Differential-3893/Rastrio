# Source Availability for Rastrio 0.4.0-beta.1

Rastrio is licensed under the GNU Affero General Public License, version 3 or
later. A matching source archive named `Rastrio-0.4.0-beta.1-source.zip` is
distributed alongside the Rastrio 0.4.0-beta.1 binary release, at no additional
charge. The checksum manifest distributed with the release should identify both
archives so recipients can verify that they belong to the same release.

The matching Rastrio source archive contains the preferred form for modifying
Rastrio, including:

- `app.py` and the `rastrio_app/` Python package;
- `pyproject.toml`, `requirements.txt`, the macOS exact-version
  `requirements-lock.txt`, and the Windows x64 exact-version
  `requirements-lock-windows-x64.txt` used for the release;
- `setup_env.sh`, `run_app.sh`, `check_env.sh`, and `build_app.sh`;
- `build_windows.ps1`, `Rastrio.spec`, `Rastrio-Windows.spec`, and the release,
  platform-verification, and icon-generation scripts under `scripts/`;
- the Windows CI workflow used to create and test the unsigned portable build;
- the Rastrio application assets used by the build; and
- the automated tests under `tests/`.

The normal platform build entry points are:

```text
# macOS arm64
./setup_env.sh
./check_env.sh
./build_app.sh

# Windows x64 PowerShell
.\build_windows.ps1
```

The macOS build scripts require native arm64 Homebrew Python 3.14 and install
the versions recorded in `requirements-lock.txt`. The Windows build uses native
x64 Python 3.14 on Windows and
`requirements-lock-windows-x64.txt`. These files are exact-version constraint
sets, not complete wheel-hash locks.

Homebrew, python.org or GitHub runner images, the macOS and Windows SDKs,
downloaded Python wheels, ad-hoc or trusted signing material, and notarization
credentials are not part of the Rastrio source archive. The exact Windows
binary inventory and the hashes of release archives are release outputs, not
source inputs. These host inputs mean that rebuilding is auditable but is not
guaranteed to produce a byte-identical ZIP on a different machine.

## Third-party corresponding source

`Rastrio-0.4.0-beta.1-source.zip` contains Rastrio's own corresponding source
for the macOS arm64 and Windows x64 build variants made from the same tagged
tree. It does **not** claim to contain upstream source archives for CPython,
PyMuPDF/MuPDF, Qt, PySide6, Shiboken6, Pillow, python-pptx, lxml, XlsxWriter,
PyInstaller, or the native libraries included by their platform wheels and
Python runtimes.

The exact versions, upstream repositories, and applicable licenses are listed
in `THIRD_PARTY_NOTICES.md`. The exact AGPL- and LGPL-covered source archives
for this binary are identified in `legal/THIRD_PARTY_SOURCE.md` and distributed
in `Rastrio-0.4.0-beta.1-third-party-source.zip`. That bundle also contains the
two exact Windows compatibility patches applied to the verified PyMuPDF and
MuPDF temporary source trees; the project source ZIP contains the deterministic
patching implementation. The information required to replace or rebuild the
LGPL-covered components is in
`legal/LGPL_RELINKING.md`. An upstream hyperlink is useful provenance
information but is not represented here as a substitute for any
source-conveyance obligation.

In particular, a Rastrio 0.4.0-beta.1 binary may be published only after its
platform build has compiled and verified PyMuPDF 1.28.0 with the MuPDF 1.28.0
engine under the GNU AGPL 3.0 option, and Qt/PySide6/Shiboken6 6.11.1 under
LGPL-3.0-only. The official PyMuPDF and MuPDF source archives and applied
Windows patch files are conveyed with the release; the same release set also
supplies the information needed to exercise LGPL modification and relinking
rights on the applicable platform.

The final Windows portable directory must be inventoried after PyInstaller
packaging. Every bundled `.exe`, `.dll`, `.pyd`, Qt plug-in, Python runtime, and
native codec must be reconciled with `THIRD_PARTY_NOTICES.md` and the
corresponding-source set before that Windows binary is made public. A passing
application test without this inventory does not complete the source
availability gate.

The project distributes source beside the binary at no additional charge
rather than relying on a later request-only written offer. GitHub's
automatically generated “Source code” archives are not represented as a
substitute for the project-generated, checksum-covered corresponding source
archive.

## Recipient rights

Recipients may copy, study, modify, and redistribute Rastrio under the terms in
`LICENSE`. Nothing in this document limits rights granted by Rastrio's license
or by the licenses of its third-party components.
