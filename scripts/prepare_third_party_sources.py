#!/usr/bin/env python3
"""Prepare Rastrio's verified third-party corresponding-source bundle locally."""

from __future__ import annotations

import argparse
from contextlib import suppress
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tarfile
import tempfile
import tomllib
from typing import BinaryIO, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import zipfile


APP_NAME = "Rastrio"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RELEASE_VERSION = tomllib.loads(
    (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
)["project"]["version"]
BUNDLE_ROOT = f"{APP_NAME}-{RELEASE_VERSION}-third-party-source"
BUNDLE_NAME = f"{BUNDLE_ROOT}.zip"
INNER_CHECKSUM_NAME = "UPSTREAM_SOURCE_SHA256SUMS.txt"
OUTER_CHECKSUM_NAME = "THIRD_PARTY_SOURCE_SHA256SUMS.txt"
MANIFEST_NAME = "THIRD_PARTY_SOURCE_MANIFEST.json"
SOURCE_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
DOWNLOAD_BLOCK_SIZE = 1024 * 1024
LEGAL_FILENAMES = ("LGPL_RELINKING.md", "THIRD_PARTY_SOURCE.md")


@dataclass(frozen=True, slots=True)
class SourceArtifact:
    """One immutable upstream source archive required by the binary release."""

    component: str
    version: str
    license: str
    filename: str
    url: str
    size: int
    sha256: str
    archive_root: str
    required_members: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class CompatibilityPatch:
    component: str
    filename: str
    target: str
    sha256: str


ARTIFACTS = (
    SourceArtifact(
        component="PyMuPDF",
        version="1.28.0",
        license="AGPL-3.0-only",
        filename="pymupdf-1.28.0.tar.gz",
        url=(
            "https://files.pythonhosted.org/packages/8e/e9/"
            "6d6c5d6c0a3551bffd47681a6240caf941727f195b45593cf20ab36f018f/"
            "pymupdf-1.28.0.tar.gz"
        ),
        size=87_637_751,
        sha256="e53f3567403a92da15caa9e7ae0164327fff48817e9f40175367fb9de524258d",
        archive_root="pymupdf-1.28.0",
        required_members=("COPYING", "pyproject.toml", "setup.py"),
    ),
    SourceArtifact(
        component="MuPDF",
        version="1.28.0",
        license="AGPL-3.0-or-later",
        filename="mupdf-1.28.0-source.tar.gz",
        url="https://mupdf.com/downloads/archive/mupdf-1.28.0-source.tar.gz",
        size=68_923_736,
        sha256="21c7f064903154f1c3a7458bee81f130fc36f9b5147ea13328f9980e02d2dea2",
        archive_root="mupdf-1.28.0-source",
        required_members=(
            "COPYING",
            "Makefile",
            "scripts/wrap/__main__.py",
            "source/fitz/document.c",
        ),
    ),
    SourceArtifact(
        component="PySide6 and Shiboken6",
        version="6.11.1",
        license="LGPL-3.0-only",
        filename="pyside-setup-everywhere-src-6.11.1.tar.xz",
        url=(
            "https://download.qt.io/official_releases/QtForPython/pyside6/"
            "PySide6-6.11.1-src/pyside-setup-everywhere-src-6.11.1.tar.xz"
        ),
        size=17_963_432,
        sha256="6ffd9835bb0dd2c56f061d62f1616bb1707cfc0202b80e3165d6be087f3965e2",
        archive_root="pyside-setup-everywhere-src-6.11.1",
        required_members=(
            "CMakeLists.txt",
            "LICENSES/LGPL-3.0-only.txt",
            "sources/pyside6/CMakeLists.txt",
            "sources/shiboken6/CMakeLists.txt",
        ),
    ),
    SourceArtifact(
        component="Qt Base",
        version="6.11.1",
        license="LGPL-3.0-only",
        filename="qtbase-everywhere-src-6.11.1.tar.xz",
        url=(
            "https://download.qt.io/official_releases/qt/6.11/6.11.1/"
            "submodules/qtbase-everywhere-src-6.11.1.tar.xz"
        ),
        size=50_648_500,
        sha256="d9594a31228aa23ad6b531719a29b45f0f3989fe6c136d45767ea179f233c1ac",
        archive_root="qtbase-everywhere-src-6.11.1",
        required_members=(
            "CMakeLists.txt",
            "LICENSES/LGPL-3.0-only.txt",
            "src/corelib/CMakeLists.txt",
        ),
    ),
    SourceArtifact(
        component="Qt SVG",
        version="6.11.1",
        license="LGPL-3.0-only",
        filename="qtsvg-everywhere-src-6.11.1.tar.xz",
        url=(
            "https://download.qt.io/official_releases/qt/6.11/6.11.1/"
            "submodules/qtsvg-everywhere-src-6.11.1.tar.xz"
        ),
        size=2_336_944,
        sha256="7f3cf02f4824bf03c2c5859ea6db173bf1482a1daf24e6cdf7bc78cfa26a8a94",
        archive_root="qtsvg-everywhere-src-6.11.1",
        required_members=(
            "CMakeLists.txt",
            "LICENSES/LGPL-3.0-only.txt",
            "src/svg/CMakeLists.txt",
        ),
    ),
    SourceArtifact(
        component="Qt Image Formats",
        version="6.11.1",
        license="LGPL-3.0-only",
        filename="qtimageformats-everywhere-src-6.11.1.tar.xz",
        url=(
            "https://download.qt.io/official_releases/qt/6.11/6.11.1/"
            "submodules/qtimageformats-everywhere-src-6.11.1.tar.xz"
        ),
        size=2_032_792,
        sha256="b2bf6c6845ac175ed7f819145483ba4676f617aaa6a5012c8efee63c8bbac413",
        archive_root="qtimageformats-everywhere-src-6.11.1",
        required_members=(
            "CMakeLists.txt",
            "LICENSES/LGPL-3.0-only.txt",
            "src/plugins/imageformats/CMakeLists.txt",
        ),
    ),
    SourceArtifact(
        component="Qt Translations",
        version="6.11.1",
        license="LGPL-3.0-only",
        filename="qttranslations-everywhere-src-6.11.1.tar.xz",
        url=(
            "https://download.qt.io/official_releases/qt/6.11/6.11.1/"
            "submodules/qttranslations-everywhere-src-6.11.1.tar.xz"
        ),
        size=1_684_616,
        sha256="37c02c81206594c7bb4edca85ac93e8e55a9836b70c960fde6cb0f8623ec5677",
        archive_root="qttranslations-everywhere-src-6.11.1",
        required_members=("CMakeLists.txt", "licenseRule.json", "translations/README"),
    ),
)
COMPATIBILITY_PATCHES = (
    CompatibilityPatch(
        component="PyMuPDF 1.28.0",
        filename="pymupdf-1.28.0-windows-vs-upgrade-lib-path.patch",
        target="pymupdf-1.28.0/setup.py",
        sha256="e0a76b8f2a3c3fe3fed87a5e0158e26cc13ed352bd015407d3086798d536dfa2",
    ),
    CompatibilityPatch(
        component="MuPDF 1.28.0",
        filename="mupdf-1.28.0-windows-vs-upgrade-link-path.patch",
        target="mupdf-1.28.0-source/scripts/wrap/__main__.py",
        sha256="e3fc34f2dd3189e4b97e5775006e012ac277711153830a6e607033a32f0a007c",
    ),
)


UrlOpen = Callable[..., BinaryIO]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(DOWNLOAD_BLOCK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_artifacts(artifacts: tuple[SourceArtifact, ...]) -> None:
    filenames: set[str] = set()
    for artifact in artifacts:
        if artifact.filename in filenames:
            raise ValueError(f"duplicate source filename: {artifact.filename}")
        filenames.add(artifact.filename)
        if Path(artifact.filename).name != artifact.filename:
            raise ValueError(f"source filename is not a basename: {artifact.filename}")
        if not artifact.url.startswith("https://"):
            raise ValueError(f"source URL is not HTTPS: {artifact.url}")
        if artifact.size <= 0:
            raise ValueError(f"source size is not positive: {artifact.filename}")
        if not re.fullmatch(r"[0-9a-f]{64}", artifact.sha256):
            raise ValueError(f"invalid source SHA-256: {artifact.filename}")
        if PurePosixPath(artifact.archive_root).name != artifact.archive_root:
            raise ValueError(f"invalid archive root: {artifact.archive_root}")
        if not artifact.required_members:
            raise ValueError(f"no required archive members: {artifact.filename}")
        for member in artifact.required_members:
            path = PurePosixPath(member)
            if path.is_absolute() or ".." in path.parts or path.as_posix() != member:
                raise ValueError(
                    f"invalid required archive member for {artifact.filename}: {member}"
                )


def validate_compatibility_patches(
    patches: tuple[CompatibilityPatch, ...],
) -> None:
    filenames: set[str] = set()
    targets: set[str] = set()
    for patch in patches:
        if Path(patch.filename).name != patch.filename:
            raise ValueError(
                f"compatibility patch filename is not a basename: {patch.filename}"
            )
        if patch.filename in filenames:
            raise ValueError(f"duplicate compatibility patch: {patch.filename}")
        filenames.add(patch.filename)
        target = PurePosixPath(patch.target)
        if (
            target.is_absolute()
            or ".." in target.parts
            or target.as_posix() != patch.target
        ):
            raise ValueError(
                f"invalid compatibility patch target: {patch.target}"
            )
        if patch.target in targets:
            raise ValueError(
                f"duplicate compatibility patch target: {patch.target}"
            )
        targets.add(patch.target)
        if not re.fullmatch(r"[0-9a-f]{64}", patch.sha256):
            raise ValueError(
                f"invalid compatibility patch SHA-256: {patch.filename}"
            )


def load_compatibility_patches(
    patch_root: Path,
    patches: tuple[CompatibilityPatch, ...] = COMPATIBILITY_PATCHES,
) -> dict[str, bytes]:
    validate_compatibility_patches(patches)
    documents: dict[str, bytes] = {}
    for patch in patches:
        path = patch_root / patch.filename
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"required compatibility patch is missing: {path}")
        payload = path.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        if digest != patch.sha256:
            raise ValueError(
                f"compatibility patch has wrong SHA-256: {patch.filename}; "
                f"expected {patch.sha256}, found {digest}"
            )
        documents[patch.filename] = payload
    validate_patch_documents(documents, patches)
    return documents


def validate_patch_documents(
    documents: dict[str, bytes],
    patches: tuple[CompatibilityPatch, ...],
) -> None:
    expected = {patch.filename for patch in patches}
    actual = set(documents)
    if actual != expected:
        raise ValueError(
            "compatibility patch document set differs; "
            f"missing={sorted(expected - actual)}, extras={sorted(actual - expected)}"
        )
    for patch in patches:
        digest = hashlib.sha256(documents[patch.filename]).hexdigest()
        if digest != patch.sha256:
            raise ValueError(
                f"compatibility patch has wrong SHA-256: {patch.filename}; "
                f"expected {patch.sha256}, found {digest}"
            )


def safe_tar_member_name(name: str, filename: str) -> str:
    if "\\" in name:
        raise ValueError(f"archive member uses a backslash in {filename}: {name}")
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"unsafe archive member in {filename}: {name}")
    normalized = path.as_posix().rstrip("/")
    if not normalized or normalized == ".":
        raise ValueError(f"empty archive member in {filename}")
    return normalized


def verify_source_archive(path: Path, artifact: SourceArtifact) -> None:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"source archive must be a regular file: {path}")
    actual_size = path.stat().st_size
    if actual_size != artifact.size:
        raise ValueError(
            f"wrong byte size for {artifact.filename}: "
            f"expected {artifact.size}, found {actual_size}"
        )
    actual_sha256 = sha256_file(path)
    if actual_sha256 != artifact.sha256:
        raise ValueError(
            f"wrong SHA-256 for {artifact.filename}: "
            f"expected {artifact.sha256}, found {actual_sha256}"
        )

    try:
        with tarfile.open(path, mode="r:*") as archive:
            members = {
                safe_tar_member_name(member.name, artifact.filename)
                for member in archive
            }
    except (OSError, tarfile.TarError) as exc:
        raise ValueError(f"invalid source archive {artifact.filename}: {exc}") from exc

    root_prefix = f"{artifact.archive_root}/"
    outside_root = sorted(
        member
        for member in members
        if member != artifact.archive_root and not member.startswith(root_prefix)
    )
    if outside_root:
        raise ValueError(
            f"unexpected top-level member in {artifact.filename}: {outside_root[0]}"
        )
    missing = [
        member
        for member in artifact.required_members
        if f"{artifact.archive_root}/{member}" not in members
    ]
    if missing:
        raise ValueError(
            f"required members missing from {artifact.filename}: {missing}"
        )


def _response_header(response: BinaryIO, name: str) -> str | None:
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    return headers.get(name)


def download_artifact(
    artifact: SourceArtifact,
    destination: Path,
    *,
    offline: bool = False,
    timeout: float = 60.0,
    opener: UrlOpen = urlopen,
) -> Path:
    """Download one artifact atomically, or reuse an already verified copy."""
    destination = destination.expanduser().absolute()
    if destination.exists():
        try:
            verify_source_archive(destination, artifact)
        except ValueError:
            if offline:
                raise
        else:
            return destination
    elif offline:
        raise ValueError(f"verified source archive is unavailable: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{artifact.filename}.", suffix=".download", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        request = Request(
            artifact.url,
            headers={
                "Accept-Encoding": "identity",
                "User-Agent": f"{APP_NAME}/{RELEASE_VERSION} source-preparer",
            },
        )
        with os.fdopen(descriptor, "wb") as output:
            descriptor = -1
            with opener(request, timeout=timeout) as response:
                status = getattr(response, "status", 200)
                if status != 200:
                    raise ValueError(
                        f"unexpected HTTP status for {artifact.filename}: {status}"
                    )
                final_url = getattr(response, "geturl", lambda: artifact.url)()
                if not str(final_url).startswith("https://"):
                    raise ValueError(
                        f"download redirected away from HTTPS: {artifact.filename}"
                    )
                content_length = _response_header(response, "Content-Length")
                if content_length is not None:
                    try:
                        advertised_size = int(content_length)
                    except ValueError as exc:
                        raise ValueError(
                            f"invalid Content-Length for {artifact.filename}: "
                            f"{content_length!r}"
                        ) from exc
                    if advertised_size != artifact.size:
                        raise ValueError(
                            f"wrong HTTP Content-Length for {artifact.filename}: "
                            f"expected {artifact.size}, found {advertised_size}"
                        )

                total = 0
                while block := response.read(DOWNLOAD_BLOCK_SIZE):
                    total += len(block)
                    if total > artifact.size:
                        raise ValueError(
                            f"download exceeded expected size for {artifact.filename}"
                        )
                    output.write(block)
            output.flush()
            os.fsync(output.fileno())

        verify_source_archive(temporary, artifact)
        os.replace(temporary, destination)
        destination.chmod(0o644)
        return destination
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        with suppress(FileNotFoundError):
            temporary.unlink()


def checksum_document(
    artifacts: tuple[SourceArtifact, ...],
    patches: tuple[CompatibilityPatch, ...] = COMPATIBILITY_PATCHES,
) -> bytes:
    source_lines = "".join(
        f"{artifact.sha256}  archives/{artifact.filename}\n"
        for artifact in artifacts
    )
    patch_lines = "".join(
        f"{patch.sha256}  patches/{patch.filename}\n"
        for patch in patches
    )
    return (source_lines + patch_lines).encode("utf-8")


def manifest_document(
    artifacts: tuple[SourceArtifact, ...],
    patches: tuple[CompatibilityPatch, ...] = COMPATIBILITY_PATCHES,
) -> bytes:
    document = {
        "artifacts": [
            {
                "bytes": artifact.size,
                "component": artifact.component,
                "filename": artifact.filename,
                "license": artifact.license,
                "sha256": artifact.sha256,
                "url": artifact.url,
                "version": artifact.version,
            }
            for artifact in artifacts
        ],
        "bundle": BUNDLE_NAME,
        "format_version": 2,
        "patches": [
            {
                "component": patch.component,
                "filename": patch.filename,
                "sha256": patch.sha256,
                "target": patch.target,
            }
            for patch in patches
        ],
        "release": f"{APP_NAME} {RELEASE_VERSION}",
    }
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def outer_checksum_document(bundle: Path) -> bytes:
    return f"{sha256_file(bundle)}  {bundle.name}\n".encode("utf-8")


def write_outer_checksum(bundle: Path, destination: Path) -> None:
    """Atomically write the release-asset checksum for the outer source ZIP."""
    destination = destination.expanduser().absolute()
    if destination.is_symlink():
        raise ValueError(f"refusing to replace a symlink: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            descriptor = -1
            output.write(outer_checksum_document(bundle))
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, destination)
        destination.chmod(0o644)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        with suppress(FileNotFoundError):
            temporary.unlink()


def verify_outer_checksum(bundle: Path, checksum: Path) -> None:
    if not checksum.is_file() or checksum.is_symlink():
        raise ValueError(f"outer checksum must be a regular file: {checksum}")
    if checksum.read_bytes() != outer_checksum_document(bundle):
        raise ValueError(f"outer checksum does not match {bundle.name}")


def _zip_info(name: str, mode: int, *, directory: bool = False) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=SOURCE_TIMESTAMP)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = ((stat.S_IFDIR if directory else stat.S_IFREG) | mode) << 16
    if directory:
        info.external_attr |= 0x10
    return info


def create_bundle(
    destination: Path,
    downloaded: dict[str, Path],
    legal_documents: dict[str, bytes],
    artifacts: tuple[SourceArtifact, ...],
    patch_documents: dict[str, bytes],
    patches: tuple[CompatibilityPatch, ...],
) -> None:
    validate_patch_documents(patch_documents, patches)
    destination = destination.expanduser().absolute()
    if destination.is_symlink():
        raise ValueError(f"refusing to replace a symlink: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        text_entries = {
            f"{BUNDLE_ROOT}/{INNER_CHECKSUM_NAME}": checksum_document(
                artifacts,
                patches,
            ),
            f"{BUNDLE_ROOT}/{MANIFEST_NAME}": manifest_document(
                artifacts,
                patches,
            ),
            **{
                f"{BUNDLE_ROOT}/legal/{filename}": payload
                for filename, payload in legal_documents.items()
            },
            **{
                f"{BUNDLE_ROOT}/patches/{filename}": payload
                for filename, payload in patch_documents.items()
            },
        }
        with zipfile.ZipFile(
            temporary,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
            strict_timestamps=True,
        ) as archive:
            for directory in (
                f"{BUNDLE_ROOT}/",
                f"{BUNDLE_ROOT}/archives/",
                f"{BUNDLE_ROOT}/legal/",
                f"{BUNDLE_ROOT}/patches/",
            ):
                archive.writestr(
                    _zip_info(directory, 0o755, directory=True),
                    b"",
                    compresslevel=9,
                )
            for name in sorted(text_entries):
                archive.writestr(
                    _zip_info(name, 0o644),
                    text_entries[name],
                    compresslevel=9,
                )
            for artifact in artifacts:
                name = f"{BUNDLE_ROOT}/archives/{artifact.filename}"
                info = _zip_info(name, 0o644)
                info.compress_type = zipfile.ZIP_STORED
                with (
                    downloaded[artifact.filename].open("rb") as source,
                    archive.open(info, "w") as bundled,
                ):
                    shutil.copyfileobj(source, bundled, DOWNLOAD_BLOCK_SIZE)
        with temporary.open("r+b") as stream:
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        destination.chmod(0o644)
    finally:
        with suppress(FileNotFoundError):
            temporary.unlink()


def _zip_member_digest(archive: zipfile.ZipFile, name: str) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with archive.open(name) as stream:
        while block := stream.read(DOWNLOAD_BLOCK_SIZE):
            size += len(block)
            digest.update(block)
    return size, digest.hexdigest()


def verify_bundle(
    path: Path,
    legal_documents: dict[str, bytes],
    artifacts: tuple[SourceArtifact, ...],
    patch_documents: dict[str, bytes] | None = None,
    patches: tuple[CompatibilityPatch, ...] = COMPATIBILITY_PATCHES,
) -> None:
    if patch_documents is None:
        patch_documents = load_compatibility_patches(
            PROJECT_ROOT / "patches",
            patches,
        )
    validate_patch_documents(patch_documents, patches)
    expected_files = {
        f"{BUNDLE_ROOT}/{INNER_CHECKSUM_NAME}",
        f"{BUNDLE_ROOT}/{MANIFEST_NAME}",
        *(f"{BUNDLE_ROOT}/legal/{name}" for name in legal_documents),
        *(f"{BUNDLE_ROOT}/archives/{item.filename}" for item in artifacts),
        *(f"{BUNDLE_ROOT}/patches/{item.filename}" for item in patches),
    }
    expected_directories = {
        f"{BUNDLE_ROOT}/",
        f"{BUNDLE_ROOT}/archives/",
        f"{BUNDLE_ROOT}/legal/",
        f"{BUNDLE_ROOT}/patches/",
    }
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                raise ValueError("third-party source ZIP contains duplicate entries")
            if set(names) != expected_files | expected_directories:
                missing = sorted((expected_files | expected_directories) - set(names))
                extras = sorted(set(names) - (expected_files | expected_directories))
                raise ValueError(
                    f"third-party source ZIP entries differ; "
                    f"missing={missing}, extras={extras}"
                )
            if archive.testzip() is not None:
                raise ValueError("third-party source ZIP has a failed CRC")

            for artifact in artifacts:
                name = f"{BUNDLE_ROOT}/archives/{artifact.filename}"
                size, digest = _zip_member_digest(archive, name)
                if size != artifact.size or digest != artifact.sha256:
                    raise ValueError(f"bundled source archive differs: {artifact.filename}")
            for patch in patches:
                name = f"{BUNDLE_ROOT}/patches/{patch.filename}"
                _size, digest = _zip_member_digest(archive, name)
                if digest != patch.sha256:
                    raise ValueError(
                        f"bundled compatibility patch differs: {patch.filename}"
                    )
            if archive.read(
                f"{BUNDLE_ROOT}/{INNER_CHECKSUM_NAME}"
            ) != checksum_document(
                artifacts,
                patches,
            ):
                raise ValueError("bundled third-party checksum manifest differs")
            if archive.read(f"{BUNDLE_ROOT}/{MANIFEST_NAME}") != manifest_document(
                artifacts,
                patches,
            ):
                raise ValueError("bundled third-party source manifest differs")
            for filename, payload in legal_documents.items():
                if archive.read(f"{BUNDLE_ROOT}/legal/{filename}") != payload:
                    raise ValueError(f"bundled legal document differs: {filename}")
            for filename, payload in patch_documents.items():
                if archive.read(f"{BUNDLE_ROOT}/patches/{filename}") != payload:
                    raise ValueError(
                        f"bundled compatibility patch differs: {filename}"
                    )
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError(f"invalid third-party source ZIP: {path}") from exc


def load_legal_documents(legal_root: Path) -> dict[str, bytes]:
    documents: dict[str, bytes] = {}
    for filename in LEGAL_FILENAMES:
        path = legal_root / filename
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"required legal document is missing: {path}")
        payload = path.read_bytes()
        if not payload:
            raise ValueError(f"required legal document is empty: {path}")
        documents[filename] = payload
    return documents


def prepare_bundle(
    output_directory: Path,
    *,
    cache_directory: Path | None = None,
    legal_root: Path | None = None,
    patch_root: Path | None = None,
    artifacts: tuple[SourceArtifact, ...] = ARTIFACTS,
    patches: tuple[CompatibilityPatch, ...] = COMPATIBILITY_PATCHES,
    offline: bool = False,
    timeout: float = 60.0,
    opener: UrlOpen = urlopen,
) -> Path:
    """Download, validate, and bundle exact source archives without publishing."""
    validate_artifacts(artifacts)
    validate_compatibility_patches(patches)
    output_directory = output_directory.expanduser().absolute()
    if output_directory.exists() and (
        output_directory.is_symlink() or not output_directory.is_dir()
    ):
        raise ValueError(f"output path must be a real directory: {output_directory}")
    output_directory.mkdir(parents=True, exist_ok=True)
    cache = (
        cache_directory.expanduser().absolute()
        if cache_directory is not None
        else output_directory / "downloads"
    )
    if cache.exists() and (cache.is_symlink() or not cache.is_dir()):
        raise ValueError(f"cache path must be a real directory: {cache}")
    cache.mkdir(parents=True, exist_ok=True)

    documents = load_legal_documents(
        legal_root.expanduser().absolute()
        if legal_root is not None
        else PROJECT_ROOT / "legal"
    )
    patch_documents = load_compatibility_patches(
        patch_root.expanduser().absolute()
        if patch_root is not None
        else PROJECT_ROOT / "patches",
        patches,
    )
    downloaded: dict[str, Path] = {}
    for artifact in artifacts:
        path = download_artifact(
            artifact,
            cache / artifact.filename,
            offline=offline,
            timeout=timeout,
            opener=opener,
        )
        downloaded[artifact.filename] = path

    destination = output_directory / BUNDLE_NAME
    create_bundle(
        destination,
        downloaded,
        documents,
        artifacts,
        patch_documents,
        patches,
    )
    verify_bundle(
        destination,
        documents,
        artifacts,
        patch_documents,
        patches,
    )
    outer_checksum = output_directory / OUTER_CHECKSUM_NAME
    write_outer_checksum(destination, outer_checksum)
    verify_outer_checksum(destination, outer_checksum)
    return destination


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output_directory",
        type=Path,
        help="local staging directory (do not use the project's strict dist directory)",
    )
    parser.add_argument(
        "--cache-directory",
        type=Path,
        help="optional persistent cache for the seven verified upstream archives",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="require all verified archives to exist in the cache; never download",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="per-request network timeout in seconds (default: 60)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        bundle = prepare_bundle(
            args.output_directory,
            cache_directory=args.cache_directory,
            offline=args.offline,
            timeout=args.timeout,
        )
    except (HTTPError, OSError, URLError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(f"Verified third-party source bundle created locally: {bundle}")
    print(f"SHA-256: {sha256_file(bundle)}")
    print(f"Checksum manifest: {bundle.parent / OUTER_CHECKSUM_NAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
