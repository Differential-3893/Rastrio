# Changelog

This file records user-visible and distribution-relevant changes to Rastrio.

## 0.4.0-beta.1 - 2026-07-26

### Added

- Added the Windows x64 portable beta build, verification, CI, legal inventory,
  and manual acceptance workflow.

### Changed

- Generalized project metadata and documentation from macOS-only
  `rastrio-macos` packaging to the multi-platform `rastrio-desktop`
  distribution while preserving the existing macOS arm64 release path.

### Fixed

- Corrected MuPDF 1.28.0 and PyMuPDF 1.28.0 Windows Visual Studio upgraded-tree
  path mismatches with exact, hash-verified corresponding-source patches.
- Canonicalized PyMuPDF's Windows build root before pipcl creates wheel member
  paths, preventing 8.3 temporary-directory aliases from producing unsafe
  traversal-shaped archive names.
- Kept macOS release-metadata cleanup isolated from Windows filesystems, where
  Python exposes BSD flag constants without `st_flags` support.
- Reflowed result and conversion actions so the 500 x 400 interface remains
  accessible with larger Windows display fonts.

## 0.3.1 - 2026-07-18

### Added

- Added exact PyMuPDF, MuPDF, Qt, PySide6, and Shiboken6 corresponding-source
  metadata, deterministic source-bundle preparation, and LGPL library
  replacement and rebuild instructions.

### Fixed

- Updated the PDF engine to source-built PyMuPDF 1.28.0 with MuPDF 1.28.0,
  including the upstream security fixes shipped in that MuPDF release.
- Prevented release builds from using the official PyMuPDF 1.28.0 macOS arm64
  wheel whose embedded MuPDF source provenance does not match its source
  distribution; the release workflow now builds from the conveyed sources.
- Normalized generated PDF-engine build provenance so packaged apps do not
  retain random, deleted host temporary-directory paths.
- Ensured the tagged source, packaged app, Rastrio source ZIP, and third-party
  source workflow describe the same release contents.

### Distribution

- Added a verified third-party source bundle and separate checksum for the
  AGPL/LGPL-covered components conveyed with the binary.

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
