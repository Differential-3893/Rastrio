from __future__ import annotations

from dataclasses import replace
import hashlib
from io import BytesIO
import ntpath
import os
from pathlib import Path
import subprocess
import tarfile
import zipfile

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
    assert "scripts/wrap/__main__.py" in source_build.MUPDF_SOURCE.required_members


def test_windows_patch_metadata_matches_distributed_patch_files() -> None:
    assert (
        source_build.PROJECT_ROOT / ".gitattributes"
    ).read_text(encoding="utf-8") == "patches/*.patch text eol=lf\n"
    assert {
        (
            patch.component,
            patch.relative_path.as_posix(),
            patch.original_sha256,
            patch.patched_sha256,
        )
        for patch in source_build.WINDOWS_VS_UPGRADE_PATCHES
    } == {
        (
            "PyMuPDF 1.28.0",
            "setup.py",
            "99302528d6dd4bb62dc79bf463a3ce9166139a10d88cceb1a7c1f238f639dce5",
            "cf5ad2579b614dbd1f4a29185d1726f21188e4222305b2c90764d82892bbbaec",
        ),
        (
            "MuPDF 1.28.0",
            "scripts/wrap/__main__.py",
            "e7c088b4a3a39619740b2bef6aba58de1f3f73b3df53fd33817b4d65ff008858",
            "7c89305469a5bee4c0526a41f8a19aa941832bde1212a47d8fb8f0aa7ea2bb20",
        ),
    }
    for patch in source_build.WINDOWS_VS_UPGRADE_PATCHES:
        document = source_build.PROJECT_ROOT / "patches" / patch.patch_filename
        assert document.is_file()
        assert source_build.sha256_file(document) == patch.patch_sha256
        assert all(before != after for before, after in patch.replacements)
        assert _unified_diff_hunks(document.read_bytes()) == patch.replacements


def _unified_diff_hunks(
    document: bytes,
) -> tuple[tuple[bytes, bytes], ...]:
    lines = document.splitlines(keepends=True)
    hunk_starts = [
        index for index, line in enumerate(lines) if line.startswith(b"@@ ")
    ]
    assert hunk_starts
    hunks: list[tuple[bytes, bytes]] = []
    hunk_ends = hunk_starts[1:] + [len(lines)]
    for start, end in zip(hunk_starts, hunk_ends, strict=True):
        before: list[bytes] = []
        after: list[bytes] = []
        for line in lines[start + 1 : end]:
            marker, payload = line[:1], line[1:]
            assert marker in {b" ", b"-", b"+"}
            if marker in {b" ", b"-"}:
                before.append(payload)
            if marker in {b" ", b"+"}:
                after.append(payload)
        hunks.append((b"".join(before), b"".join(after)))
    return tuple(hunks)


def _patch_side(
    patch: source_build.ExactSourcePatch,
    side: int,
) -> bytes:
    return b"".join(replacement[side] for replacement in patch.replacements)


def _write_patch_target(
    root: Path,
    patch: source_build.ExactSourcePatch,
    payload: bytes,
) -> Path:
    target = root.joinpath(*patch.relative_path.parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    return target


def test_windows_patches_are_exact_deterministic_and_not_reentrant(
    tmp_path: Path,
) -> None:
    pymupdf_root = tmp_path / "pymupdf"
    mupdf_root = tmp_path / "mupdf"
    pymupdf_root.mkdir()
    mupdf_root.mkdir()
    roots = {
        "PyMuPDF 1.28.0": pymupdf_root,
        "MuPDF 1.28.0": mupdf_root,
    }
    targets: dict[str, Path] = {}
    for patch in source_build.WINDOWS_VS_UPGRADE_PATCHES:
        targets[patch.component] = _write_patch_target(
            roots[patch.component],
            patch,
            b"prefix\n" + _patch_side(patch, 0) + b"suffix\n",
        )

    source_build.apply_windows_vs_upgrade_compatibility_patches(
        pymupdf_root,
        mupdf_root,
        enforce_file_hashes=False,
    )

    for patch in source_build.WINDOWS_VS_UPGRADE_PATCHES:
        payload = targets[patch.component].read_bytes()
        assert payload == b"prefix\n" + _patch_side(patch, 1) + b"suffix\n"
        for before, after in patch.replacements:
            assert payload.count(before) == 0
            assert payload.count(after) == 1

    with pytest.raises(ValueError, match="preimage mismatch"):
        source_build.apply_windows_vs_upgrade_compatibility_patches(
            pymupdf_root,
            mupdf_root,
            enforce_file_hashes=False,
        )


def test_pymupdf_patch_canonicalizes_pipcl_windows_short_alias_root() -> None:
    build_name = "Rastrio-PyMuPDF-build-lkdraj5f"
    short_root = (
        rf"C:\Users\RUNNER~1\AppData\Local\Temp\{build_name}"
        r"\pymupdf\pymupdf-1.28.0"
    )
    canonical_root = (
        rf"C:\Users\runneradmin\AppData\Local\Temp\{build_name}"
        r"\pymupdf\pymupdf-1.28.0"
    )
    destination = ntpath.join(
        canonical_root,
        "pymupdf",
        "__init__.py",
    )

    assert ntpath.relpath(destination, short_root).replace("\\", "/") == (
        "../../../../../../../runneradmin/AppData/Local/Temp/"
        "Rastrio-PyMuPDF-build-lkdraj5f/pymupdf/pymupdf-1.28.0/"
        "pymupdf/__init__.py"
    )
    assert ntpath.relpath(destination, canonical_root).replace("\\", "/") == (
        "pymupdf/__init__.py"
    )
    assert any(
        b"root = os.path.realpath(g_root)" in after
        for _before, after in (
            source_build.PYMUPDF_WINDOWS_LIB_DIRECTORY_PATCH.replacements
        )
    )


@pytest.mark.parametrize("drift_hunk", (0, 1))
def test_pymupdf_multi_hunk_patch_is_atomic_on_individual_drift(
    tmp_path: Path,
    drift_hunk: int,
) -> None:
    pymupdf_root = tmp_path / "pymupdf"
    mupdf_root = tmp_path / "mupdf"
    pymupdf_root.mkdir()
    mupdf_root.mkdir()
    pymupdf_patch = source_build.PYMUPDF_WINDOWS_LIB_DIRECTORY_PATCH
    pymupdf_payload = _patch_side(pymupdf_patch, 0)
    before, _after = pymupdf_patch.replacements[drift_hunk]
    pymupdf_payload = pymupdf_payload.replace(
        before,
        b"# individual hunk drift\n",
        1,
    )
    pymupdf_target = _write_patch_target(
        pymupdf_root,
        pymupdf_patch,
        pymupdf_payload,
    )
    mupdf_patch = source_build.MUPDF_WINDOWS_LINK_DIRECTORY_PATCH
    mupdf_payload = _patch_side(mupdf_patch, 0)
    mupdf_target = _write_patch_target(
        mupdf_root,
        mupdf_patch,
        mupdf_payload,
    )

    with pytest.raises(ValueError, match=rf"hunk {drift_hunk + 1}"):
        source_build.apply_windows_vs_upgrade_compatibility_patches(
            pymupdf_root,
            mupdf_root,
            enforce_file_hashes=False,
        )

    assert pymupdf_target.read_bytes() == pymupdf_payload
    assert mupdf_target.read_bytes() == mupdf_payload


@pytest.mark.parametrize("bad_component", ("PyMuPDF 1.28.0", "MuPDF 1.28.0"))
@pytest.mark.parametrize("mutation", ("missing", "duplicate"))
def test_windows_patches_fail_before_writing_on_source_drift(
    tmp_path: Path,
    bad_component: str,
    mutation: str,
) -> None:
    pymupdf_root = tmp_path / "pymupdf"
    mupdf_root = tmp_path / "mupdf"
    pymupdf_root.mkdir()
    mupdf_root.mkdir()
    roots = {
        "PyMuPDF 1.28.0": pymupdf_root,
        "MuPDF 1.28.0": mupdf_root,
    }
    originals: dict[Path, bytes] = {}
    for patch in source_build.WINDOWS_VS_UPGRADE_PATCHES:
        payload = _patch_side(patch, 0)
        if patch.component == bad_component:
            payload = b"# source drift\n" if mutation == "missing" else payload * 2
        target = _write_patch_target(roots[patch.component], patch, payload)
        originals[target] = payload

    with pytest.raises(ValueError, match="preimage mismatch"):
        source_build.apply_windows_vs_upgrade_compatibility_patches(
            pymupdf_root,
            mupdf_root,
            enforce_file_hashes=False,
        )

    assert all(path.read_bytes() == payload for path, payload in originals.items())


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


def test_install_command_uses_only_extracted_local_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "PIP_FIND_LINKS",
        "https://example.invalid/must-not-reach-the-source-install",
    )
    pymupdf_members = {
        "COPYING": b"fixture",
        "pyproject.toml": b"[build-system]\n",
        "setup.py": (
            b"version_p = '1.28.0'\nversion_mupdf = '1.28.0'\n"
            + _patch_side(source_build.PYMUPDF_WINDOWS_LIB_DIRECTORY_PATCH, 0)
        ),
    }
    mupdf_members = {
        "COPYING": b"fixture",
        "include/mupdf/fitz/version.h": (
            b"#define FZ_VERSION_MAJOR 1\n"
            b"#define FZ_VERSION_MINOR 28\n"
            b"#define FZ_VERSION_PATCH 0\n"
        ),
        "scripts/mupdfwrap.py": b"# fixture\n",
        "scripts/wrap/__main__.py": (
            _patch_side(source_build.MUPDF_WINDOWS_LINK_DIRECTORY_PATCH, 0)
        ),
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

    python = tmp_path / "python3.14"
    swig = tmp_path / "swig"
    source_build.install_from_verified_sources(
        python,
        pymupdf_archive,
        mupdf_archive,
        swig,
        pymupdf_artifact=pymupdf_artifact,
        mupdf_artifact=mupdf_artifact,
        runner=fake_runner,
    )

    assert len(calls) == 1
    command, environment = calls[0]
    assert command[:4] == [str(python), "-m", "pip", "install"]
    assert "--no-build-isolation" in command
    assert "--no-cache-dir" in command
    assert "--no-deps" in command
    assert not any(argument.endswith(".whl") for argument in command)
    assert environment["PIP_CONFIG_FILE"] == os.devnull
    assert environment["PIP_NO_INDEX"] == "1"
    assert "PIP_FIND_LINKS" not in environment
    if source_build.sys.platform == "darwin":
        assert environment["ARCHFLAGS"] == "-arch arm64"
    else:
        assert "ARCHFLAGS" not in environment
    assert environment["PATH"].split(os.pathsep, 1)[0] == str(
        source_build.scripts_directory()
    )
    assert environment["PYMUPDF_SETUP_MUPDF_BUILD"] == (
        "../../mupdf/mupdf-1.28.0-source"
    )
    assert "Rastrio-PyMuPDF-build-" not in environment[
        "PYMUPDF_SETUP_MUPDF_BUILD"
    ]
    assert environment["PYMUPDF_SETUP_SWIG"] == str(swig.resolve())
    assert "PYMUPDF_SETUP_URL_WHEEL" not in environment


def test_windows_source_build_environment_uses_devenv_without_archflags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(source_build.sys, "platform", "win32")
    swig = tmp_path / "Scripts" / "swig.exe"
    devenv = tmp_path / "Visual Studio" / "devenv.com"
    wheelhouse = tmp_path / "wheelhouse"
    monkeypatch.setattr(
        source_build,
        "scripts_directory",
        lambda: tmp_path / "Scripts",
    )
    environment = source_build.source_build_environment(
        source_build.MUPDF_BUILD_REFERENCE,
        swig,
        base={
            "PATH": "inherited",
            "ARCHFLAGS": "wrong",
            "PIP_FIND_LINKS": "https://example.invalid/untrusted",
        },
        devenv=devenv,
        find_links=wheelhouse,
    )

    assert "ARCHFLAGS" not in environment
    assert environment["PIP_CONFIG_FILE"] == os.devnull
    assert environment["PIP_NO_INDEX"] == "1"
    assert environment["PIP_FIND_LINKS"] == wheelhouse.absolute().as_uri()
    assert environment["PYMUPDF_SETUP_DEVENV"] == str(devenv.resolve())
    assert environment["PYMUPDF_SETUP_MUPDF_BUILD"] == (
        "../../mupdf/mupdf-1.28.0-source"
    )
    assert environment["PYMUPDF_SETUP_MUPDF_VS_UPGRADE"] == "1"
    assert environment["PYMUPDF_SETUP_SWIG"] == str(swig.resolve())


def test_windows_devenv_is_located_with_vswhere(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program_files = tmp_path / "Program Files (x86)"
    vswhere = (
        program_files
        / "Microsoft Visual Studio"
        / "Installer"
        / "vswhere.exe"
    )
    vswhere.parent.mkdir(parents=True)
    vswhere.write_bytes(b"fixture")
    devenv = tmp_path / "Visual Studio" / "Common7" / "IDE" / "devenv.com"
    devenv.parent.mkdir(parents=True)
    devenv.write_bytes(b"fixture")
    calls: list[list[str]] = []

    def fake_runner(
        command: list[str],
        **_kwargs,
    ) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(
            command,
            0,
            stdout=f"{devenv}\n",
            stderr="",
        )

    monkeypatch.setattr(source_build.sys, "platform", "win32")
    monkeypatch.delenv("PYMUPDF_SETUP_DEVENV", raising=False)
    monkeypatch.setenv("ProgramFiles(x86)", str(program_files))
    assert source_build.verify_windows_devenv(runner=fake_runner) == devenv.absolute()
    assert calls[0][0] == str(vswhere)
    assert "Microsoft.VisualStudio.Workload.NativeDesktop" in calls[0]


def test_verified_windows_wheel_build_uses_only_local_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "PIP_FIND_LINKS",
        "https://example.invalid/must-not-reach-the-nested-build",
    )
    pymupdf_members = {
        "COPYING": b"fixture",
        "pyproject.toml": b"[build-system]\n",
        "setup.py": (
            b"version_p = '1.28.0'\nversion_mupdf = '1.28.0'\n"
            + _patch_side(source_build.PYMUPDF_WINDOWS_LIB_DIRECTORY_PATCH, 0)
        ),
    }
    mupdf_members = {
        "COPYING": b"fixture",
        "include/mupdf/fitz/version.h": (
            b"#define FZ_VERSION_MAJOR 1\n"
            b"#define FZ_VERSION_MINOR 28\n"
            b"#define FZ_VERSION_PATCH 0\n"
        ),
        "scripts/mupdfwrap.py": b"# fixture\n",
        "scripts/wrap/__main__.py": (
            _patch_side(source_build.MUPDF_WINDOWS_LINK_DIRECTORY_PATCH, 0)
        ),
    }
    pymupdf_archive = tmp_path / source_build.PYMUPDF_SOURCE.filename
    mupdf_archive = tmp_path / source_build.MUPDF_SOURCE.filename
    pymupdf_artifact = fixture_artifact(
        pymupdf_archive, source_build.PYMUPDF_SOURCE, pymupdf_members
    )
    mupdf_artifact = fixture_artifact(
        mupdf_archive, source_build.MUPDF_SOURCE, mupdf_members
    )
    wheelhouse = tmp_path / "wheelhouse"
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_runner(
        command: list[str],
        *,
        check: bool,
        env: dict[str, str],
    ) -> subprocess.CompletedProcess[str]:
        assert check
        calls.append((command, env))
        pymupdf_root = Path(command[-1])
        setup_source = (pymupdf_root / "setup.py").read_bytes()
        assert all(
            after in setup_source
            for _before, after in (
                source_build.PYMUPDF_WINDOWS_LIB_DIRECTORY_PATCH.replacements
            )
        )
        mupdf_root = (
            pymupdf_root / source_build.MUPDF_BUILD_REFERENCE
        ).resolve()
        mupdf_source = (
            mupdf_root
            / source_build.MUPDF_WINDOWS_LINK_DIRECTORY_PATCH.relative_path
        ).read_bytes()
        assert all(
            after in mupdf_source
            for _before, after in (
                source_build.MUPDF_WINDOWS_LINK_DIRECTORY_PATCH.replacements
            )
        )
        destination = Path(command[command.index("--wheel-dir") + 1])
        destination.mkdir(parents=True, exist_ok=True)
        wheel = destination / "PyMuPDF-1.28.0-cp310-abi3-win_amd64.whl"
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr("pymupdf/_mupdf.pyd", b"native fixture")
            archive.writestr("pymupdf/mupdfcpp64.dll", b"MuPDF fixture")
            archive.writestr(
                "pymupdf/_build.py",
                "mupdf_location = '../../mupdf/mupdf-1.28.0-source'\n",
            )
            archive.writestr(
                "PyMuPDF-1.28.0.dist-info/METADATA",
                "Metadata-Version: 2.1\nName: pymupdf\nVersion: 1.28.0\n",
            )
        return subprocess.CompletedProcess(command, 0)

    wheel = source_build.build_wheel_from_verified_sources(
        tmp_path / "python3.14",
        pymupdf_archive,
        mupdf_archive,
        tmp_path / "swig.exe",
        wheelhouse,
        host="windows-x64",
        pymupdf_artifact=pymupdf_artifact,
        mupdf_artifact=mupdf_artifact,
        runner=fake_runner,
    )

    assert wheel.name == "PyMuPDF-1.28.0-cp310-abi3-win_amd64.whl"
    command, environment = calls[0]
    assert command[2:4] == ["pip", "wheel"]
    assert "--no-build-isolation" in command
    assert "--no-cache-dir" in command
    assert "--no-deps" in command
    assert environment["PIP_CONFIG_FILE"] == os.devnull
    assert environment["PIP_NO_INDEX"] == "1"
    assert environment["PIP_FIND_LINKS"] == wheelhouse.absolute().as_uri()
    assert environment["SOURCE_DATE_EPOCH"] == "315532800"
    assert environment["PYTHONHASHSEED"] == "0"
    assert source_build.verify_built_wheel(
        wheel,
        host="windows-x64",
    ) == hashlib.sha256(wheel.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "build_info",
    (
        None,
        "mupdf_location = 'https://example.invalid/mupdf.tar.gz'\n",
        "mupdf_location='../../mupdf/mupdf-1.28.0-source'\n",
    ),
)
def test_wheel_verifier_rejects_missing_or_inexact_build_provenance(
    tmp_path: Path,
    build_info: str | None,
) -> None:
    wheel = tmp_path / "PyMuPDF-1.28.0-cp310-abi3-win_amd64.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("pymupdf/_mupdf.pyd", b"native fixture")
        if build_info is not None:
            archive.writestr("pymupdf/_build.py", build_info)
        archive.writestr(
            "PyMuPDF-1.28.0.dist-info/METADATA",
            "Metadata-Version: 2.1\nName: PyMuPDF\nVersion: 1.28.0\n",
        )

    with pytest.raises(
        ValueError,
        match="pymupdf/_build.py|exact verified MuPDF source location",
    ):
        source_build.verify_built_wheel(wheel, host="windows-x64")


def test_wheel_verifier_requires_exactly_one_build_provenance_file(
    tmp_path: Path,
) -> None:
    wheel = tmp_path / "PyMuPDF-1.28.0-cp310-abi3-win_amd64.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("pymupdf/_mupdf.pyd", b"native fixture")
        archive.writestr(
            "pymupdf/_build.py",
            "mupdf_location = '../../mupdf/mupdf-1.28.0-source'\n",
        )
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr(
                "pymupdf/_build.py",
                "mupdf_location = '../../mupdf/mupdf-1.28.0-source'\n",
            )
        archive.writestr(
            "PyMuPDF-1.28.0.dist-info/METADATA",
            "Metadata-Version: 2.1\nName: PyMuPDF\nVersion: 1.28.0\n",
        )

    with pytest.raises(ValueError, match="duplicate or case-colliding"):
        source_build.verify_built_wheel(wheel, host="windows-x64")


@pytest.mark.parametrize(
    "native_members",
    (
        ("pymupdf/not_mupdf.pyd", "pymupdf/mupdfcpp64.dll"),
        ("pymupdf/_mupdf.pyd", "pymupdf/not_mupdf.dll"),
    ),
)
def test_wheel_verifier_requires_exact_windows_native_members(
    tmp_path: Path,
    native_members: tuple[str, str],
) -> None:
    wheel = tmp_path / "PyMuPDF-1.28.0-cp310-abi3-win_amd64.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for member in native_members:
            archive.writestr(member, b"native fixture")
        archive.writestr(
            "pymupdf/_build.py",
            "mupdf_location = '../../mupdf/mupdf-1.28.0-source'\n",
        )
        archive.writestr(
            "PyMuPDF-1.28.0.dist-info/METADATA",
            "Metadata-Version: 2.1\nName: PyMuPDF\nVersion: 1.28.0\n",
        )

    with pytest.raises(ValueError, match="missing required windows-x64 native"):
        source_build.verify_built_wheel(wheel, host="windows-x64")


@pytest.mark.parametrize(
    "member",
    (
        "../outside.txt",
        (
            "../../../../../../../runneradmin/AppData/Local/Temp/"
            "Rastrio-PyMuPDF-build-lkdraj5f/pymupdf/pymupdf-1.28.0/"
            "pymupdf/__init__.py"
        ),
    ),
)
def test_wheel_verifier_rejects_unsafe_member_paths(
    tmp_path: Path,
    member: str,
) -> None:
    wheel = tmp_path / "PyMuPDF-1.28.0-cp310-abi3-win_amd64.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(member, b"unsafe")

    with pytest.raises(ValueError, match="unsafe member path"):
        source_build.verify_built_wheel(wheel, host="windows-x64")


def test_wheel_verifier_rejects_case_colliding_members(tmp_path: Path) -> None:
    wheel = tmp_path / "PyMuPDF-1.28.0-cp310-abi3-win_amd64.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("pymupdf/_mupdf.pyd", b"first")
        archive.writestr("PyMuPDF/_MUPDF.PYD", b"second")

    with pytest.raises(ValueError, match="duplicate or case-colliding"):
        source_build.verify_built_wheel(wheel, host="windows-x64")


def test_wheel_build_refuses_an_existing_pymupdf_wheel(tmp_path: Path) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "pymupdf-1.28.0-cp310-abi3-win_amd64.whl").write_bytes(
        b"official wheel"
    )
    with pytest.raises(ValueError, match="already contains PyMuPDF"):
        source_build.build_wheel_from_verified_sources(
            tmp_path / "python",
            tmp_path / "pymupdf.tar.gz",
            tmp_path / "mupdf.tar.gz",
            tmp_path / "swig.exe",
            wheelhouse,
            host="windows-x64",
        )


def test_source_builder_is_required_in_the_release_archive() -> None:
    from scripts import publish_release

    assert ".gitattributes" in publish_release.SOURCE_REQUIRED_FILES
    assert "scripts/install_pymupdf_from_source.py" in publish_release.SOURCE_REQUIRED_FILES
    assert "tests/test_pymupdf_source_build.py" in publish_release.SOURCE_REQUIRED_FILES
    assert {
        f"patches/{patch.patch_filename}"
        for patch in source_build.WINDOWS_VS_UPGRADE_PATCHES
    } <= publish_release.SOURCE_REQUIRED_FILES
