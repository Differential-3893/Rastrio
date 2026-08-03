#!/usr/bin/env python3
"""Build and install the release PDF engine from verified upstream sources."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass
import hashlib
from importlib import metadata
import os
from pathlib import Path, PurePosixPath
import platform
import re
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
from typing import Protocol
from urllib.parse import urlsplit
import urllib.request
import zipfile


PYMUPDF_VERSION = "1.28.0"
MUPDF_VERSION = "1.28.0"
EXPECTED_RUNTIME = (PYMUPDF_VERSION, MUPDF_VERSION)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
BUILD_REQUIREMENTS = {
    "libclang": "18.1.1",
    "pipcl": "12",
    "swig": "4.4.1",
}
DOWNLOAD_CHUNK_SIZE = 1024 * 1024
EXPECTED_PYTHON = (3, 14)
WINDOWS_MACHINES = frozenset({"amd64", "x86_64"})
PYMUPDF_WHEEL_PATTERN = re.compile(
    r"^pymupdf-1\.28\.0"
    r"(?:-[0-9][0-9A-Za-z_.]*)?"
    r"-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-(?P<platform>[A-Za-z0-9_.]+)\.whl$",
    re.IGNORECASE,
)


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


@dataclass(frozen=True)
class ExactSourcePatch:
    component: str
    relative_path: PurePosixPath
    patch_filename: str
    patch_sha256: str
    original_sha256: str
    patched_sha256: str
    before: bytes
    after: bytes
    additional_replacements: tuple[tuple[bytes, bytes], ...] = ()

    @property
    def replacements(self) -> tuple[tuple[bytes, bytes], ...]:
        return ((self.before, self.after), *self.additional_replacements)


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
        "scripts/wrap/__main__.py",
    ),
)
SOURCE_ARTIFACTS = (PYMUPDF_SOURCE, MUPDF_SOURCE)
MUPDF_BUILD_REFERENCE = f"../../mupdf/{MUPDF_SOURCE.archive_root}"
EXPECTED_BUILD_PROVENANCE_LINE = (
    f"mupdf_location = {MUPDF_BUILD_REFERENCE!r}"
)
PYMUPDF_WINDOWS_LIB_DIRECTORY_PATCH = ExactSourcePatch(
    component="PyMuPDF 1.28.0",
    relative_path=PurePosixPath("setup.py"),
    patch_filename="pymupdf-1.28.0-windows-vs-upgrade-lib-path.patch",
    patch_sha256="868c2296f3fcf871bb2e962e5753274742db591db349370aa017a8c8a619910f",
    original_sha256="99302528d6dd4bb62dc79bf463a3ce9166139a10d88cceb1a7c1f238f639dce5",
    patched_sha256="cf5ad2579b614dbd1f4a29185d1726f21188e4222305b2c90764d82892bbbaec",
    before=(
        b"def _windows_lib_directory(mupdf_local, build_type):\n"
        b"    wc = pipcl.wdev.WindowsCpu()\n"
        b"    ret = f'{mupdf_local}/platform/win32/{wc.windows_subdir}'\n"
        b"    if build_type == 'release':\n"
        b"        ret += 'Release/'\n"
        b"    elif build_type == 'debug':\n"
        b"        ret += 'Debug/'\n"
        b"    else:\n"
        b"        assert 0, f'Unrecognised {build_type=}.'\n"
    ),
    after=(
        b"def _windows_lib_directory(mupdf_local, build_type):\n"
        b"    wc = pipcl.wdev.WindowsCpu()\n"
        b"    infix = 'win32-vs-upgrade' if "
        b"os.environ.get('PYMUPDF_SETUP_MUPDF_VS_UPGRADE') == '1' "
        b"else 'win32'\n"
        b"    ret = f'{mupdf_local}/platform/{infix}/{wc.windows_subdir}'\n"
        b"    if build_type == 'release':\n"
        b"        ret += 'Release/'\n"
        b"    elif build_type == 'debug':\n"
        b"        ret += 'Debug/'\n"
        b"    else:\n"
        b"        assert 0, f'Unrecognised {build_type=}.'\n"
    ),
    additional_replacements=(
        (
            b"    p = pipcl.Package(\n"
            b"            name,\n"
            b"            version,\n"
            b"            summary = summary,\n"
            b"            description = readme,\n"
            b"            description_content_type = 'text/markdown',\n",
            b"    p = pipcl.Package(\n"
            b"            name,\n"
            b"            version,\n"
            b"            root = os.path.realpath(g_root),\n"
            b"            summary = summary,\n"
            b"            description = readme,\n"
            b"            description_content_type = 'text/markdown',\n",
        ),
    ),
)
MUPDF_WINDOWS_LINK_DIRECTORY_PATCH = ExactSourcePatch(
    component="MuPDF 1.28.0",
    relative_path=PurePosixPath("scripts/wrap/__main__.py"),
    patch_filename="mupdf-1.28.0-windows-vs-upgrade-link-path.patch",
    patch_sha256="e3fc34f2dd3189e4b97e5775006e012ac277711153830a6e607033a32f0a007c",
    original_sha256="e7c088b4a3a39619740b2bef6aba58de1f3f73b3df53fd33817b4d65ff008858",
    patched_sha256="7c89305469a5bee4c0526a41f8a19aa941832bde1212a47d8fb8f0aa7ea2bb20",
    before=(
        b"                    libdir = "
        b"f'{build_dirs.dir_mupdf}/platform/win32/'\n"
        b"                    mupdfcpp_lib = "
        b"f'{build_dirs.dir_mupdf}/platform/win32/'\n"
    ),
    after=(
        b"                    win32_infix = _windows_vs_upgrade( "
        b"vs_upgrade, build_dirs, devenv)\n"
        b"                    libdir = "
        b"f'{build_dirs.dir_mupdf}/platform/{win32_infix}/'\n"
        b"                    mupdfcpp_lib = "
        b"f'{build_dirs.dir_mupdf}/platform/{win32_infix}/'\n"
    ),
)
WINDOWS_VS_UPGRADE_PATCHES = (
    PYMUPDF_WINDOWS_LIB_DIRECTORY_PATCH,
    MUPDF_WINDOWS_LINK_DIRECTORY_PATCH,
)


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


def _prepare_exact_source_patch(
    source_root: Path,
    patch: ExactSourcePatch,
    *,
    enforce_file_hashes: bool,
) -> tuple[Path, bytes]:
    relative = patch.relative_path
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(
            f"{patch.component} compatibility patch path is unsafe: {relative}"
        )
    target = source_root.joinpath(*relative.parts)
    if target.is_symlink() or not target.is_file():
        raise ValueError(
            f"{patch.component} compatibility patch target is not a regular file: "
            f"{relative}"
        )

    source = target.read_bytes()
    original_sha256 = hashlib.sha256(source).hexdigest()
    if enforce_file_hashes and original_sha256 != patch.original_sha256:
        raise ValueError(
            f"{patch.component} compatibility patch target has unexpected "
            f"SHA-256: {relative}; expected {patch.original_sha256}, "
            f"found {original_sha256}"
        )
    replacements = patch.replacements
    if len({before for before, _after in replacements}) != len(replacements):
        raise RuntimeError(
            f"{patch.component} compatibility patch has duplicate preimages: "
            f"{relative}"
        )
    for index, (before, after) in enumerate(replacements, start=1):
        if not before or not after or before == after:
            raise RuntimeError(
                f"{patch.component} compatibility patch hunk {index} is invalid: "
                f"{relative}"
            )
        before_count = source.count(before)
        after_count = source.count(after)
        if before_count != 1 or after_count != 0:
            raise ValueError(
                f"{patch.component} compatibility patch preimage mismatch in "
                f"{relative} hunk {index}: expected one original block and no "
                f"patched block, found {before_count} original and "
                f"{after_count} patched"
            )
    updated = source
    for before, after in replacements:
        updated = updated.replace(before, after, 1)
    for index, (before, after) in enumerate(replacements, start=1):
        if updated.count(before) != 0 or updated.count(after) != 1:
            raise RuntimeError(
                f"{patch.component} compatibility patch postcondition failed: "
                f"{relative} hunk {index}"
            )
    patched_sha256 = hashlib.sha256(updated).hexdigest()
    if enforce_file_hashes and patched_sha256 != patch.patched_sha256:
        raise RuntimeError(
            f"{patch.component} compatibility patch produced unexpected "
            f"SHA-256: {relative}; expected {patch.patched_sha256}, "
            f"found {patched_sha256}"
        )
    return target, updated


def _verify_patch_document(
    patch: ExactSourcePatch,
    patch_directory: Path,
) -> None:
    path = patch_directory / patch.patch_filename
    if path.is_symlink() or not path.is_file():
        raise ValueError(
            f"{patch.component} compatibility patch file is missing: {path}"
        )
    digest = sha256_file(path)
    if digest != patch.patch_sha256:
        raise ValueError(
            f"{patch.component} compatibility patch file has unexpected "
            f"SHA-256: {path.name}; expected {patch.patch_sha256}, found {digest}"
        )


def apply_windows_vs_upgrade_compatibility_patches(
    pymupdf_root: Path,
    mupdf_root: Path,
    *,
    enforce_file_hashes: bool = True,
    patch_directory: Path | None = None,
) -> None:
    """Patch two verified 1.28.0 Windows paths, failing on source drift."""
    patches_root = (
        patch_directory.expanduser().absolute()
        if patch_directory is not None
        else PROJECT_ROOT / "patches"
    )
    if patches_root.is_symlink() or not patches_root.is_dir():
        raise ValueError(
            f"compatibility patch directory is not a regular directory: "
            f"{patches_root}"
        )
    roots = {
        "PyMuPDF 1.28.0": pymupdf_root,
        "MuPDF 1.28.0": mupdf_root,
    }
    for patch in WINDOWS_VS_UPGRADE_PATCHES:
        _verify_patch_document(patch, patches_root)
    prepared = [
        _prepare_exact_source_patch(
            roots[patch.component],
            patch,
            enforce_file_hashes=enforce_file_hashes,
        )
        for patch in WINDOWS_VS_UPGRADE_PATCHES
    ]
    for target, updated in prepared:
        target.write_bytes(updated)
    print(
        "Applied verified Windows VS-upgrade compatibility patches: "
        + ", ".join(
            f"{patch.component}/{patch.relative_path}"
            for patch in WINDOWS_VS_UPGRADE_PATCHES
        )
    )
    if enforce_file_hashes:
        for patch in WINDOWS_VS_UPGRADE_PATCHES:
            print(
                f"  {patch.patch_filename} {patch.patch_sha256}; "
                f"{patch.relative_path} "
                f"{patch.original_sha256} -> {patch.patched_sha256}"
            )


def verify_supported_host() -> str:
    if sys.version_info[:2] != EXPECTED_PYTHON:
        raise RuntimeError("PyMuPDF must be built with Python 3.14.")
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine == "arm64":
        return "macos-arm64"
    if sys.platform == "win32" and machine in WINDOWS_MACHINES:
        return "windows-x64"
    raise RuntimeError(
        "PyMuPDF source builds require macOS arm64 or Windows x64; "
        f"found {sys.platform}/{platform.machine()}."
    )


def scripts_directory() -> Path:
    """Return the platform-correct directory containing pip console scripts."""
    return Path(sysconfig.get_path("scripts")).absolute()


def verify_windows_devenv(
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> Path | None:
    """Locate the Visual Studio Native Desktop toolchain used by PyMuPDF."""
    if sys.platform != "win32":
        return None

    configured = os.environ.get("PYMUPDF_SETUP_DEVENV")
    if configured:
        path = Path(configured).expanduser().absolute()
        if not path.is_file():
            raise RuntimeError(
                f"PYMUPDF_SETUP_DEVENV does not name a file: {path}"
            )
        return path

    program_files_x86 = os.environ.get("ProgramFiles(x86)")
    if not program_files_x86:
        raise RuntimeError("ProgramFiles(x86) is unavailable; cannot locate Visual Studio.")
    vswhere = (
        Path(program_files_x86)
        / "Microsoft Visual Studio"
        / "Installer"
        / "vswhere.exe"
    )
    if not vswhere.is_file():
        raise RuntimeError(f"Visual Studio locator is missing: {vswhere}")
    result = runner(
        [
            str(vswhere),
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Workload.NativeDesktop",
            "-find",
            r"Common7\IDE\devenv.com",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            "vswhere failed while locating Visual Studio:\n"
            f"{result.stdout}{result.stderr}"
        )
    candidates = [
        Path(line.strip()).absolute()
        for line in result.stdout.splitlines()
        if line.strip()
    ]
    if len(candidates) != 1 or not candidates[0].is_file():
        raise RuntimeError(
            "Exactly one Visual Studio Native Desktop devenv.com is required; "
            f"found {[str(path) for path in candidates]}."
        )
    return candidates[0]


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

    executable_names = ("swig.exe", "swig") if sys.platform == "win32" else ("swig",)
    candidates = [scripts_directory() / name for name in executable_names]
    swig = next(
        (
            candidate
            for candidate in candidates
            if candidate.is_file() and os.access(candidate, os.X_OK)
        ),
        None,
    )
    if swig is None:
        raise RuntimeError(
            "the pinned SWIG executable is missing: "
            + ", ".join(str(candidate) for candidate in candidates)
        )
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
    devenv: Path | None = None,
    find_links: Path | None = None,
) -> dict[str, str]:
    environment = dict(os.environ if base is None else base)
    environment.pop("PYMUPDF_SETUP_URL_WHEEL", None)
    environment.pop("PYMUPDF_SETUP_MUPDF_TGZ", None)
    environment.pop("PIP_FIND_LINKS", None)
    if sys.platform != "darwin":
        environment.pop("ARCHFLAGS", None)
    venv_bin = str(scripts_directory())
    inherited_path = environment.get("PATH", "")
    environment.update(
        {
            "PATH": f"{venv_bin}{os.pathsep}{inherited_path}",
            "PIP_CONFIG_FILE": os.devnull,
            "PIP_NO_INDEX": "1",
            "PYMUPDF_SETUP_MUPDF_BUILD": mupdf_reference,
            "PYMUPDF_SETUP_MUPDF_BUILD_TYPE": "release",
            "PYMUPDF_SETUP_MUPDF_CLEAN": "1",
            "PYMUPDF_SETUP_MUPDF_REBUILD": "1",
            "PYMUPDF_SETUP_SWIG": str(swig.resolve()),
        }
    )
    if sys.platform == "darwin":
        environment["ARCHFLAGS"] = "-arch arm64"
    if sys.platform == "win32":
        environment["PYMUPDF_SETUP_MUPDF_VS_UPGRADE"] = "1"
    if devenv is not None:
        environment["PYMUPDF_SETUP_DEVENV"] = str(devenv.resolve())
    if find_links is not None:
        environment["PIP_FIND_LINKS"] = (
            find_links.expanduser().absolute().as_uri()
        )
    return environment


@contextmanager
def extracted_verified_sources(
    pymupdf_archive: Path,
    mupdf_archive: Path,
    *,
    pymupdf_artifact: SourceArtifact = PYMUPDF_SOURCE,
    mupdf_artifact: SourceArtifact = MUPDF_SOURCE,
    windows_vs_upgrade: bool = False,
) -> Iterator[tuple[Path, str]]:
    with tempfile.TemporaryDirectory(prefix="Rastrio-PyMuPDF-build-") as temporary:
        work = Path(temporary)
        pymupdf_root = extract_verified_source(
            pymupdf_archive, pymupdf_artifact, work / "pymupdf"
        )
        mupdf_root = extract_verified_source(
            mupdf_archive, mupdf_artifact, work / "mupdf"
        )
        verify_source_versions(pymupdf_root, mupdf_root)
        mupdf_reference = Path(
            os.path.relpath(mupdf_root, start=pymupdf_root)
        ).as_posix()
        if mupdf_reference != MUPDF_BUILD_REFERENCE:
            raise RuntimeError(
                "unexpected relative MuPDF build location: "
                f"{mupdf_reference!r}"
            )
        if windows_vs_upgrade:
            apply_windows_vs_upgrade_compatibility_patches(
                pymupdf_root,
                mupdf_root,
                enforce_file_hashes=(
                    pymupdf_artifact == PYMUPDF_SOURCE
                    and mupdf_artifact == MUPDF_SOURCE
                ),
            )
        yield pymupdf_root, mupdf_reference


def install_from_verified_sources(
    python: Path,
    pymupdf_archive: Path,
    mupdf_archive: Path,
    swig: Path,
    *,
    pymupdf_artifact: SourceArtifact = PYMUPDF_SOURCE,
    mupdf_artifact: SourceArtifact = MUPDF_SOURCE,
    devenv: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> None:
    with extracted_verified_sources(
        pymupdf_archive,
        mupdf_archive,
        pymupdf_artifact=pymupdf_artifact,
        mupdf_artifact=mupdf_artifact,
        windows_vs_upgrade=sys.platform == "win32",
    ) as (pymupdf_root, mupdf_reference):
        environment = source_build_environment(
            mupdf_reference,
            swig,
            devenv=devenv,
        )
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


def _pymupdf_wheels(directory: Path) -> list[Path]:
    return sorted(
        (
            path
            for path in directory.iterdir()
            if path.is_file()
            and path.suffix.casefold() == ".whl"
            and path.name.casefold().startswith("pymupdf-")
        ),
        key=lambda path: path.name.casefold(),
    )


def _metadata_value(document: str, field: str) -> str | None:
    prefix = f"{field}:".casefold()
    for line in document.splitlines():
        if line.casefold().startswith(prefix):
            return line.split(":", 1)[1].strip()
    return None


def _safe_unique_wheel_members(archive: zipfile.ZipFile) -> dict[str, str]:
    """Return case-insensitive members after rejecting unsafe/ambiguous paths."""
    members: dict[str, str] = {}
    for info in archive.infolist():
        name = info.filename
        member = name[:-1] if name.endswith("/") else name
        parts = member.split("/")
        if (
            not member
            or name.startswith("/")
            or "\\" in name
            or "\x00" in name
            or any(part in {"", ".", ".."} for part in parts)
            or re.fullmatch(r"[A-Za-z]:.*", parts[0]) is not None
        ):
            raise ValueError(f"PyMuPDF wheel has an unsafe member path: {name!r}")
        key = member.casefold()
        if key in members:
            raise ValueError(
                "PyMuPDF wheel has duplicate or case-colliding members: "
                f"{members[key]!r}, {name!r}"
            )
        members[key] = name
    return members


def verify_built_wheel(path: Path, *, host: str) -> str:
    """Validate the custom wheel's identity, platform, contents, and checksum."""
    if host not in {"windows-x64", "macos-arm64"}:
        raise ValueError(f"unsupported wheel host: {host}")
    match = PYMUPDF_WHEEL_PATTERN.fullmatch(path.name)
    if match is None:
        raise ValueError(f"unexpected PyMuPDF wheel filename: {path.name}")
    platform_tags = set(match.group("platform").casefold().split("."))
    if host == "windows-x64" and platform_tags != {"win_amd64"}:
        raise ValueError(f"PyMuPDF wheel is not Windows x64: {path.name}")
    if host == "macos-arm64" and not all(
        tag.startswith("macosx_") and tag.endswith("_arm64")
        for tag in platform_tags
    ):
        raise ValueError(f"PyMuPDF wheel is not macOS arm64: {path.name}")

    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError(f"PyMuPDF wheel is invalid: {path}") from exc
    with archive:
        corrupt_member = archive.testzip()
        if corrupt_member is not None:
            raise ValueError(
                f"PyMuPDF wheel contains a corrupt member: {corrupt_member}"
            )
        members = _safe_unique_wheel_members(archive)
        names = tuple(members.values())
        metadata_names = [
            name
            for name in names
            if tuple(
                part.casefold()
                for part in PurePosixPath(name).parts[-2:]
            )
            == (
                f"pymupdf-{PYMUPDF_VERSION}.dist-info".casefold(),
                "metadata",
            )
        ]
        if len(metadata_names) != 1:
            raise ValueError("PyMuPDF wheel has missing or ambiguous METADATA")
        document = archive.read(metadata_names[0]).decode("utf-8")
        metadata_name = _metadata_value(document, "Name")
        if metadata_name is None or metadata_name.casefold() != "pymupdf":
            raise ValueError("PyMuPDF wheel METADATA has an unexpected Name")
        if _metadata_value(document, "Version") != PYMUPDF_VERSION:
            raise ValueError("PyMuPDF wheel METADATA has an unexpected Version")
        build_info_names = [
            name for name in names if name == "pymupdf/_build.py"
        ]
        if len(build_info_names) != 1:
            raise ValueError(
                "PyMuPDF wheel has missing or ambiguous pymupdf/_build.py"
            )
        try:
            build_info = archive.read(build_info_names[0]).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(
                "PyMuPDF wheel has non-UTF-8 pymupdf/_build.py"
            ) from exc
        provenance_lines = [
            line
            for line in build_info.splitlines()
            if re.match(r"^\s*mupdf_location\s*=", line)
        ]
        if provenance_lines != [EXPECTED_BUILD_PROVENANCE_LINE]:
            raise ValueError(
                "PyMuPDF wheel does not record the exact verified MuPDF "
                f"source location: {EXPECTED_BUILD_PROVENANCE_LINE}"
            )
        required_native_members = (
            ("pymupdf/_mupdf.pyd", "pymupdf/mupdfcpp64.dll")
            if host == "windows-x64"
            else (
                "pymupdf/_mupdf.so",
                "pymupdf/libmupdfcpp.so",
                "pymupdf/libmupdf.dylib",
            )
        )
        missing_native_members = [
            name
            for name in required_native_members
            if name.casefold() not in members
        ]
        if missing_native_members:
            raise ValueError(
                f"PyMuPDF wheel is missing required {host} native members: "
                f"{missing_native_members}"
            )
    return sha256_file(path)


def build_wheel_from_verified_sources(
    python: Path,
    pymupdf_archive: Path,
    mupdf_archive: Path,
    swig: Path,
    wheel_directory: Path,
    *,
    host: str,
    pymupdf_artifact: SourceArtifact = PYMUPDF_SOURCE,
    mupdf_artifact: SourceArtifact = MUPDF_SOURCE,
    devenv: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> Path:
    wheel_directory = wheel_directory.expanduser().absolute()
    if wheel_directory.exists() and (
        wheel_directory.is_symlink() or not wheel_directory.is_dir()
    ):
        raise ValueError(
            f"wheel destination must be a regular directory: {wheel_directory}"
        )
    wheel_directory.mkdir(parents=True, exist_ok=True)
    existing = _pymupdf_wheels(wheel_directory)
    if existing:
        raise ValueError(
            "wheel destination already contains PyMuPDF wheels: "
            f"{[path.name for path in existing]}"
        )

    with extracted_verified_sources(
        pymupdf_archive,
        mupdf_archive,
        pymupdf_artifact=pymupdf_artifact,
        mupdf_artifact=mupdf_artifact,
        windows_vs_upgrade=host == "windows-x64",
    ) as (pymupdf_root, mupdf_reference):
        environment = source_build_environment(
            mupdf_reference,
            swig,
            devenv=devenv,
            find_links=wheel_directory,
        )
        environment.setdefault("PYTHONHASHSEED", "0")
        environment.setdefault("SOURCE_DATE_EPOCH", "315532800")
        runner(
            [
                str(python),
                "-m",
                "pip",
                "wheel",
                "--disable-pip-version-check",
                "--no-build-isolation",
                "--no-cache-dir",
                "--no-deps",
                "--wheel-dir",
                str(wheel_directory),
                str(pymupdf_root),
            ],
            check=True,
            env=environment,
        )

    built = _pymupdf_wheels(wheel_directory)
    if len(built) != 1:
        raise RuntimeError(
            "PyMuPDF source build must produce exactly one wheel; "
            f"found {[path.name for path in built]}"
        )
    digest = verify_built_wheel(built[0], host=host)
    print(f"Verified source-built wheel: {built[0]}")
    print(f"SHA-256: {digest}")
    return built[0]


def verify_installed_runtime(python: Path) -> None:
    code = f"""
import platform
import pymupdf
import sys

expected = {EXPECTED_RUNTIME!r}
expected_location = {MUPDF_BUILD_REFERENCE!r}
if sys.version_info[:2] != {EXPECTED_PYTHON!r}:
    raise SystemExit("PyMuPDF was installed into an unsupported interpreter")
machine = platform.machine().lower()
supported_host = (
    (sys.platform == "darwin" and machine == "arm64")
    or (
        sys.platform == "win32"
        and machine in {tuple(sorted(WINDOWS_MACHINES))!r}
    )
)
if not supported_host:
    raise SystemExit("PyMuPDF was installed into an unsupported host")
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
    parser.add_argument(
        "--wheel-directory",
        type=Path,
        help=(
            "build one verified PyMuPDF wheel into this directory instead of "
            "installing PyMuPDF"
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    host = verify_supported_host()
    swig = verify_build_requirements()
    devenv = verify_windows_devenv()
    cache = args.cache_directory.expanduser().absolute()
    sources = {
        artifact.component: download_artifact(
            artifact,
            cache / artifact.filename,
            offline=args.offline,
        )
        for artifact in SOURCE_ARTIFACTS
    }
    if args.wheel_directory is not None:
        build_wheel_from_verified_sources(
            Path(sys.executable),
            sources[PYMUPDF_SOURCE.component],
            sources[MUPDF_SOURCE.component],
            swig,
            args.wheel_directory,
            host=host,
            devenv=devenv,
        )
    else:
        install_from_verified_sources(
            Path(sys.executable),
            sources[PYMUPDF_SOURCE.component],
            sources[MUPDF_SOURCE.component],
            swig,
            devenv=devenv,
        )
        verify_installed_runtime(Path(sys.executable))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
