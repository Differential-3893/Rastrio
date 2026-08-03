# Rastrio Privacy Notice

Effective date: 2026-07-26

Rastrio is a local desktop application for macOS and Windows. Version
0.4.0-beta.1 does not collect personal information, create user accounts, send
analytics or telemetry, upload documents, report crashes to a remote service,
check for updates, or make intentional network requests.

## Files Rastrio accesses

Rastrio accesses only files and locations that the user selects or provides to
the application:

- the selected PDF presentation;
- the selected destination path for the generated PowerPoint file; and
- local operating-system temporary and application resources needed to perform the
  conversion and display the interface.

The PDF is opened locally. Each page is rendered to an encoded image in memory
and inserted into the PowerPoint presentation. Rastrio does not write rendered
page images to separate temporary PNG files.

When saving, Rastrio creates a dot-prefixed temporary `.pptx` file in the
chosen output directory. On success, that file is promoted or copied to the
chosen final filename and the temporary file is removed. Rastrio also attempts
to remove the temporary file after cancellation or failure. A system or
storage failure may prevent cleanup; in that case, the temporary `.pptx` can
remain in the selected output directory. A leading dot is normally hidden by
Finder on macOS but is not a Windows hidden-file attribute, so the temporary
file may be visible briefly in Windows Explorer.

## Data collection and retention

Rastrio does not maintain a user database, retain document contents, or store a
history of selected file paths. It does not write application analytics or
conversion logs. The generated `.pptx` and any source PDF remain under the
user's control in the local filesystem or in any user-selected local,
cloud-synchronized, removable, or network-backed folder.

macOS or Windows, Gatekeeper or Microsoft Defender, a FileProvider or OneDrive
service, cloud-synced folders, backup software, or a network filesystem
selected by the user may independently scan, copy, synchronize, index, or
retain files. Those services are outside Rastrio and are governed by their own
security or privacy terms.

## Third-party software

Rastrio includes third-party libraries that perform PDF rendering, image
encoding, user-interface display, and PowerPoint file creation. Rastrio does
not configure those libraries to transmit documents or telemetry. Their names
and licenses are listed in `THIRD_PARTY_NOTICES.md`.

## Changes to this notice

If a future Rastrio release adds networking, updates, telemetry, accounts,
cloud processing, or other data collection, its privacy notice must be updated
before that release is distributed. The privacy notice shipped with a release
governs that release.
