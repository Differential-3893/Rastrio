#!/usr/bin/env python3
"""Create and atomically publish a validated Rastrio release set."""

from __future__ import annotations

import argparse
from contextlib import suppress
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from typing import Callable
import zipfile


APP_NAME = "Rastrio"
CHECKSUM_NAME = "SHA256SUMS.txt"
LEGAL_DOCUMENTS = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "PRIVACY.md",
    "SOURCE_OFFER.md",
)
LEGAL_LICENSE_FILES = (
    "AGPL-3.0.txt",
    "CPython-3.14.6.txt",
    "GPL-3.0.txt",
    "LGPL-3.0.txt",
    "OpenSSL-3.6.2.txt",
    "Pillow-12.2.0.txt",
    "PyInstaller-6.21.0.txt",
    "PyMuPDF-1.28.0.txt",
    "XZ-5.8.3-0BSD.txt",
    "XZ-5.8.3-COPYING.txt",
    "XZ-5.8.3-GPL-2.0.txt",
    "XZ-5.8.3-GPL-3.0.txt",
    "XZ-5.8.3-LGPL-2.1.txt",
    "XlsxWriter-3.2.9.txt",
    "Zstandard-1.5.7.txt",
    "lxml-6.1.1-LICENSE.txt",
    "lxml-6.1.1-LICENSES.txt",
    "mpdecimal-4.0.1.txt",
    "python-pptx-1.0.2.txt",
    "typing_extensions-4.15.0.txt",
)
LEGAL_SUPPORT_FILES = (
    "legal/README.md",
    "legal/LGPL_RELINKING.md",
    "legal/THIRD_PARTY_SOURCE.md",
    *(f"legal/licenses/{name}" for name in LEGAL_LICENSE_FILES),
)
SOURCE_REQUIRED_FILES = frozenset(
    {
        ".gitattributes",
        ".gitignore",
        ".github/workflows/windows-ci.yml",
        "CHANGELOG.md",
        "README.md",
        "Rastrio-Windows.spec",
        "Rastrio.spec",
        "app.py",
        "build_app.sh",
        "build_windows.ps1",
        "check_env.sh",
        "pyproject.toml",
        "requirements-lock-windows-x64.txt",
        "requirements-lock.txt",
        "requirements.txt",
        "run_app.sh",
        "setup_env.sh",
        "patches/mupdf-1.28.0-windows-vs-upgrade-link-path.patch",
        "patches/pymupdf-1.28.0-windows-vs-upgrade-lib-path.patch",
        "docs/BUILD.md",
        "docs/INSTALL.md",
        "docs/RELEASE_NOTES_0.4.0-beta.1.md",
        "docs/RELEASING.md",
        "docs/WINDOWS_BETA_TESTING.md",
        "rastrio_app/__init__.py",
        "rastrio_app/converter.py",
        "rastrio_app/gui.py",
        "scripts/check_macos_compat.py",
        "scripts/install_pymupdf_from_source.py",
        "scripts/make_app_icon.py",
        "scripts/make_icns.py",
        "scripts/make_ico.py",
        "scripts/prepare_third_party_sources.py",
        "scripts/publish_release.py",
        "scripts/run_with_timeout.py",
        "scripts/verify_release.py",
        "scripts/verify_windows_release.py",
        "scripts/versioning.py",
        "tests/test_app.py",
        "tests/test_branding.py",
        "tests/test_converter.py",
        "tests/test_gui.py",
        "tests/test_pymupdf_source_build.py",
        "tests/test_run_with_timeout.py",
        "tests/test_third_party_sources.py",
        "tests/test_windows_packaging.py",
        "assets/Rastrio-artwork-1024.png",
        "assets/Rastrio.exe.manifest",
        *LEGAL_DOCUMENTS,
        *LEGAL_SUPPORT_FILES,
    }
)
SOURCE_EXCLUDED_PARTS = frozenset(
    {
        ".git",
        ".mypy_cache",
        ".pip-cache",
        ".pyinstaller-cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "build",
        "dist",
        "qa",
        "wheelhouse",
    }
)
SOURCE_EXCLUDED_FILES = frozenset(
    {
        ".DS_Store",
        ".coverage",
        "assets/Rastrio-1024.png",
        "assets/Rastrio.icns",
        "assets/Rastrio.ico",
    }
)
SOURCE_EXCLUDED_SUFFIXES = frozenset(
    {
        ".app",
        ".dll",
        ".dylib",
        ".exe",
        ".o",
        ".pptx",
        ".pyc",
        ".pyd",
        ".pyo",
        ".so",
        ".zip",
    }
)
SOURCE_EXECUTABLES = frozenset(
    {"build_app.sh", "check_env.sh", "run_app.sh", "setup_env.sh"}
)
SOURCE_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
FORBIDDEN_XATTRS = (
    "com.apple.quarantine",
    "com.apple.FinderInfo",
    "com.apple.ResourceFork",
)
XATTR_NOFOLLOW = 0x0001


def validate_release_version(version: str) -> str:
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._+-]*", version) or ".." in version:
        raise ValueError(f"release version is not archive-safe: {version!r}")
    return version


def binary_archive_name(version: str) -> str:
    return f"{APP_NAME}-{validate_release_version(version)}-macOS-arm64.zip"


def source_archive_name(version: str) -> str:
    return f"{APP_NAME}-{validate_release_version(version)}-source.zip"


def source_root_name(version: str) -> str:
    return f"{APP_NAME}-{validate_release_version(version)}"


def expected_entries(version: str) -> frozenset[str]:
    return frozenset(
        (binary_archive_name(version), source_archive_name(version), CHECKSUM_NAME)
    )


def source_path_is_excluded(relative: Path) -> bool:
    relative_text = relative.as_posix()
    if relative_text in SOURCE_EXCLUDED_FILES:
        return True
    if any(
        part == ".DS_Store"
        or part in SOURCE_EXCLUDED_PARTS
        or part.startswith(".dist-publish-")
        or part.endswith(".app")
        or part.endswith(".egg-info")
        for part in relative.parts
    ):
        return True
    return relative.suffix.lower() in SOURCE_EXCLUDED_SUFFIXES


def source_files(root: Path) -> list[Path]:
    root = root.resolve()
    files: list[Path] = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if source_path_is_excluded(relative):
            continue
        if path.is_symlink():
            raise ValueError(f"source release does not permit symlinks: {relative}")
        if path.is_file():
            files.append(relative)
    files.sort(key=lambda path: path.as_posix())
    found = {path.as_posix() for path in files}
    missing = sorted(SOURCE_REQUIRED_FILES - found)
    if missing:
        raise ValueError(f"source release is missing required files: {missing}")
    return files


def _zip_info(name: str, mode: int, *, directory: bool = False) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=SOURCE_TIMESTAMP)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = ((stat.S_IFDIR if directory else stat.S_IFREG) | mode) << 16
    if directory:
        info.external_attr |= 0x10
    return info


def create_source_archive(root: Path, destination: Path, version: str) -> None:
    """Create a byte-stable source ZIP for one source tree and Python runtime."""
    root = root.resolve()
    destination = destination.expanduser().absolute()
    relative_files = source_files(root)
    archive_root = source_root_name(version)
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(
            temporary,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
            strict_timestamps=True,
        ) as archive:
            archive.writestr(
                _zip_info(f"{archive_root}/", 0o755, directory=True),
                b"",
                compresslevel=9,
            )
            for relative in relative_files:
                mode = 0o755 if relative.as_posix() in SOURCE_EXECUTABLES else 0o644
                archive.writestr(
                    _zip_info(f"{archive_root}/{relative.as_posix()}", mode),
                    (root / relative).read_bytes(),
                    compresslevel=9,
                )
        os.replace(temporary, destination)
    finally:
        with suppress(FileNotFoundError):
            temporary.unlink()


def sync_file(path: Path) -> None:
    """Flush a staged release file before its directory entry is published."""
    descriptor = os.open(path, os.O_RDWR | getattr(os, "O_CLOEXEC", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def sync_directory_best_effort(path: Path) -> None:
    """Persist directory-entry changes where the destination volume supports it."""
    descriptor: int | None = None
    try:
        descriptor = os.open(
            path,
            os.O_RDONLY
            | getattr(os, "O_DIRECTORY", 0)
            | getattr(os, "O_CLOEXEC", 0),
        )
        os.fsync(descriptor)
    except OSError:
        # APFS supports directory fsync, while some FileProvider, network, and
        # removable volumes do not. File fsync above remains mandatory.
        pass
    finally:
        if descriptor is not None:
            with suppress(OSError):
                os.close(descriptor)


def sync_release_set(directory: Path, version: str) -> None:
    for name in expected_entries(version):
        sync_file(directory / name)
    sync_directory_best_effort(directory)


def path_xattrs(path: Path) -> set[str]:
    """Return macOS extended-attribute names without following symlinks."""
    if sys.platform != "darwin":
        return set()
    libc = ctypes.CDLL(None, use_errno=True)
    libc.listxattr.argtypes = [
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_int,
    ]
    libc.listxattr.restype = ctypes.c_ssize_t
    encoded_path = os.fsencode(path)
    size = libc.listxattr(encoded_path, None, 0, XATTR_NOFOLLOW)
    if size < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), path)
    if size == 0:
        return set()
    buffer = ctypes.create_string_buffer(size)
    result = libc.listxattr(encoded_path, buffer, size, XATTR_NOFOLLOW)
    if result < 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), path)
    return {
        os.fsdecode(name)
        for name in buffer.raw[:result].split(b"\0")
        if name
    }


def remove_xattr(path: Path, attribute: str) -> None:
    """Remove one macOS extended attribute without following symlinks."""
    if sys.platform != "darwin":
        return
    libc = ctypes.CDLL(None, use_errno=True)
    libc.removexattr.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    libc.removexattr.restype = ctypes.c_int
    result = libc.removexattr(
        os.fsencode(path),
        os.fsencode(attribute),
        XATTR_NOFOLLOW,
    )
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), path)


def tree_paths(root: Path):  # type: ignore[no-untyped-def]
    yield root
    for directory, names, files in os.walk(root, followlinks=False):
        base = Path(directory)
        for name in names:
            yield base / name
        for name in files:
            yield base / name


def clear_release_metadata(root: Path) -> None:
    """Remove metadata that can hide or quarantine local release artifacts."""
    if sys.platform != "darwin":
        return
    hidden_flag = getattr(stat, "UF_HIDDEN", 0)
    change_flags = getattr(os, "chflags", None)
    for path in tree_paths(root):
        attributes = path_xattrs(path)
        for attribute in set(FORBIDDEN_XATTRS) & attributes:
            try:
                remove_xattr(path, attribute)
            except OSError as exc:
                if exc.errno not in {
                    getattr(errno, "ENOATTR", errno.ENODATA),
                    errno.ENODATA,
                    errno.ENOTSUP,
                }:
                    raise
        if path.is_symlink() or not hidden_flag or change_flags is None:
            continue
        details = path.stat(follow_symlinks=False)
        current_flags = getattr(details, "st_flags", 0)
        if current_flags & hidden_flag:
            change_flags(
                path,
                current_flags & ~hidden_flag,
                follow_symlinks=False,
            )


def metadata_problems(root: Path) -> list[str]:
    if sys.platform != "darwin":
        return []
    hidden_flag = getattr(stat, "UF_HIDDEN", 0)
    problems: list[str] = []
    for path in tree_paths(root):
        relative = "." if path == root else str(path.relative_to(root))
        attributes = path_xattrs(path)
        for attribute in FORBIDDEN_XATTRS:
            if attribute in attributes:
                problems.append(f"{relative}: {attribute}")
        if path.is_symlink() or not hidden_flag:
            continue
        current_flags = getattr(
            path.stat(follow_symlinks=False),
            "st_flags",
            0,
        )
        if current_flags & hidden_flag:
            problems.append(f"{relative}: UF_HIDDEN")
    return problems


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def checksum_entries(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        fields = line.split(maxsplit=1)
        if len(fields) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", fields[0]):
            raise ValueError(f"invalid SHA256SUMS.txt line: {raw_line!r}")
        name = fields[1].strip()
        if name.startswith("*"):
            name = name[1:]
        if not name or name in entries:
            raise ValueError(f"invalid or duplicate checksum filename: {name!r}")
        entries[name] = fields[0].lower()
    return entries


def verify_release_set(
    directory: Path,
    version: str,
    *,
    require_clean_metadata: bool = True,
) -> None:
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError(f"release path must be a real directory: {directory}")
    expected = expected_entries(version)
    entries = {path.name for path in directory.iterdir()}
    if entries != expected:
        missing = sorted(expected - entries)
        extras = sorted(entries - expected)
        raise ValueError(
            f"release directory entries differ; missing={missing}, extras={extras}"
        )

    archives = (binary_archive_name(version), source_archive_name(version))
    checksum = directory / CHECKSUM_NAME
    if not checksum.is_file() or checksum.is_symlink():
        raise ValueError(f"checksum must be a regular file: {checksum}")
    manifest = checksum_entries(checksum)
    if set(manifest) != set(archives):
        raise ValueError(
            "checksum file must contain exactly the binary and source archives"
        )
    for archive_name in archives:
        archive = directory / archive_name
        if not archive.is_file() or archive.is_symlink():
            raise ValueError(f"release archive must be a regular file: {archive}")
        if manifest[archive_name] != sha256_file(archive):
            raise ValueError(
                f"release archive does not match SHA256SUMS.txt: {archive_name}"
            )

    if require_clean_metadata:
        problems = metadata_problems(directory)
        if problems:
            raise ValueError("release metadata is not clean:\n- " + "\n- ".join(problems))


def atomic_swap_directories(first: Path, second: Path) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    libc.renameatx_np.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    libc.renameatx_np.restype = ctypes.c_int
    at_fdcwd = -2
    rename_swap = 0x00000002
    result = libc.renameatx_np(
        at_fdcwd,
        os.fsencode(first),
        at_fdcwd,
        os.fsencode(second),
        rename_swap,
    )
    if result != 0:
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def publish_release(
    source: Path,
    destination: Path,
    *,
    version: str,
    post_publish: Callable[[Path], None] | None = None,
) -> None:
    source = source.resolve()
    destination = destination.expanduser().absolute()
    verify_release_set(source, version, require_clean_metadata=False)
    if destination.exists() and (destination.is_symlink() or not destination.is_dir()):
        raise ValueError(f"refusing to replace a non-directory dist path: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(
        tempfile.mkdtemp(
            prefix=".dist-publish-",
            dir=destination.parent,
        )
    )
    swapped = False
    installed_without_previous = False
    cleanup_stage = True
    try:
        for name in expected_entries(version):
            shutil.copyfile(source / name, stage / name)
            (stage / name).chmod(0o644)
        clear_release_metadata(stage)
        sync_release_set(stage, version)
        verify_release_set(stage, version)

        if destination.exists():
            atomic_swap_directories(stage, destination)
            swapped = True
        else:
            os.replace(stage, destination)
            installed_without_previous = True
        sync_directory_best_effort(destination.parent)

        # FileProvider can attach metadata at the final path, so clean and verify again.
        clear_release_metadata(destination)
        sync_release_set(destination, version)
        verify_release_set(destination, version)
        if post_publish is not None:
            post_publish(destination)
    except BaseException as publication_error:
        if swapped:
            try:
                atomic_swap_directories(stage, destination)
                sync_directory_best_effort(destination.parent)
            except BaseException as rollback_error:
                cleanup_stage = False
                raise RuntimeError(
                    "publication failed and atomic rollback also failed; "
                    f"the previous dist is preserved at {stage} and the attempted "
                    f"new dist remains at {destination}; publication error: "
                    f"{publication_error}"
                ) from rollback_error
        elif installed_without_previous and destination.exists():
            try:
                os.replace(destination, stage)
                sync_directory_best_effort(destination.parent)
            except BaseException as rollback_error:
                cleanup_stage = False
                raise RuntimeError(
                    "publication failed and rollback of the first dist also failed; "
                    f"inspect {destination} and {stage}; publication error: "
                    f"{publication_error}"
                ) from rollback_error
        raise
    finally:
        if cleanup_stage:
            shutil.rmtree(stage, ignore_errors=True)
        sync_directory_best_effort(destination.parent)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--create-source",
        action="store_true",
        help="create a deterministic source ZIP instead of publishing a release set",
    )
    parser.add_argument("--version", required=True, help="release version")
    parser.add_argument(
        "--verify-root",
        type=Path,
        help=(
            "run scripts/verify_release.py for this project before committing "
            "the publication transaction"
        ),
    )
    parser.add_argument("source", type=Path, help="validated temporary release directory")
    parser.add_argument("destination", type=Path, help="published dist directory")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        validate_release_version(args.version)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if args.create_source:
        if args.verify_root is not None:
            raise SystemExit("--create-source cannot be combined with --verify-root")
        try:
            create_source_archive(args.source, args.destination, args.version)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Deterministic source archive created: {args.destination.resolve()}")
        return 0

    post_publish = None
    if args.verify_root is not None:
        verify_root = args.verify_root.resolve()
        expected_destination = (verify_root / "dist").absolute()
        if args.destination.expanduser().absolute() != expected_destination:
            raise SystemExit(
                "--verify-root requires the destination to be that project root's dist"
            )

        def verify_before_commit(destination: Path) -> None:
            del destination
            try:
                result = subprocess.run(
                    [
                        sys.executable,
                        str(verify_root / "scripts" / "verify_release.py"),
                        str(verify_root),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=600,
                )
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError(
                    "post-publication verification timed out after 600 seconds"
                ) from exc
            if result.returncode != 0:
                details = "\n".join(
                    part.strip()
                    for part in (result.stdout, result.stderr)
                    if part.strip()
                )
                raise RuntimeError(
                    "post-publication verification failed before commit"
                    + (f":\n{details}" if details else "")
                )
            if result.stdout:
                print(result.stdout.rstrip())

        post_publish = verify_before_commit
    try:
        publish_release(
            args.source,
            args.destination,
            version=args.version,
            post_publish=post_publish,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(f"Release set published atomically: {args.destination.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
