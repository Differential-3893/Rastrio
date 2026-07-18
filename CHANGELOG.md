# Changelog

This file records user-visible and distribution-relevant changes to Rastrio.

## Unreleased

No changes yet.

## 0.3.0 - 2026-07-18

### Added

- Added the GNU AGPL-3.0-or-later application license.
- Added third-party component notices and exact license texts for the packaged
  runtime.
- Added a privacy notice documenting local-only PDF processing and temporary
  output-file behavior.
- Added a source-availability statement describing the matching source archive,
  build inputs, and third-party source caveats.
- Added versioned binary and corresponding-source ZIPs covered by one checksum
  manifest.
- Added About, open-source notice, and privacy actions to the app menu.

### Changed

- Renamed the application from PDF2PPTX to Rastrio throughout the interface,
  Python package, bundle metadata, executable, icon resources, build scripts,
  tests, and release archive.
- Changed the bundle identifier to `com.sangwonlee.rastrio`.
- Changed the Python distribution and command names to `rastrio-macos` and
  `rastrio`.
- Updated the macOS application metadata to report Rastrio consistently as the
  bundle name and display name.
- Generalized the product copy to describe PDFs created by any application.

### Compatibility

- The packaged application targets Apple Silicon (`arm64`) and macOS 26.0 or
  later.
- The development and packaging workflow uses native Homebrew Python 3.14.
- PDF-to-image-based-PowerPoint behavior and the 150, 220, 300, and 450 DPI
  quality presets remain unchanged by the rename.

### Distribution

- The binary release is version 0.3.0 and contains `Rastrio.app`.
- Documented that an AGPL/LGPL public release must provide exact corresponding
  source and installation information where the applicable licenses require
  them. The legal documents alone do not complete that release obligation.
- Release verification checks the bundle identity, version, runtime resources,
  architecture, minimum macOS version, checksum, archive extraction, and
  packaged self-test.
