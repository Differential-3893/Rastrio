# Source Availability for Rastrio 0.3.1

Rastrio is licensed under the GNU Affero General Public License, version 3 or
later. A matching source archive named `Rastrio-0.3.1-source.zip` is
distributed alongside the Rastrio 0.3.1 binary release, at no additional
charge. The checksum manifest distributed with the release should identify
both archives so recipients can verify that they belong to the same release.

The matching Rastrio source archive contains the preferred form for modifying
Rastrio, including:

- `app.py` and the `rastrio_app/` Python package;
- `pyproject.toml`, `requirements.txt`, and the exact-version
  `requirements-lock.txt` used for the release;
- `setup_env.sh`, `run_app.sh`, `check_env.sh`, and `build_app.sh`;
- `Rastrio.spec` and the release, compatibility, and icon-generation scripts
  under `scripts/`;
- the Rastrio application assets used by the build; and
- the automated tests under `tests/`.

The normal build entry points are:

```text
./setup_env.sh
./check_env.sh
./build_app.sh
```

The build scripts require native arm64 Homebrew Python 3.14 on macOS and install
the versions recorded in `requirements-lock.txt`. The lock is an exact-version
constraint set, not a wheel-hash lock. Homebrew, the macOS SDK, downloaded
Python wheels, ad-hoc or Developer ID signing material, and notarization
credentials are not part of the Rastrio source archive. As documented in the
project README, those host inputs mean that rebuilding from source is
auditable but is not guaranteed to produce a byte-identical ZIP on a different
machine.

## Third-party corresponding source

`Rastrio-0.3.1-source.zip` contains Rastrio's own corresponding source. It
does **not** claim to contain upstream source archives for CPython,
PyMuPDF/MuPDF, Qt, PySide6, Shiboken6, Pillow, python-pptx, lxml, XlsxWriter,
PyInstaller, or the native libraries included by their wheels and the Homebrew
Python runtime.

The exact versions, upstream repositories, and applicable licenses are listed
in `THIRD_PARTY_NOTICES.md`. The exact AGPL- and LGPL-covered source archives
for this binary are identified in `legal/THIRD_PARTY_SOURCE.md` and distributed
in `Rastrio-0.3.1-third-party-source.zip`. The information required to replace
or rebuild the LGPL-covered components is in `legal/LGPL_RELINKING.md`. An
upstream hyperlink is useful provenance information but is not represented
here as a substitute for any source-conveyance obligation.

In particular, Rastrio 0.3.1 embeds a locally source-built PyMuPDF 1.28.0 with
the MuPDF 1.28.0 engine under the GNU AGPL 3.0 option, and
Qt/PySide6/Shiboken6 6.11.1 under LGPL-3.0-only. The official PyMuPDF and MuPDF
source archives used for that build are conveyed with the release; the same
release set also supplies the information needed to exercise LGPL modification
and relinking rights.

## Recipient rights

Recipients may copy, study, modify, and redistribute Rastrio under the terms in
`LICENSE`. Nothing in this document limits rights granted by Rastrio's license
or by the licenses of its third-party components.
