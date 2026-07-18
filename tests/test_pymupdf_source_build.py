from __future__ import annotations

from dataclasses import replace
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
import tarfile

import pytest

from scripts import install_pymupdf_from_source as source_build


def make_archive(
    path: Path,
    artifact: source_build.SourceArtifact,
    members: dict[str, bytes],
) -> bytes:
    with tarfile.open(path, "w:gz") as archive:
        root = tarfile.TarInfo(f"{artifact.archive_root}/")
        root.type = tarfile.DIRTYPE
        root.mode = 0o755
        archive.addfile(root)
        for relative, payload in members.items():
            member = tarfile.TarInfo(f"{artifact.archive_root}/{relative}")
            member.mode = 0o644
            member.size = len(payload)
            archive.addfile(member, BytesIO(payload))
    return path.read_bytes()


def fixture_artifact(
    path: Path,
    artifact: source_build.SourceArtifact,
    members: dict[str, bytes],
) -> source_build.SourceArtifact:
    payload = make_archive(path, artifact, members)
    return replace(
        artifact,
        size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
        required_members=tuple(members),
    )


def test_source_pins_are_exact_and_never_reference_a_wheel() -> None:
    assert source_build.EXPECTED_RUNTIME == ("1.28.0", "1.28.0")
    assert source_build.MUPDF_BUILD_REFERENCE == (
        "../../mupdf/mupdf-1.28.0-source"
    )
    assert source_build.BUILD_REQUIREMENTS == {
        "libclang": "18.1.1",
        "pipcl": "12",
        "swig": "4.4.1",
    }
    assert {
        artifact.filename: (artifact.size, artifact.sha256)
        for artifact in source_build.SOURCE_ARTIFACTS
    } == {
        "pymupdf-1.28.0.tar.gz": (
            87_637_751,
            "e53f3567403a92da15caa9e7ae0164327fff48817e9f40175367fb9de524258d",
        ),
        "mupdf-1.28.0-source.tar.gz": (
            68_923_736,
            "21c7f064903154f1c3a7458bee81f130fc36f9b5147ea13328f9980e02d2dea2",
        ),
    }
    assert all(
        artifact.url.startswith("https://")
        and not artifact.filename.endswith(".whl")
        for artifact in source_build.SOURCE_ARTIFACTS
    )


def test_offline_cache_requires_the_exact_source_bytes(tmp_path: Path) -> None:
    artifact = replace(
        source_build.PYMUPDF_SOURCE,
        size=7,
        sha256=hashlib.sha256(b"source\n").hexdigest(),
    )
    destination = tmp_path / artifact.filename
    destination.write_bytes(b"source\n")
    assert source_build.download_artifact(
        artifact, destination, offline=True
    ) == destination

    destination.write_bytes(b"wheel!!")
    with pytest.raises(ValueError, match="wrong SHA-256"):
        source_build.download_artifact(artifact, destination, offline=True)


def test_source_versions_are_read_from_both_upstream_trees(tmp_path: Path) -> None:
    pymupdf_root = tmp_path / "pymupdf"
    mupdf_root = tmp_path / "mupdf"
    pymupdf_root.mkdir()
    version_directory = mupdf_root / "include" / "mupdf" / "fitz"
    version_directory.mkdir(parents=True)
    (pymupdf_root / "setup.py").write_text(
        "version_p = '1.28.0'\nversion_mupdf = '1.28.0'\n",
        encoding="utf-8",
    )
    (version_directory / "version.h").write_text(
        "#define FZ_VERSION_MAJOR 1\n"
        "#define FZ_VERSION_MINOR 28\n"
        "#define FZ_VERSION_PATCH 0\n",
        encoding="utf-8",
    )
    source_build.verify_source_versions(pymupdf_root, mupdf_root)

    (version_directory / "version.h").write_text(
        "#define FZ_VERSION_MAJOR 1\n"
        "#define FZ_VERSION_MINOR 29\n"
        "#define FZ_VERSION_PATCH 0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="expected 1.28.0"):
        source_build.verify_source_versions(pymupdf_root, mupdf_root)


def test_install_command_uses_only_extracted_local_sources(tmp_path: Path) -> None:
    pymupdf_members = {
        "COPYING": b"fixture",
        "pyproject.toml": b"[build-system]\n",
        "setup.py": b"version_p = '1.28.0'\nversion_mupdf = '1.28.0'\n",
    }
    mupdf_members = {
        "COPYING": b"fixture",
        "include/mupdf/fitz/version.h": (
            b"#define FZ_VERSION_MAJOR 1\n"
            b"#define FZ_VERSION_MINOR 28\n"
            b"#define FZ_VERSION_PATCH 0\n"
        ),
        "scripts/mupdfwrap.py": b"# fixture\n",
    }
    pymupdf_archive = tmp_path / source_build.PYMUPDF_SOURCE.filename
    mupdf_archive = tmp_path / source_build.MUPDF_SOURCE.filename
    pymupdf_artifact = fixture_artifact(
        pymupdf_archive, source_build.PYMUPDF_SOURCE, pymupdf_members
    )
    mupdf_artifact = fixture_artifact(
        mupdf_archive, source_build.MUPDF_SOURCE, mupdf_members
    )

    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_runner(
        command: list[str],
        *,
        check: bool,
        env: dict[str, str],
    ) -> subprocess.CompletedProcess[str]:
        assert check
        calls.append((command, env))
        return subprocess.CompletedProcess(command, 0)

    source_build.install_from_verified_sources(
        Path("/example/python3.14"),
        pymupdf_archive,
        mupdf_archive,
        Path("/example/venv/bin/swig"),
        pymupdf_artifact=pymupdf_artifact,
        mupdf_artifact=mupdf_artifact,
        runner=fake_runner,
    )

    assert len(calls) == 1
    command, environment = calls[0]
    assert command[:4] == ["/example/python3.14", "-m", "pip", "install"]
    assert "--no-build-isolation" in command
    assert "--no-cache-dir" in command
    assert "--no-deps" in command
    assert not any(argument.endswith(".whl") for argument in command)
    assert environment["PIP_NO_INDEX"] == "1"
    assert environment["ARCHFLAGS"] == "-arch arm64"
    assert environment["PATH"].split(":", 1)[0] == str(
        Path(source_build.sys.executable).absolute().parent
    )
    assert environment["PYMUPDF_SETUP_MUPDF_BUILD"] == (
        "../../mupdf/mupdf-1.28.0-source"
    )
    assert "Rastrio-PyMuPDF-build-" not in environment[
        "PYMUPDF_SETUP_MUPDF_BUILD"
    ]
    assert environment["PYMUPDF_SETUP_SWIG"] == "/example/venv/bin/swig"
    assert "PYMUPDF_SETUP_URL_WHEEL" not in environment


def test_source_builder_is_required_in_the_release_archive() -> None:
    from scripts import publish_release

    assert "scripts/install_pymupdf_from_source.py" in publish_release.SOURCE_REQUIRED_FILES
    assert "tests/test_pymupdf_source_build.py" in publish_release.SOURCE_REQUIRED_FILES
