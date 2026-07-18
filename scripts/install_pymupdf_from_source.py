#!/usr/bin/env python3
"""Build and install the release PDF engine from verified upstream sources."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
import hashlib
from importlib import metadata
import os
from pathlib import Path, PurePosixPath
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
from typing import Protocol
from urllib.parse import urlsplit
import urllib.request


PYMUPDF_VERSION = "1.28.0"
MUPDF_VERSION = "1.28.0"
EXPECTED_RUNTIME = (PYMUPDF_VERSION, MUPDF_VERSION)
BUILD_REQUIREMENTS = {
    "libclang": "18.1.1",
    "pipcl": "12",
    "swig": "4.4.1",
}
DOWNLOAD_CHUNK_SIZE = 1024 * 1024


class DownloadResponse(Protocol):
    status: int
    headers: Mapping[str, str]

    def __enter__(self) -> DownloadResponse: ...

    def __exit__(self, *args: object) -> None: ...

    def geturl(self) -> str: ...

    def read(self, size: int = -1) -> bytes: ...


@dataclass(frozen=True)
class SourceArtifact:
    component: str
    filename: str
    url: str
    size: int
    sha256: str
    archive_root: str
    required_members: tuple[str, ...]


PYMUPDF_SOURCE = SourceArtifact(
    component=f"PyMuPDF {PYMUPDF_VERSION}",
    filename=f"pymupdf-{PYMUPDF_VERSION}.tar.gz",
    url=(
        "https://files.pythonhosted.org/packages/8e/e9/"
        "6d6c5d6c0a3551bffd47681a6240caf941727f195b45593cf20ab36f018f/"
        f"pymupdf-{PYMUPDF_VERSION}.tar.gz"
    ),
    size=87_637_751,
    sha256="e53f3567403a92da15caa9e7ae0164327fff48817e9f40175367fb9de524258d",
    archive_root=f"pymupdf-{PYMUPDF_VERSION}",
    required_members=("COPYING", "pyproject.toml", "setup.py"),
)
MUPDF_SOURCE = SourceArtifact(
    component=f"MuPDF {MUPDF_VERSION}",
    filename=f"mupdf-{MUPDF_VERSION}-source.tar.gz",
    url=f"https://mupdf.com/downloads/archive/mupdf-{MUPDF_VERSION}-source.tar.gz",
    size=68_923_736,
    sha256="21c7f064903154f1c3a7458bee81f130fc36f9b5147ea13328f9980e02d2dea2",
    archive_root=f"mupdf-{MUPDF_VERSION}-source",
    required_members=(
        "COPYING",
        "include/mupdf/fitz/version.h",
        "scripts/mupdfwrap.py",
    ),
)
SOURCE_ARTIFACTS = (PYMUPDF_SOURCE, MUPDF_SOURCE)
MUPDF_BUILD_REFERENCE = f"../../mupdf/{MUPDF_SOURCE.archive_root}"


def validate_artifact_definition(artifact: SourceArtifact) -> None:
    if urlsplit(artifact.url).scheme != "https":
        raise ValueError(f"source URL must use HTTPS: {artifact.url}")
    if artifact.filename.lower().endswith(".whl"):
        raise ValueError(f"prebuilt wheels are forbidden: {artifact.filename}")
    if artifact.size <= 0:
        raise ValueError(f"source byte size must be positive: {artifact.filename}")
    if not re.fullmatch(r"[0-9a-f]{64}", artifact.sha256):
        raise ValueError(f"invalid source SHA-256: {artifact.filename}")
    if not artifact.archive_root or "/" in artifact.archive_root:
        raise ValueError(f"invalid archive root: {artifact.archive_root!r}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(DOWNLOAD_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_artifact(path: Path, artifact: SourceArtifact) -> Path:
    validate_artifact_definition(artifact)
    if not path.is_file():
        raise ValueError(f"verified source archive is missing: {path}")
    actual_size = path.stat().st_size
    if actual_size != artifact.size:
        raise ValueError(
            f"{artifact.filename} has wrong byte size: "
            f"{actual_size} (expected {artifact.size})"
        )
    actual_sha256 = sha256_file(path)
    if actual_sha256 != artifact.sha256:
        raise ValueError(
            f"{artifact.filename} has wrong SHA-256: "
            f"{actual_sha256} (expected {artifact.sha256})"
        )
    return path


def download_artifact(
    artifact: SourceArtifact,
    destination: Path,
    *,
    offline: bool = False,
    timeout: float = 120.0,
    opener: Callable[..., DownloadResponse] = urllib.request.urlopen,
) -> Path:
    """Download one source archive atomically, then enforce size and hash."""
    validate_artifact_definition(artifact)
    destination = destination.expanduser().absolute()
    if destination.exists():
        return verify_artifact(destination, artifact)
    if offline:
        raise ValueError(f"offline source archive is missing: {destination}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{artifact.filename}.", suffix=".download", dir=destination.parent
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        request = urllib.request.Request(
            artifact.url,
            headers={"User-Agent": "Rastrio-source-builder/1"},
        )
        with opener(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise ValueError(
                    f"download failed for {artifact.filename}: HTTP {status}"
                )
            final_url = response.geturl()
            if urlsplit(final_url).scheme != "https":
                raise ValueError(f"source download redirected away from HTTPS: {final_url}")
            content_length = response.headers.get("Content-Length")
            if content_length is not None and int(content_length) != artifact.size:
                raise ValueError(
                    f"{artifact.filename} has unexpected Content-Length: "
                    f"{content_length} (expected {artifact.size})"
                )
            with temporary.open("wb") as output:
                for chunk in iter(lambda: response.read(DOWNLOAD_CHUNK_SIZE), b""):
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
        verify_artifact(temporary, artifact)
        temporary.chmod(0o644)
        os.replace(temporary, destination)
        return verify_artifact(destination, artifact)
    finally:
        with suppress(FileNotFoundError):
            temporary.unlink()


def _validated_archive_members(
    archive: tarfile.TarFile,
    artifact: SourceArtifact,
) -> list[tarfile.TarInfo]:
    members = archive.getmembers()
    names: set[str] = set()
    for member in members:
        pure = PurePosixPath(member.name)
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(
                f"unsafe member in {artifact.filename}: {member.name!r}"
            )
        if not pure.parts or pure.parts[0] != artifact.archive_root:
            raise ValueError(
                f"unexpected archive root in {artifact.filename}: {member.name!r}"
            )
        names.add(pure.as_posix().rstrip("/"))

    missing = sorted(
        f"{artifact.archive_root}/{relative}"
        for relative in artifact.required_members
        if f"{artifact.archive_root}/{relative}" not in names
    )
    if missing:
        raise ValueError(
            f"required members missing from {artifact.filename}: {missing}"
        )
    return members


def extract_verified_source(
    archive_path: Path,
    artifact: SourceArtifact,
    destination: Path,
) -> Path:
    verify_artifact(archive_path, artifact)
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, mode="r:gz") as archive:
        members = _validated_archive_members(archive, artifact)
        archive.extractall(destination, members=members, filter="data")
    source_root = destination / artifact.archive_root
    if not source_root.is_dir():
        raise ValueError(f"extracted source root is missing: {source_root}")
    return source_root


def _assignment(source: str, name: str) -> str:
    match = re.search(
        rf"(?m)^{re.escape(name)}\s*=\s*(['\"])([^'\"]+)\1\s*$",
        source,
    )
    if not match:
        raise ValueError(f"could not find {name} in PyMuPDF setup.py")
    return match.group(2)


def verify_source_versions(pymupdf_root: Path, mupdf_root: Path) -> None:
    setup_source = (pymupdf_root / "setup.py").read_text(encoding="utf-8")
    if _assignment(setup_source, "version_p") != PYMUPDF_VERSION:
        raise ValueError("PyMuPDF source version does not match the release pin")
    if _assignment(setup_source, "version_mupdf") != MUPDF_VERSION:
        raise ValueError("PyMuPDF source requests a different MuPDF version")

    version_header = (
        mupdf_root / "include" / "mupdf" / "fitz" / "version.h"
    ).read_text(encoding="utf-8")
    values: list[str] = []
    for field in ("MAJOR", "MINOR", "PATCH"):
        match = re.search(
            rf"(?m)^#define FZ_VERSION_{field}\s+([0-9]+)\s*$",
            version_header,
        )
        if not match:
            raise ValueError(f"MuPDF version header is missing {field}")
        values.append(match.group(1))
    actual_mupdf = ".".join(values)
    if actual_mupdf != MUPDF_VERSION:
        raise ValueError(
            f"MuPDF source version is {actual_mupdf}, expected {MUPDF_VERSION}"
        )


def verify_supported_host() -> None:
    if sys.version_info[:2] != (3, 14):
        raise RuntimeError("PyMuPDF must be built with Python 3.14.")
    if platform.machine() != "arm64":
        raise RuntimeError("PyMuPDF must be built with a native arm64 interpreter.")


def verify_build_requirements() -> Path:
    problems: list[str] = []
    for distribution, expected in BUILD_REQUIREMENTS.items():
        try:
            installed = metadata.version(distribution)
        except metadata.PackageNotFoundError:
            problems.append(f"{distribution}: missing (expected {expected})")
            continue
        if installed != expected:
            problems.append(
                f"{distribution}: installed {installed}, expected {expected}"
            )
    if problems:
        raise RuntimeError(
            "PyMuPDF source-build requirements are not locked:\n- "
            + "\n- ".join(problems)
        )

    try:
        import pipcl  # noqa: F401
        from clang import cindex

        cindex.Index.create()
    except Exception as exc:
        raise RuntimeError(
            "libclang 18.1.1 is installed but its Python binding cannot load "
            "the bundled native library"
        ) from exc

    venv_bin = Path(sys.executable).absolute().parent
    swig = venv_bin / "swig"
    if not swig.is_file() or not os.access(swig, os.X_OK):
        raise RuntimeError(f"the pinned SWIG executable is missing: {swig}")
    result = subprocess.run(
        [str(swig), "-version"],
        check=True,
        capture_output=True,
        text=True,
    )
    if f"SWIG Version {BUILD_REQUIREMENTS['swig']}" not in result.stdout:
        raise RuntimeError(f"unexpected SWIG executable version:\n{result.stdout}")
    return swig


def source_build_environment(
    mupdf_reference: str,
    swig: Path,
    *,
    base: Mapping[str, str] | None = None,
) -> dict[str, str]:
    environment = dict(os.environ if base is None else base)
    environment.pop("PYMUPDF_SETUP_URL_WHEEL", None)
    environment.pop("PYMUPDF_SETUP_MUPDF_TGZ", None)
    venv_bin = str(Path(sys.executable).absolute().parent)
    inherited_path = environment.get("PATH", "")
    environment.update(
        {
            "ARCHFLAGS": "-arch arm64",
            "PATH": f"{venv_bin}{os.pathsep}{inherited_path}",
            "PIP_NO_INDEX": "1",
            "PYMUPDF_SETUP_MUPDF_BUILD": mupdf_reference,
            "PYMUPDF_SETUP_MUPDF_BUILD_TYPE": "release",
            "PYMUPDF_SETUP_MUPDF_CLEAN": "1",
            "PYMUPDF_SETUP_MUPDF_REBUILD": "1",
            "PYMUPDF_SETUP_SWIG": str(swig.resolve()),
        }
    )
    return environment


def install_from_verified_sources(
    python: Path,
    pymupdf_archive: Path,
    mupdf_archive: Path,
    swig: Path,
    *,
    pymupdf_artifact: SourceArtifact = PYMUPDF_SOURCE,
    mupdf_artifact: SourceArtifact = MUPDF_SOURCE,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> None:
    with tempfile.TemporaryDirectory(prefix="Rastrio-PyMuPDF-build-") as temporary:
        work = Path(temporary)
        pymupdf_root = extract_verified_source(
            pymupdf_archive, pymupdf_artifact, work / "pymupdf"
        )
        mupdf_root = extract_verified_source(
            mupdf_archive, mupdf_artifact, work / "mupdf"
        )
        verify_source_versions(pymupdf_root, mupdf_root)
        mupdf_reference = os.path.relpath(mupdf_root, start=pymupdf_root)
        if mupdf_reference != MUPDF_BUILD_REFERENCE:
            raise RuntimeError(
                "unexpected relative MuPDF build location: "
                f"{mupdf_reference!r}"
            )
        environment = source_build_environment(mupdf_reference, swig)
        runner(
            [
                str(python),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--force-reinstall",
                "--no-build-isolation",
                "--no-cache-dir",
                "--no-deps",
                str(pymupdf_root),
            ],
            check=True,
            env=environment,
        )


def verify_installed_runtime(python: Path) -> None:
    code = f"""
import platform
import pymupdf
import sys

expected = {EXPECTED_RUNTIME!r}
expected_location = {MUPDF_BUILD_REFERENCE!r}
if sys.version_info[:2] != (3, 14) or platform.machine() != "arm64":
    raise SystemExit("PyMuPDF was installed into an unsupported interpreter")
if pymupdf.version[:2] != expected:
    raise SystemExit(
        f"Unexpected PyMuPDF/MuPDF runtime: {{pymupdf.version!r}}; expected {{expected!r}}"
    )
if pymupdf.mupdf_location != expected_location:
    raise SystemExit(
        "Unexpected PyMuPDF build provenance: "
        f"{{pymupdf.mupdf_location!r}}; expected {{expected_location!r}}"
    )
print(f"PyMuPDF/MuPDF source build: {{pymupdf.version[0]}}/{{pymupdf.version[1]}}")
"""
    subprocess.run([str(python), "-c", code], check=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    root = Path(__file__).resolve().parent.parent
    default_cache = Path(
        os.environ.get(
            "RASTRIO_SOURCE_CACHE",
            root / ".pip-cache" / "source-archives",
        )
    )
    parser = argparse.ArgumentParser(
        description=(
            "Build PyMuPDF 1.28.0 locally against verified MuPDF 1.28.0 source."
        )
    )
    parser.add_argument(
        "--cache-directory",
        type=Path,
        default=default_cache,
        help="directory containing or receiving the two verified source archives",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="require both verified source archives to exist in the cache",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    verify_supported_host()
    swig = verify_build_requirements()
    cache = args.cache_directory.expanduser().absolute()
    sources = {
        artifact.component: download_artifact(
            artifact,
            cache / artifact.filename,
            offline=args.offline,
        )
        for artifact in SOURCE_ARTIFACTS
    }
    install_from_verified_sources(
        Path(sys.executable),
        sources[PYMUPDF_SOURCE.component],
        sources[MUPDF_SOURCE.component],
        swig,
    )
    verify_installed_runtime(Path(sys.executable))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
