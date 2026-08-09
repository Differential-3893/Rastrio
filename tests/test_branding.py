from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
import plistlib
import stat
import subprocess
import sys
import tomllib
import zipfile

from PIL import Image
import pymupdf
import pytest

from rastrio_app import __version__
from rastrio_app.gui import APP_ICON_NAME, BRAND_ARTWORK_NAME, resource_path
from scripts import check_macos_compat
from scripts import publish_release
from scripts import verify_release as release_verifier
from scripts.make_app_icon import (
    EXPECTED_SHAPE_BBOX,
    load_artwork,
    make_icon_master,
    png_bytes,
    shape_bbox,
    validate_icon_master,
)
from scripts.make_icns import icon_images, make_icns, validate_icns
from scripts.versioning import mac_bundle_versions


ROOT = Path(__file__).resolve().parent.parent
TEST_VERSION = __version__
BINARY_ARCHIVE_NAME = publish_release.binary_archive_name(TEST_VERSION)
SOURCE_ARCHIVE_NAME = publish_release.source_archive_name(TEST_VERSION)
MACOS_ATOMIC_PUBLICATION_ONLY = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="renameatx_np atomic directory swaps are macOS-only",
)
MACOS_GENERATED_ICON_ONLY = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="generated Dock PNG and ICNS artifacts are macOS build inputs",
)
MACOS_FILE_METADATA_ONLY = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="Finder flags and Apple extended attributes are macOS-only",
)


def make_release_set(
    directory: Path,
    payload: bytes,
    source_payload: bytes = b"source archive",
) -> None:
    directory.mkdir()
    (directory / BINARY_ARCHIVE_NAME).write_bytes(payload)
    (directory / SOURCE_ARCHIVE_NAME).write_bytes(source_payload)
    binary_digest = hashlib.sha256(payload).hexdigest()
    source_digest = hashlib.sha256(source_payload).hexdigest()
    (directory / publish_release.CHECKSUM_NAME).write_text(
        f"{binary_digest}  {BINARY_ARCHIVE_NAME}\n"
        f"{source_digest}  {SOURCE_ARCHIVE_NAME}\n",
        encoding="utf-8",
    )


def make_minimal_source_tree(root: Path) -> None:
    root.mkdir()
    for relative_text in publish_release.SOURCE_REQUIRED_FILES:
        path = root / relative_text
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"fixture:{relative_text}\n".encode())


def test_release_version_is_consistent() -> None:
    project = tomllib.loads(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert project["project"]["name"] == "rastrio-desktop"
    assert project["project"]["version"] == "0.4.0-beta.1"
    assert __version__ == project["project"]["version"]
    assert "Operating System :: Microsoft :: Windows" in project["project"]["classifiers"]
    assert "Operating System :: MacOS :: MacOS X" in project["project"]["classifiers"]

    check_source = (ROOT / "check_env.sh").read_text(encoding="utf-8")
    verify_source = (ROOT / "scripts" / "verify_release.py").read_text(
        encoding="utf-8"
    )
    for source in (check_source, verify_source):
        assert 'version("rastrio-desktop")' in source
        assert 'version("rastrio-macos")' not in source

    spec_source = (ROOT / "Rastrio.spec").read_text(encoding="utf-8")
    assert "version=mac_short_version" in spec_source
    assert '"CFBundleShortVersionString": mac_short_version' in spec_source
    assert '"CFBundleVersion": mac_build_version' in spec_source
    assert '"CFBundleName": "Rastrio"' in spec_source
    assert '"CFBundleDisplayName": "Rastrio"' in spec_source
    assert 'bundle_identifier="com.sangwonlee.rastrio"' in spec_source
    for document in publish_release.LEGAL_DOCUMENTS:
        assert f'"{document}"' in spec_source
    assert "legal_root.rglob" in spec_source


def test_corresponding_source_versions_match_the_packaged_pdf_engine() -> None:
    assert pymupdf.version[:2] == ("1.28.0", "1.28.0")
    assert pymupdf.mupdf_location == "../../mupdf/mupdf-1.28.0-source"
    assert "Rastrio-PyMuPDF-build-" not in pymupdf.mupdf_location
    assert "/var/folders/" not in pymupdf.mupdf_location

    source_offer = (ROOT / "SOURCE_OFFER.md").read_text(encoding="utf-8")
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    releasing = (ROOT / "docs" / "RELEASING.md").read_text(encoding="utf-8")
    source_manifest = (ROOT / "legal" / "THIRD_PARTY_SOURCE.md").read_text(
        encoding="utf-8"
    )
    combined = "\n".join((source_offer, notices, releasing, source_manifest))

    assert "PyMuPDF 1.28.0" in combined
    assert "MuPDF 1.28.0" in combined
    assert "PyMuPDF/MuPDF 1.28.0" not in combined
    assert "mupdf-1.28.0-source.tar.gz" in source_manifest
    assert "qttranslations-everywhere-src-6.11.1.tar.xz" in source_manifest


def test_canonical_checks_cover_runtime_architecture_and_packaged_gui() -> None:
    run_source = (ROOT / "run_app.sh").read_text(encoding="utf-8")
    check_source = (ROOT / "check_env.sh").read_text(encoding="utf-8")
    setup_source = (ROOT / "setup_env.sh").read_text(encoding="utf-8")
    build_source = (ROOT / "build_app.sh").read_text(encoding="utf-8")
    verify_source = (ROOT / "scripts" / "verify_release.py").read_text(
        encoding="utf-8"
    )
    publish_source = (ROOT / "scripts" / "publish_release.py").read_text(
        encoding="utf-8"
    )
    ignore_source = (ROOT / ".gitignore").read_text(encoding="utf-8")
    app_source = (ROOT / "app.py").read_text(encoding="utf-8")

    assert "platform.machine()" in run_source
    assert '!= "arm64"' in run_source
    assert "QT_QPA_PLATFORM=offscreen" in check_source
    assert 'expected_pdf_engine = ("1.28.0", "1.28.0")' in check_source
    assert (
        'expected_mupdf_location = "../../mupdf/mupdf-1.28.0-source"'
        in check_source
    )
    assert "scripts/make_app_icon.py" in setup_source
    assert "scripts/make_icns.py" in setup_source
    assert "assets/Rastrio-1024.png" in ignore_source
    assert "assets/Rastrio.icns" in ignore_source
    for script_source in (run_source, check_source, setup_source, build_source):
        assert "/usr/bin/chflags -R nohidden" in script_source
    assert 'os.environ["QT_QPA_PLATFORM"] = "offscreen"' in app_source
    assert 'expected_pdf_engine = ("1.28.0", "1.28.0")' in app_source
    assert (
        'expected_mupdf_location = "../../mupdf/mupdf-1.28.0-source"'
        in app_source
    )
    assert "pymupdf.version[:2] != expected_pdf_engine" in app_source
    assert "MainWindow" in app_source
    assert "window.grab().isNull()" in app_source
    assert 'scripts/publish_release.py" --verify-root "$ROOT"' in build_source
    assert 'scripts/publish_release.py" --create-source' in build_source
    assert 'BINARY_ARCHIVE_NAME="Rastrio-${EXPECTED_VERSION}-macOS-arm64.zip"' in build_source
    assert 'SOURCE_ARCHIVE_NAME="Rastrio-${EXPECTED_VERSION}-source.zip"' in build_source
    assert "validate_legal_resources" in build_source
    assert '"$RELEASE_ROOT" "$ROOT/dist"' in build_source
    assert '\n"$PYTHON" "$ROOT/scripts/verify_release.py"' not in build_source
    assert build_source.count(
        'run_with_timeout 120 "$APP/Contents/MacOS/Rastrio" --self-test'
    ) == 1
    assert build_source.count(
        'run_with_timeout 120 "$EXTRACTED_APP/Contents/MacOS/Rastrio" --self-test'
    ) == 1
    assert "verify_unchanged_release(dist, tested_archive_sha256, expected_version)" in verify_source
    assert "verify_source_archive" in verify_source
    assert "verify_legal_resources" in verify_source
    assert "local ad-hoc (not notarized for external distribution)" in build_source
    assert "timeout=120" in verify_source
    assert "timeout=600" in publish_source
    assert 'scripts/versioning.py" "$EXPECTED_VERSION"' in build_source
    assert '"$version" != "$EXPECTED_MAC_SHORT_VERSION"' in build_source
    assert '"$build_version" != "$EXPECTED_MAC_BUILD_VERSION"' in build_source


@pytest.mark.parametrize(
    ("raw_version", "short_version", "build_version"),
    (
        ("0.4.0-beta.1", "0.4.0", "0.4.201"),
        ("2.5.7-alpha.3", "2.5.7", "2.5.7103"),
        ("2.5.7-beta.9", "2.5.7", "2.5.7209"),
        ("2.5.7-rc.4", "2.5.7", "2.5.7304"),
        ("2.5.7", "2.5.7", "2.5.7900"),
    ),
)
def test_macos_bundle_version_mapping(
    raw_version: str,
    short_version: str,
    build_version: str,
) -> None:
    assert mac_bundle_versions(raw_version) == (short_version, build_version)


@pytest.mark.parametrize(
    "raw_version",
    (
        "0.4",
        "0.4.0b1",
        "0.4.0-preview.1",
        "0.4.0-beta.0",
        "0.4.0-beta.100",
        "00.4.0",
    ),
)
def test_macos_bundle_version_mapping_rejects_unsupported_versions(
    raw_version: str,
) -> None:
    with pytest.raises(ValueError):
        mac_bundle_versions(raw_version)


def test_macos_plist_uses_apple_numeric_versions(tmp_path: Path) -> None:
    app = tmp_path / "Rastrio.app"
    info_plist = app / "Contents" / "Info.plist"
    info_plist.parent.mkdir(parents=True)
    values = {
        "CFBundleIdentifier": "com.sangwonlee.rastrio",
        "CFBundleName": "Rastrio",
        "CFBundleDisplayName": "Rastrio",
        "CFBundleShortVersionString": "0.4.0",
        "CFBundleVersion": "0.4.201",
        "LSMinimumSystemVersion": "26.0",
        "CFBundleIconFile": "Rastrio.icns",
        "CFBundleExecutable": "Rastrio",
    }
    with info_plist.open("wb") as stream:
        plistlib.dump(values, stream)

    release_verifier.verify_plist(app, "0.4.0-beta.1")
    values["CFBundleVersion"] = "0.4.0-beta.1"
    with info_plist.open("wb") as stream:
        plistlib.dump(values, stream)
    with pytest.raises(ValueError, match="CFBundleVersion"):
        release_verifier.verify_plist(app, "0.4.0-beta.1")


def test_dependency_lock_covers_all_declared_build_and_project_requirements() -> None:
    project_document = tomllib.loads(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    declared = set(project_document["build-system"]["requires"])
    declared.update(project_document["project"]["dependencies"])
    for requirements in project_document["project"]["optional-dependencies"].values():
        declared.update(requirements)

    locked = {
        line.strip()
        for line in (ROOT / "requirements-lock.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert all(requirement.count("==") == 1 for requirement in locked)
    assert declared <= locked


def test_release_pair_policy_rejects_ds_store_and_other_extras(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    make_release_set(release, b"archive")
    (release / ".DS_Store").write_bytes(b"metadata")

    with pytest.raises(ValueError, match=r"extras=\['\.DS_Store'\]"):
        publish_release.verify_release_set(release, TEST_VERSION)


def test_release_set_requires_both_versioned_archives_and_checksums(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    make_release_set(release, b"binary", b"source")

    assert set(path.name for path in release.iterdir()) == {
        BINARY_ARCHIVE_NAME,
        SOURCE_ARCHIVE_NAME,
        publish_release.CHECKSUM_NAME,
    }
    publish_release.verify_release_set(release, TEST_VERSION)

    (release / SOURCE_ARCHIVE_NAME).unlink()
    with pytest.raises(ValueError, match="missing"):
        publish_release.verify_release_set(release, TEST_VERSION)


def test_release_metadata_checks_are_safe_noops_outside_macos(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    release = tmp_path / "release"
    make_release_set(release, b"binary", b"source")

    def reject_libc_access(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("non-macOS metadata checks must not load macOS libc")

    def reject_tree_traversal(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("non-macOS metadata checks must not walk the tree")

    def reject_stat_access(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("non-macOS metadata checks must not stat paths")

    monkeypatch.setattr(publish_release.sys, "platform", "win32")
    monkeypatch.setattr(publish_release.ctypes, "CDLL", reject_libc_access)
    monkeypatch.setattr(
        publish_release,
        "tree_paths",
        reject_tree_traversal,
    )

    with monkeypatch.context() as access_guard:
        access_guard.setattr(Path, "stat", reject_stat_access)
        assert publish_release.path_xattrs(release) == set()
        publish_release.remove_xattr(release, "com.apple.quarantine")
        publish_release.clear_release_metadata(release)
        assert publish_release.metadata_problems(release) == []
    publish_release.verify_release_set(release, TEST_VERSION)


def test_sync_file_uses_a_writable_descriptor_for_portable_fsync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "release.zip"
    target.write_bytes(b"release")
    original_open = publish_release.os.open
    observed_flags: list[int] = []

    def tracked_open(path, flags, *args):  # type: ignore[no-untyped-def]
        observed_flags.append(flags)
        return original_open(path, flags, *args)

    monkeypatch.setattr(publish_release.os, "open", tracked_open)
    publish_release.sync_file(target)

    assert len(observed_flags) == 1
    assert observed_flags[0] & os.O_RDWR == os.O_RDWR


def test_source_archive_is_deterministic_complete_and_excludes_build_outputs(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    make_minimal_source_tree(source)
    excluded = (
        source / ".venv" / "secret",
        source / "dist" / "old.zip",
        source / "qa" / "screenshot.png",
        source / ".dist-publish-test" / "SHA256SUMS.txt",
        source / "rastrio_app" / "__pycache__" / "module.pyc",
        source / "rastrio_app" / ".DS_Store",
        source / "assets" / "Rastrio-1024.png",
        source / "assets" / "Rastrio.icns",
        source / "assets" / "Rastrio.ico",
        source / "scratch" / "old.exe",
        source / "scratch" / "old.dll",
        source / "scratch" / "old.pyd",
    )
    for path in excluded:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"excluded")

    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    publish_release.create_source_archive(source, first, TEST_VERSION)
    publish_release.create_source_archive(source, second, TEST_VERSION)
    assert first.read_bytes() == second.read_bytes()

    archive_root = publish_release.source_root_name(TEST_VERSION)
    with zipfile.ZipFile(first) as archive:
        names = set(archive.namelist())
        for relative_text in publish_release.SOURCE_REQUIRED_FILES:
            assert f"{archive_root}/{relative_text}" in names
        for path in excluded:
            relative_text = path.relative_to(source).as_posix()
            assert f"{archive_root}/{relative_text}" not in names

    release_verifier.verify_source_archive(
        source,
        first,
        TEST_VERSION,
        tmp_path / "source-verify",
    )


def test_combined_beta_distribution_contract_is_in_source_and_documented() -> None:
    windows_required = {
        ".github/workflows/windows-ci.yml",
        "Rastrio-Windows.spec",
        "assets/Rastrio.exe.manifest",
        "build_windows.ps1",
        "docs/WINDOWS_BETA_TESTING.md",
        "requirements-lock-windows-x64.txt",
        "scripts/make_ico.py",
        "scripts/run_with_timeout.py",
        "scripts/verify_windows_release.py",
        "tests/test_run_with_timeout.py",
        "tests/test_windows_packaging.py",
    }
    assert windows_required <= publish_release.SOURCE_REQUIRED_FILES

    documents = {
        path: (ROOT / path).read_text(encoding="utf-8")
        for path in (
            "README.md",
            "SOURCE_OFFER.md",
            "THIRD_PARTY_NOTICES.md",
            "docs/BUILD.md",
            "docs/INSTALL.md",
            "docs/RELEASE_NOTES_0.4.0-beta.1.md",
            "docs/RELEASING.md",
            "docs/WINDOWS_BETA_TESTING.md",
            "legal/LGPL_RELINKING.md",
        )
    }
    combined = "\n".join(documents.values())
    assert "Rastrio-VERSION-Windows-x64.zip" in combined
    assert "Get-FileHash" in combined
    assert "Windows protected your PC" in combined
    assert "qwindows.dll" in combined
    assert "portable" in combined.lower()
    assert "Windows ARM64 is not" in combined
    assert "Do not disable" in combined
    assert "Defender" in documents["docs/WINDOWS_BETA_TESTING.md"]
    assert "OneDrive" in documents["docs/WINDOWS_BETA_TESTING.md"]
    assert "v0.4.0-beta.1" in documents["docs/RELEASING.md"]
    assert "Rastrio-0.4.0-beta.1-macOS-arm64.zip" in combined
    assert "Rastrio-0.4.0-beta.1-Windows-x64.zip" in combined
    assert "Rastrio-0.4.0-beta.1-source.zip" in combined
    assert "Rastrio-0.4.0-beta.1-third-party-source.zip" in combined
    release_notes = documents["docs/RELEASE_NOTES_0.4.0-beta.1.md"]
    assert "Rastrio-0.4.0-beta.1-macOS-arm64.zip" in release_notes
    assert "Rastrio-0.4.0-beta.1-Windows-x64.zip" in release_notes
    assert "0.3.1" not in release_notes

    exact_release_url = (
        "https://github.com/Differential-3893/Rastrio/releases/tag/"
        "v0.4.0-beta.1"
    )
    for path in ("README.md", "docs/INSTALL.md"):
        document = documents[path]
        assert exact_release_url in document
        assert "Rastrio-0.4.0-beta.1-macOS-arm64.zip" in document
        assert "Rastrio-0.4.0-beta.1-Windows-x64.zip" in document

    releasing = documents["docs/RELEASING.md"]
    assert "six release assets" in releasing
    assert "four checksum results" in releasing
    assert "--prerelease" in releasing
    assert "--latest=false" in releasing
    for asset_name in (
        "Rastrio-VERSION-macOS-arm64.zip",
        "Rastrio-VERSION-Windows-x64.zip",
        "Rastrio-VERSION-source.zip",
        "SHA256SUMS.txt",
        "Rastrio-VERSION-third-party-source.zip",
        "THIRD_PARTY_SOURCE_SHA256SUMS.txt",
    ):
        assert asset_name in releasing
    for stale_phrase in (
        "five release assets",
        "all three checksum results",
        "Windows-only prerelease",
        "later combined stable release",
        "established macOS-only release",
    ):
        assert stale_phrase not in combined
    assert documents["docs/RELEASING.md"].count("0.4.0b1") == 1
    for path, document in documents.items():
        if path != "docs/RELEASING.md":
            assert "0.4.0b1" not in document


def test_legal_resources_must_match_the_release_sources(tmp_path: Path) -> None:
    root = tmp_path / "source"
    app = tmp_path / "Rastrio.app"
    legal = app / "Contents" / "Resources" / "legal"
    legal.mkdir(parents=True)
    root.mkdir()
    for document in publish_release.LEGAL_DOCUMENTS:
        payload = f"legal:{document}\n".encode()
        (root / document).write_bytes(payload)
        (legal / document).write_bytes(payload)
    for relative_text in publish_release.LEGAL_SUPPORT_FILES:
        source = root / relative_text
        bundled = legal / Path(relative_text).relative_to("legal")
        source.parent.mkdir(parents=True, exist_ok=True)
        bundled.parent.mkdir(parents=True, exist_ok=True)
        payload = f"legal:{relative_text}\n".encode()
        source.write_bytes(payload)
        bundled.write_bytes(payload)

    release_verifier.verify_legal_resources(root, app)
    (legal / publish_release.LEGAL_DOCUMENTS[0]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="missing or differs"):
        release_verifier.verify_legal_resources(root, app)


def test_final_verifier_rejects_a_coherently_replaced_release_pair(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    make_release_set(release, b"archive tested at start")
    tested_sha256 = {
        BINARY_ARCHIVE_NAME: publish_release.sha256_file(
            release / BINARY_ARCHIVE_NAME
        ),
        SOURCE_ARCHIVE_NAME: publish_release.sha256_file(
            release / SOURCE_ARCHIVE_NAME
        ),
    }

    replacement = b"different archive and matching replacement checksum"
    (release / BINARY_ARCHIVE_NAME).write_bytes(replacement)
    replacement_sha256 = hashlib.sha256(replacement).hexdigest()
    source_sha256 = publish_release.sha256_file(release / SOURCE_ARCHIVE_NAME)
    (release / publish_release.CHECKSUM_NAME).write_text(
        f"{replacement_sha256}  {BINARY_ARCHIVE_NAME}\n"
        f"{source_sha256}  {SOURCE_ARCHIVE_NAME}\n",
        encoding="utf-8",
    )

    publish_release.verify_release_set(release, TEST_VERSION)
    with pytest.raises(ValueError, match="changed during pre-handoff verification"):
        release_verifier.verify_unchanged_release(
            release, tested_sha256, TEST_VERSION
        )


@MACOS_ATOMIC_PUBLICATION_ONLY
def test_atomic_publication_replaces_the_whole_dist_directory(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "dist"
    make_release_set(source, b"new archive")
    make_release_set(destination, b"old archive")
    (destination / ".DS_Store").write_bytes(b"old Finder metadata")

    publish_release.publish_release(source, destination, version=TEST_VERSION)

    publish_release.verify_release_set(destination, TEST_VERSION)
    assert (destination / BINARY_ARCHIVE_NAME).read_bytes() == b"new archive"
    assert not list(tmp_path.glob(".dist-publish-*"))


@MACOS_ATOMIC_PUBLICATION_ONLY
def test_atomic_publication_syncs_files_and_directory_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "dist"
    make_release_set(source, b"new archive")
    make_release_set(destination, b"old archive")
    original_fsync = publish_release.os.fsync
    synced_kinds: list[str] = []

    def tracked_fsync(file_descriptor: int) -> None:
        mode = os.fstat(file_descriptor).st_mode
        synced_kinds.append("directory" if stat.S_ISDIR(mode) else "file")
        original_fsync(file_descriptor)

    monkeypatch.setattr(publish_release.os, "fsync", tracked_fsync)
    publish_release.publish_release(source, destination, version=TEST_VERSION)

    assert "file" in synced_kinds
    assert "directory" in synced_kinds
    publish_release.verify_release_set(destination, TEST_VERSION)


def test_atomic_publication_failure_before_swap_preserves_previous_dist(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "dist"
    make_release_set(source, b"new archive")
    make_release_set(destination, b"old archive")

    def fail_swap(first: Path, second: Path) -> None:
        raise OSError("injected pre-swap failure")

    monkeypatch.setattr(publish_release, "atomic_swap_directories", fail_swap)
    with pytest.raises(OSError, match="injected pre-swap failure"):
        publish_release.publish_release(source, destination, version=TEST_VERSION)

    publish_release.verify_release_set(destination, TEST_VERSION)
    assert (destination / BINARY_ARCHIVE_NAME).read_bytes() == b"old archive"
    assert not list(tmp_path.glob(".dist-publish-*"))


@MACOS_ATOMIC_PUBLICATION_ONLY
def test_atomic_publication_rolls_back_a_post_swap_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "dist"
    make_release_set(source, b"new archive")
    make_release_set(destination, b"old archive")
    original_clear = publish_release.clear_release_metadata
    calls = 0

    def fail_final_clean(root: Path) -> None:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("injected post-swap failure")
        original_clear(root)

    monkeypatch.setattr(publish_release, "clear_release_metadata", fail_final_clean)
    with pytest.raises(OSError, match="injected post-swap failure"):
        publish_release.publish_release(source, destination, version=TEST_VERSION)

    publish_release.verify_release_set(destination, TEST_VERSION)
    assert (destination / BINARY_ARCHIVE_NAME).read_bytes() == b"old archive"
    assert not list(tmp_path.glob(".dist-publish-*"))


@MACOS_ATOMIC_PUBLICATION_ONLY
def test_atomic_publication_rolls_back_a_failed_post_publish_verifier(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "dist"
    make_release_set(source, b"new archive")
    make_release_set(destination, b"old archive")

    def reject_new_release(published: Path) -> None:
        assert (published / BINARY_ARCHIVE_NAME).read_bytes() == b"new archive"
        raise RuntimeError("injected verifier failure")

    with pytest.raises(RuntimeError, match="injected verifier failure"):
        publish_release.publish_release(
            source,
            destination,
            version=TEST_VERSION,
            post_publish=reject_new_release,
        )

    publish_release.verify_release_set(destination, TEST_VERSION)
    assert (destination / BINARY_ARCHIVE_NAME).read_bytes() == b"old archive"
    assert not list(tmp_path.glob(".dist-publish-*"))


@MACOS_ATOMIC_PUBLICATION_ONLY
def test_atomic_publication_preserves_previous_dist_if_rollback_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "dist"
    make_release_set(source, b"new archive")
    make_release_set(destination, b"old archive")
    original_clear = publish_release.clear_release_metadata
    original_swap = publish_release.atomic_swap_directories
    clear_calls = 0
    swap_calls = 0

    def fail_final_clean(root: Path) -> None:
        nonlocal clear_calls
        clear_calls += 1
        if clear_calls == 2:
            raise OSError("injected post-swap failure")
        original_clear(root)

    def fail_rollback(first: Path, second: Path) -> None:
        nonlocal swap_calls
        swap_calls += 1
        if swap_calls == 2:
            raise OSError("injected rollback failure")
        original_swap(first, second)

    monkeypatch.setattr(publish_release, "clear_release_metadata", fail_final_clean)
    monkeypatch.setattr(publish_release, "atomic_swap_directories", fail_rollback)
    with pytest.raises(RuntimeError, match="atomic rollback also failed"):
        publish_release.publish_release(source, destination, version=TEST_VERSION)

    preserved = list(tmp_path.glob(".dist-publish-*"))
    assert len(preserved) == 1
    publish_release.verify_release_set(preserved[0], TEST_VERSION)
    assert (preserved[0] / BINARY_ARCHIVE_NAME).read_bytes() == b"old archive"
    assert (destination / BINARY_ARCHIVE_NAME).read_bytes() == b"new archive"


@MACOS_FILE_METADATA_ONLY
def test_release_metadata_cleanup_removes_quarantine_and_hidden_flag(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    make_release_set(release, b"archive")
    archive = release / BINARY_ARCHIVE_NAME
    subprocess.run(
        [
            "/usr/bin/xattr",
            "-w",
            "com.apple.quarantine",
            "0082;test;pytest;",
            str(archive),
        ],
        check=True,
    )
    os.chflags(archive, archive.stat().st_flags | stat.UF_HIDDEN)

    assert publish_release.metadata_problems(release)
    publish_release.clear_release_metadata(release)

    assert publish_release.metadata_problems(release) == []
    publish_release.verify_release_set(release, TEST_VERSION)


def test_app_facing_python_is_english() -> None:
    hangul = re.compile(r"[\uac00-\ud7a3]")
    for relative_path in (
        Path("rastrio_app/gui.py"),
        Path("rastrio_app/converter.py"),
        Path("app.py"),
    ):
        source = (ROOT / relative_path).read_text(encoding="utf-8")
        assert hangul.search(source) is None, relative_path


def test_brand_artwork_is_opaque_full_bleed_1024_png() -> None:
    artwork_path = resource_path(BRAND_ARTWORK_NAME)
    assert artwork_path == ROOT / "assets" / BRAND_ARTWORK_NAME
    with Image.open(artwork_path) as image:
        assert image.format == "PNG"
        assert image.size == (1024, 1024)
        rgba = image.convert("RGBA")
        assert rgba.getchannel("A").getextrema() == (255, 255)


@MACOS_GENERATED_ICON_ONLY
def test_dock_icon_master_uses_the_calibrated_macos_squircle() -> None:
    master_path = resource_path(APP_ICON_NAME)
    assert master_path == ROOT / "assets" / APP_ICON_NAME
    with Image.open(master_path) as image:
        image.load()
        validate_icon_master(image)
        assert shape_bbox(image) == EXPECTED_SHAPE_BBOX


@MACOS_GENERATED_ICON_ONLY
def test_dock_icon_master_is_generated_deterministically() -> None:
    artwork = load_artwork(ROOT / "assets" / BRAND_ARTWORK_NAME)
    first = png_bytes(make_icon_master(artwork))
    second = png_bytes(make_icon_master(artwork))
    assert first == second
    assert first == (ROOT / "assets" / APP_ICON_NAME).read_bytes()


@MACOS_GENERATED_ICON_ONLY
def test_icns_generation_is_deterministic() -> None:
    master = ROOT / "assets" / APP_ICON_NAME
    images = icon_images(master)
    first = make_icns(images)
    second = make_icns(images)
    assert first == second
    validate_icns(first, images)
    assert first == (ROOT / "assets" / "Rastrio.icns").read_bytes()


def test_icns_generation_rejects_an_unmasked_opaque_master(
    tmp_path: Path,
) -> None:
    opaque_master = tmp_path / "square-icon.png"
    Image.new("RGBA", (1024, 1024), (12, 28, 64, 255)).save(opaque_master)
    with pytest.raises(ValueError, match="transparent macOS Dock margins"):
        icon_images(opaque_master)


def test_macos_compat_output_parsers() -> None:
    load_commands = """
          cmd LC_BUILD_VERSION
      cmdsize 32
     platform 1
        minos 26.0
          sdk 26.1
          cmd LC_VERSION_MIN_MACOSX
      cmdsize 16
      version 25.4
          sdk 26.0
    """
    assert check_macos_compat.parse_minimum_versions(load_commands) == [
        "26.0",
        "25.4",
    ]
    assert check_macos_compat.parse_architectures("arm64\n") == ("arm64",)
    assert check_macos_compat.parse_architectures("x86_64 arm64\n") == (
        "x86_64",
        "arm64",
    )
    assert check_macos_compat.version_tuple("26") == (26, 0, 0)


def test_macos_compat_rejects_a_non_arm64_macho(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = tmp_path / "Test.app"
    executable = app / "Contents" / "MacOS" / "Test"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"test")
    with (app / "Contents" / "Info.plist").open("wb") as stream:
        plistlib.dump({"LSMinimumSystemVersion": "26.0"}, stream)

    monkeypatch.setattr(check_macos_compat, "is_mach_o", lambda path: True)
    monkeypatch.setattr(
        check_macos_compat,
        "architectures",
        lambda path: ("x86_64",),
    )
    monkeypatch.setattr(
        check_macos_compat,
        "minimum_versions",
        lambda path: ["26.0"],
    )
    monkeypatch.setattr(sys, "argv", ["check_macos_compat.py", str(app)])

    assert check_macos_compat.main() == 1
