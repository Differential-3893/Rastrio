#!/usr/bin/env python3
"""Verify the actual published Rastrio release from a fresh extraction."""

from __future__ import annotations

import argparse
import ast
from importlib.metadata import PackageNotFoundError, version
import os
from pathlib import Path
from pathlib import PurePosixPath
import plistlib
import stat
import subprocess
import sys
import tempfile
import tomllib
import zipfile

from PIL import Image

if __package__:
    from .make_icns import icon_images, validate_icns
    from .publish_release import (
        CHECKSUM_NAME,
        LEGAL_DOCUMENTS,
        LEGAL_SUPPORT_FILES,
        SOURCE_REQUIRED_FILES,
        binary_archive_name,
        create_source_archive,
        metadata_problems,
        sha256_file,
        source_archive_name,
        source_path_is_excluded,
        source_root_name,
        verify_release_set,
    )
    from .versioning import mac_bundle_versions
else:
    from make_icns import icon_images, validate_icns
    from publish_release import (
        CHECKSUM_NAME,
        LEGAL_DOCUMENTS,
        LEGAL_SUPPORT_FILES,
        SOURCE_REQUIRED_FILES,
        binary_archive_name,
        create_source_archive,
        metadata_problems,
        sha256_file,
        source_archive_name,
        source_path_is_excluded,
        source_root_name,
        verify_release_set,
    )
    from versioning import mac_bundle_versions


ICON_SLOTS = {
    "icon_16x16.png": (16, 16),
    "icon_16x16@2x.png": (32, 32),
    "icon_32x32.png": (32, 32),
    "icon_32x32@2x.png": (64, 64),
    "icon_128x128.png": (128, 128),
    "icon_128x128@2x.png": (256, 256),
    "icon_256x256.png": (256, 256),
    "icon_256x256@2x.png": (512, 512),
    "icon_512x512.png": (512, 512),
    "icon_512x512@2x.png": (1024, 1024),
}


def run_checked(
    arguments: list[str],
    *,
    environment=None,  # type: ignore[no-untyped-def]
    timeout: int = 300,
) -> str:
    try:
        result = subprocess.run(
            arguments,
            check=False,
            capture_output=True,
            text=True,
            env=environment,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"command timed out after {timeout} seconds: {' '.join(arguments)}"
        ) from exc
    if result.returncode != 0:
        details = "\n".join(part for part in (result.stdout, result.stderr) if part)
        raise RuntimeError(
            f"command failed ({result.returncode}): {' '.join(arguments)}\n{details}"
        )
    return result.stdout.strip()


def package_source_version(root: Path) -> str:
    tree = ast.parse(
        (root / "rastrio_app" / "__init__.py").read_text(encoding="utf-8")
    )
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        ):
            value = ast.literal_eval(node.value)
            if isinstance(value, str):
                return value
    raise ValueError("rastrio_app.__version__ was not found")


def verify_dependency_lock(root: Path) -> str:
    from packaging.version import Version

    run_checked([sys.executable, "-m", "pip", "check"])
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    project_version = str(project["project"]["version"])
    if package_source_version(root) != project_version:
        raise ValueError("package and pyproject versions do not match")
    if Version(version("rastrio-desktop")) != Version(project_version):
        raise ValueError("installed and source project versions do not match")

    locked: dict[str, str] = {}
    for raw_line in (root / "requirements-lock.txt").read_text(
        encoding="utf-8"
    ).splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.count("==") != 1:
            raise ValueError(f"lock entry is not an exact pin: {line}")
        name, pinned = line.split("==", 1)
        locked[name] = pinned

    declared = set(project["build-system"]["requires"])
    declared.update(project["project"]["dependencies"])
    for values in project["project"]["optional-dependencies"].values():
        declared.update(values)
    lock_entries = {f"{name}=={pinned}" for name, pinned in locked.items()}
    if not declared <= lock_entries:
        raise ValueError(f"dependency lock is missing: {sorted(declared - lock_entries)}")

    mismatches: list[str] = []
    for name, pinned in locked.items():
        try:
            installed = version(name)
        except PackageNotFoundError:
            mismatches.append(f"{name}: missing")
            continue
        if installed != pinned:
            mismatches.append(f"{name}: installed {installed}, expected {pinned}")
    if mismatches:
        raise ValueError("installed dependency mismatch:\n- " + "\n- ".join(mismatches))
    return project_version


def verify_plist(app: Path, expected_version: str) -> None:
    with (app / "Contents" / "Info.plist").open("rb") as stream:
        plist = plistlib.load(stream)
    short_version, build_version = mac_bundle_versions(expected_version)
    expected = {
        "CFBundleIdentifier": "com.sangwonlee.rastrio",
        "CFBundleName": "Rastrio",
        "CFBundleDisplayName": "Rastrio",
        "CFBundleShortVersionString": short_version,
        "CFBundleVersion": build_version,
        "LSMinimumSystemVersion": "26.0",
        "CFBundleIconFile": "Rastrio.icns",
        "CFBundleExecutable": "Rastrio",
    }
    for key, value in expected.items():
        if plist.get(key) != value:
            raise ValueError(f"unexpected Info.plist {key}: {plist.get(key)!r}")


def verify_icons(root: Path, app: Path, iconset: Path) -> None:
    resources = app / "Contents" / "Resources"
    comparisons = (
        (root / "assets" / "Rastrio.icns", resources / "Rastrio.icns"),
        (
            root / "assets" / "Rastrio-1024.png",
            resources / "assets" / "Rastrio-1024.png",
        ),
        (
            root / "assets" / "Rastrio-artwork-1024.png",
            resources / "assets" / "Rastrio-artwork-1024.png",
        ),
    )
    for source, bundled in comparisons:
        if source.read_bytes() != bundled.read_bytes():
            raise ValueError(f"bundled icon resource differs from source: {bundled}")

    master = root / "assets" / "Rastrio-1024.png"
    validate_icns((resources / "Rastrio.icns").read_bytes(), icon_images(master))
    run_checked(
        [
            "/usr/bin/iconutil",
            "-c",
            "iconset",
            str(resources / "Rastrio.icns"),
            "-o",
            str(iconset),
        ]
    )
    found = {path.name for path in iconset.glob("*.png")}
    if found != set(ICON_SLOTS):
        raise ValueError(f"unexpected ICNS slots: {sorted(found)}")
    for name, expected_size in ICON_SLOTS.items():
        with Image.open(iconset / name) as image:
            if image.size != expected_size:
                raise ValueError(f"unexpected ICNS slot size: {name} {image.size}")


def verify_legal_resources(root: Path, app: Path) -> None:
    legal_root = app / "Contents" / "Resources" / "legal"
    expected: dict[Path, Path] = {
        Path(document): root / document for document in LEGAL_DOCUMENTS
    }
    for relative_text in LEGAL_SUPPORT_FILES:
        source_relative = Path(relative_text)
        bundled_relative = source_relative.relative_to("legal")
        expected[bundled_relative] = root / source_relative

    for bundled_relative, source in expected.items():
        bundled = legal_root / bundled_relative
        if not source.is_file() or not source.read_bytes():
            raise ValueError(
                f"required legal document is missing or empty: {source.relative_to(root)}"
            )
        if not bundled.is_file() or bundled.read_bytes() != source.read_bytes():
            raise ValueError(
                f"bundled legal document is missing or differs: {bundled_relative}"
            )

    actual = {
        path.relative_to(legal_root)
        for path in legal_root.rglob("*")
        if path.is_file()
    }
    if actual != set(expected):
        missing = sorted(str(path) for path in set(expected) - actual)
        extras = sorted(str(path) for path in actual - set(expected))
        raise ValueError(
            f"bundled legal resources differ; missing={missing}, extras={extras}"
        )


def verify_source_archive(
    root: Path,
    archive_path: Path,
    expected_version: str,
    temporary: Path,
) -> None:
    archive_root = source_root_name(expected_version)
    try:
        archive = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError(f"source ZIP is invalid: {archive_path}") from exc
    with archive:
        try:
            corrupt_member = archive.testzip()
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise ValueError(
                f"source ZIP integrity check failed: {archive_path}"
            ) from exc
        if corrupt_member is not None:
            raise ValueError(
                f"source ZIP contains a corrupt member: {corrupt_member}"
            )
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("source ZIP contains duplicate entries")
        if f"{archive_root}/" not in names:
            raise ValueError("source ZIP is missing its versioned top-level directory")

        files: set[str] = set()
        for info in infos:
            if "\\" in info.filename:
                raise ValueError(f"source ZIP path uses a backslash: {info.filename}")
            archive_name = PurePosixPath(info.filename)
            if archive_name.is_absolute() or ".." in archive_name.parts:
                raise ValueError(f"unsafe source ZIP path: {info.filename}")
            if not archive_name.parts or archive_name.parts[0] != archive_root:
                raise ValueError(f"unexpected source ZIP top-level entry: {info.filename}")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f"source ZIP contains a symlink: {info.filename}")
            if info.is_dir():
                continue
            relative = PurePosixPath(*archive_name.parts[1:])
            relative_text = relative.as_posix()
            if not relative_text or source_path_is_excluded(Path(relative_text)):
                raise ValueError(f"source ZIP contains an excluded file: {info.filename}")
            files.add(relative_text)

    missing = sorted(SOURCE_REQUIRED_FILES - files)
    if missing:
        raise ValueError(f"source ZIP is missing required files: {missing}")

    reference = temporary / source_archive_name(expected_version)
    create_source_archive(root, reference, expected_version)
    if sha256_file(reference) != sha256_file(archive_path):
        raise ValueError("source ZIP does not exactly match the current source tree")


def verify_unchanged_release(
    dist: Path,
    expected_archive_sha256: dict[str, str],
    version: str,
) -> None:
    """Reject metadata drift or replacement of either published archive."""
    verify_release_set(dist, version)
    for name, expected_digest in expected_archive_sha256.items():
        if sha256_file(dist / name) != expected_digest:
            raise ValueError(
                f"published archive changed during pre-handoff verification: {name}"
            )


def verify_release(root: Path) -> None:
    root = root.resolve()
    expected_version = verify_dependency_lock(root)
    dist = root / "dist"
    verify_release_set(dist, expected_version)
    binary_name = binary_archive_name(expected_version)
    source_name = source_archive_name(expected_version)
    archive = dist / binary_name
    source_archive = dist / source_name
    tested_archive_sha256 = {
        binary_name: sha256_file(archive),
        source_name: sha256_file(source_archive),
    }

    run_checked(["/usr/bin/unzip", "-tq", str(archive)])
    with tempfile.TemporaryDirectory(
        prefix="Rastrio-pre-handoff-",
        dir="/private/tmp",
    ) as temporary:
        temporary_path = Path(temporary)
        verify_source_archive(root, source_archive, expected_version, temporary_path)
        extraction = temporary_path / "extracted"
        extraction.mkdir()
        run_checked(["/usr/bin/ditto", "-x", "-k", str(archive), str(extraction)])
        extracted_entries = {path.name for path in extraction.iterdir()}
        if extracted_entries != {"Rastrio.app"}:
            raise ValueError(
                f"published ZIP has unexpected top-level entries: "
                f"{sorted(extracted_entries)}"
            )
        app = extraction / "Rastrio.app"
        if not app.is_dir() or app.is_symlink():
            raise ValueError("published ZIP did not extract one Rastrio.app bundle")
        problems = metadata_problems(app)
        if problems:
            raise ValueError(
                "published ZIP propagated forbidden metadata:\n- "
                + "\n- ".join(problems)
            )

        verify_plist(app, expected_version)
        verify_icons(root, app, temporary_path / "icon.iconset")
        verify_legal_resources(root, app)
        run_checked(
            [
                "/usr/bin/codesign",
                "--verify",
                "--deep",
                "--strict",
                "--verbose=1",
                str(app),
            ]
        )
        compatibility = run_checked(
            [sys.executable, str(root / "scripts" / "check_macos_compat.py"), str(app)]
        )
        if not any(app.rglob("libqcocoa.dylib")):
            raise ValueError("Qt Cocoa platform plug-in is missing")

        executable = app / "Contents" / "MacOS" / "Rastrio"
        environment = os.environ.copy()
        environment.pop("QT_PLUGIN_PATH", None)
        environment.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)
        self_test = run_checked(
            [str(executable), "--self-test"],
            environment=environment,
            timeout=120,
        )

    # Re-hash and recheck metadata immediately before success. Finder or a
    # FileProvider process can modify the final path while the deep checks run.
    verify_unchanged_release(dist, tested_archive_sha256, expected_version)
    print(f"Published release checksum and metadata: OK ({CHECKSUM_NAME})")
    print(f"Published bundle version: {expected_version}")
    print(f"Published binary archive: {binary_name}")
    print(f"Published source archive: {source_name}")
    print(compatibility)
    if self_test:
        print(self_test)
    print("Pre-handoff release verification: OK")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Rastrio project root")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        verify_release(args.root)
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
