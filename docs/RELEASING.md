# Release Rastrio

This checklist publishes the current ad-hoc signed, unnotarized macOS build.
It does not constitute an Apple Developer ID or notarization workflow.

## 1. Prepare the release commit

1. Update the version in `pyproject.toml` and `rastrio_app/__init__.py`.
2. Update any exact version assertions in tests.
3. Review `LICENSE`, `THIRD_PARTY_NOTICES.md`, `PRIVACY.md`, and
   `SOURCE_OFFER.md`.
4. Review user-facing changes and release notes.
5. Run the complete checks and commit the release preparation.

The package and application versions must agree. Read the version used by the
build with:

```bash
VERSION="$(./.venv/bin/python -c \
  'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
printf '%s\n' "$VERSION"
```

Before making final assets, make sure the intended release commit is checked
out and the working tree is clean:

```bash
git status --short
```

## 2. Build and verify final assets

From that clean commit:

```bash
./setup_env.sh
./check_env.sh
./build_app.sh
./.venv/bin/python scripts/verify_release.py .
(cd dist && shasum -a 256 -c SHA256SUMS.txt)
git status --short
```

The last command must still produce no tracked changes. If deterministic source
assets changed, review and commit them, then rebuild from the new clean commit.

`dist/` must contain exactly:

```text
Rastrio-VERSION-macOS-arm64.zip
Rastrio-VERSION-source.zip
SHA256SUMS.txt
```

For example, version `0.3.1` produces
`Rastrio-0.3.1-macOS-arm64.zip` and `Rastrio-0.3.1-source.zip`.
`SHA256SUMS.txt` must contain one hash for each ZIP and no other entries.

Inspect the binary ZIP and source ZIP before publishing. The binary must contain
one `Rastrio.app`. The source ZIP must open under `Rastrio-VERSION/` and contain
the license, notices, privacy statement, source offer, build scripts, source,
tests, and documentation.

### Third-party source gate for a public binary

The three project-generated files above cover Rastrio's own source and notices,
but they do not by themselves supply every upstream corresponding-source item
described in `SOURCE_OFFER.md`. Before making the binary release public:

- preserve and make available the exact PyMuPDF 1.28.0 and MuPDF 1.28.0
  corresponding source used under AGPLv3;
- preserve and make available the exact Qt/PySide6/Shiboken6 6.11.1 source used
  under LGPLv3, together with the installation/relinking information recipients
  need to exercise their LGPL rights; and
- record durable download locations for those materials in the draft release
  description and recheck them before publication.

Prepare the exact source set in a staging directory outside the strict `dist/`
directory. The script downloads seven official archives, checks their pinned
byte sizes, SHA-256 hashes, archive roots, and required members, then creates a
deterministic outer ZIP and its release-asset checksum:

```bash
SUPPORT_DIR="$(mktemp -d /private/tmp/Rastrio-third-party-source.XXXXXX)"
./.venv/bin/python scripts/prepare_third_party_sources.py "$SUPPORT_DIR"
(cd "$SUPPORT_DIR" && \
  shasum -a 256 -c THIRD_PARTY_SOURCE_SHA256SUMS.txt)
```

The successful output is:

```text
Rastrio-VERSION-third-party-source.zip
THIRD_PARTY_SOURCE_SHA256SUMS.txt
```

The script also keeps the seven verified upstream downloads under
`$SUPPORT_DIR/downloads/` as a local cache. The cache is roughly the same size
as the outer ZIP and is not a release asset.

The ZIP retains the seven upstream archives unchanged and includes their
individual checksums, source provenance, and the LGPL replacement guide. Keep
the verified download cache until the uploaded asset has been rechecked.

Do not treat an upstream project homepage as a replacement for a required exact
source artifact. If these materials are not ready, keep the binary release as a
draft and publish only Rastrio's source until the source-conveyance arrangement
has been completed. This checklist is an engineering release gate, not legal
advice.

Do not modify or rename either ZIP after generating `SHA256SUMS.txt`. If
anything changes, rerun `build_app.sh` and all verification commands.

## 3. Tag the verified commit

Use a `v` prefix for the Git tag; release filenames intentionally use the plain
version number:

```bash
TAG="v${VERSION}"
git tag -a "$TAG" -m "Rastrio ${VERSION}"
git push origin HEAD
git push origin "$TAG"
```

Use the repository's normal reviewed branch and remote if they are named
differently. Never tag a commit that differs from the clean source tree used to
build the attached release set.

## 4. Create the GitHub release

Write and review a curated release description, then use an authenticated
GitHub CLI to create a draft and attach the complete five-file release set:

```bash
gh release create "$TAG" \
  "dist/Rastrio-${VERSION}-macOS-arm64.zip" \
  "dist/Rastrio-${VERSION}-source.zip" \
  "dist/SHA256SUMS.txt" \
  "$SUPPORT_DIR/Rastrio-${VERSION}-third-party-source.zip" \
  "$SUPPORT_DIR/THIRD_PARTY_SOURCE_SHA256SUMS.txt" \
  --title "Rastrio ${VERSION}" \
  --notes-file "/path/to/RELEASE_NOTES.md" \
  --verify-tag \
  --draft
```

This command uses the current repository configuration and does not require a
hard-coded repository URL. The same files can instead be attached through the
repository's Releases page.

GitHub also displays automatically generated “Source code” archives. Those are
not substitutes for `Rastrio-VERSION-source.zip`: the project-generated source
asset is the exact file named in `SHA256SUMS.txt` and checked by the release
pipeline.

The release description must clearly state:

- requires macOS 26+ and Apple Silicon (`arm64`);
- the binary is ad-hoc signed and **not notarized by Apple**;
- first launch may require Apple's
  [Open Anyway procedure](https://support.apple.com/102445);
- the license is `AGPL-3.0-or-later`;
- conversion is local and the app does not upload presentation data; and
- `SHA256SUMS.txt` covers the attached binary and Rastrio source ZIP;
- `THIRD_PARTY_SOURCE_SHA256SUMS.txt` covers the exact third-party source
  bundle; and
- the third-party source attachment contains the pinned PyMuPDF 1.28.0,
  MuPDF 1.28.0, and Qt/PySide6/Shiboken6 6.11.1 source set plus LGPL relinking
  instructions.

Review the draft, filenames, disclosure, and checksum instructions before
publishing it.

## 5. Verify the uploaded assets

While the release is still a draft, download the assets into a fresh directory
and verify the copies served by GitHub:

```bash
VERIFY_DIR="$(mktemp -d)"
gh release download "$TAG" --dir "$VERIFY_DIR"
(cd "$VERIFY_DIR" && shasum -a 256 -c SHA256SUMS.txt)
(cd "$VERIFY_DIR" && \
  shasum -a 256 -c THIRD_PARTY_SOURCE_SHA256SUMS.txt)
```

Confirm that the directory contains the expected five release assets and that
all three checksum results are `OK`. On a clean compatible Mac, also extract the
downloaded binary, follow the documented first-launch flow, convert a test PDF,
and open the result in PowerPoint or Keynote. Publish the draft only after this
downloaded-asset check and the third-party source gate both pass.

## Notarized distribution is a separate pipeline

A future externally trusted build requires an Apple Developer ID Application
certificate, hardened runtime, secure timestamps, notarization, ticket
stapling, and Gatekeeper testing of a quarantined download. None of those steps
is performed by `build_app.sh`; do not add a notarization claim to a release
until a credentialed pipeline performs and verifies all of them.
