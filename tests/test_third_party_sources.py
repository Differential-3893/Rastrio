from __future__ import annotations

from dataclasses import replace
import hashlib
from io import BytesIO
import json
from pathlib import Path
import tarfile
import zipfile

import pytest

from scripts import prepare_third_party_sources as third_party


EXPECTED_METADATA = {
    "pymupdf-1.28.0.tar.gz": (
        87_637_751,
        "e53f3567403a92da15caa9e7ae0164327fff48817e9f40175367fb9de524258d",
    ),
    "mupdf-1.28.0-source.tar.gz": (
        68_923_736,
        "21c7f064903154f1c3a7458bee81f130fc36f9b5147ea13328f9980e02d2dea2",
    ),
    "pyside-setup-everywhere-src-6.11.1.tar.xz": (
        17_963_432,
        "6ffd9835bb0dd2c56f061d62f1616bb1707cfc0202b80e3165d6be087f3965e2",
    ),
    "qtbase-everywhere-src-6.11.1.tar.xz": (
        50_648_500,
        "d9594a31228aa23ad6b531719a29b45f0f3989fe6c136d45767ea179f233c1ac",
    ),
    "qtsvg-everywhere-src-6.11.1.tar.xz": (
        2_336_944,
        "7f3cf02f4824bf03c2c5859ea6db173bf1482a1daf24e6cdf7bc78cfa26a8a94",
    ),
    "qtimageformats-everywhere-src-6.11.1.tar.xz": (
        2_032_792,
        "b2bf6c6845ac175ed7f819145483ba4676f617aaa6a5012c8efee63c8bbac413",
    ),
    "qttranslations-everywhere-src-6.11.1.tar.xz": (
        1_684_616,
        "37c02c81206594c7bb4edca85ac93e8e55a9836b70c960fde6cb0f8623ec5677",
    ),
}


def make_source_archive(path: Path, artifact: third_party.SourceArtifact) -> bytes:
    mode = "w:gz" if artifact.filename.endswith(".tar.gz") else "w:xz"
    with tarfile.open(path, mode=mode, format=tarfile.PAX_FORMAT) as archive:
        root = tarfile.TarInfo(f"{artifact.archive_root}/")
        root.type = tarfile.DIRTYPE
        root.mode = 0o755
        root.mtime = 0
        archive.addfile(root)
        for relative in artifact.required_members:
            payload = f"fixture:{artifact.component}:{relative}\n".encode()
            member = tarfile.TarInfo(f"{artifact.archive_root}/{relative}")
            member.size = len(payload)
            member.mode = 0o644
            member.mtime = 0
            archive.addfile(member, BytesIO(payload))
    return path.read_bytes()


def make_fixture_set(
    cache: Path,
) -> tuple[tuple[third_party.SourceArtifact, ...], dict[str, bytes]]:
    cache.mkdir()
    artifacts: list[third_party.SourceArtifact] = []
    payloads: dict[str, bytes] = {}
    for artifact in third_party.ARTIFACTS:
        path = cache / artifact.filename
        payload = make_source_archive(path, artifact)
        fixture = replace(
            artifact,
            size=len(payload),
            sha256=hashlib.sha256(payload).hexdigest(),
        )
        artifacts.append(fixture)
        payloads[artifact.filename] = payload
    return tuple(artifacts), payloads


def make_legal_root(path: Path) -> Path:
    path.mkdir()
    for filename in third_party.LEGAL_FILENAMES:
        (path / filename).write_text(f"legal fixture: {filename}\n", encoding="utf-8")
    return path


def test_official_source_metadata_is_exact_and_https() -> None:
    assert len(third_party.ARTIFACTS) == 7
    assert {
        artifact.filename: (artifact.size, artifact.sha256)
        for artifact in third_party.ARTIFACTS
    } == EXPECTED_METADATA
    assert all(artifact.url.startswith("https://") for artifact in third_party.ARTIFACTS)
    assert {
        artifact.component for artifact in third_party.ARTIFACTS
    } == {
        "PyMuPDF",
        "MuPDF",
        "PySide6 and Shiboken6",
        "Qt Base",
        "Qt SVG",
        "Qt Image Formats",
        "Qt Translations",
    }
    third_party.validate_artifacts(third_party.ARTIFACTS)
    licenses = {artifact.component: artifact.license for artifact in third_party.ARTIFACTS}
    assert licenses["PyMuPDF"] == "AGPL-3.0-only"
    assert licenses["MuPDF"] == "AGPL-3.0-or-later"
    required = {
        artifact.component: set(artifact.required_members)
        for artifact in third_party.ARTIFACTS
    }
    assert "setup.py" in required["PyMuPDF"]
    assert "scripts/wrap/__main__.py" in required["MuPDF"]


def test_compatibility_patch_metadata_and_bytes_are_exact() -> None:
    assert {
        (
            patch.component,
            patch.filename,
            patch.target,
            patch.sha256,
        )
        for patch in third_party.COMPATIBILITY_PATCHES
    } == {
        (
            "PyMuPDF 1.28.0",
            "pymupdf-1.28.0-windows-vs-upgrade-lib-path.patch",
            "pymupdf-1.28.0/setup.py",
            "e0a76b8f2a3c3fe3fed87a5e0158e26cc13ed352bd015407d3086798d536dfa2",
        ),
        (
            "MuPDF 1.28.0",
            "mupdf-1.28.0-windows-vs-upgrade-link-path.patch",
            "mupdf-1.28.0-source/scripts/wrap/__main__.py",
            "e3fc34f2dd3189e4b97e5775006e012ac277711153830a6e607033a32f0a007c",
        ),
    }
    documents = third_party.load_compatibility_patches(
        third_party.PROJECT_ROOT / "patches"
    )
    assert set(documents) == {
        patch.filename for patch in third_party.COMPATIBILITY_PATCHES
    }


def test_compatibility_patch_loader_rejects_modified_bytes(tmp_path: Path) -> None:
    for patch in third_party.COMPATIBILITY_PATCHES:
        source = third_party.PROJECT_ROOT / "patches" / patch.filename
        (tmp_path / patch.filename).write_bytes(source.read_bytes())
    first = third_party.COMPATIBILITY_PATCHES[0]
    (tmp_path / first.filename).write_bytes(b"modified patch\n")

    with pytest.raises(ValueError, match="wrong SHA-256"):
        third_party.load_compatibility_patches(tmp_path)


def test_bundle_is_deterministic_and_preserves_upstream_archives(
    tmp_path: Path,
) -> None:
    cache = tmp_path / "cache"
    artifacts, payloads = make_fixture_set(cache)
    legal_root = make_legal_root(tmp_path / "legal")

    first = third_party.prepare_bundle(
        tmp_path / "first",
        cache_directory=cache,
        legal_root=legal_root,
        artifacts=artifacts,
        offline=True,
    )
    second = third_party.prepare_bundle(
        tmp_path / "second",
        cache_directory=cache,
        legal_root=legal_root,
        artifacts=artifacts,
        offline=True,
    )

    assert first.read_bytes() == second.read_bytes()
    first_checksum = first.parent / third_party.OUTER_CHECKSUM_NAME
    second_checksum = second.parent / third_party.OUTER_CHECKSUM_NAME
    assert first_checksum.read_bytes() == (
        f"{hashlib.sha256(first.read_bytes()).hexdigest()}  {first.name}\n"
    ).encode()
    assert first_checksum.read_bytes() == second_checksum.read_bytes()
    third_party.verify_outer_checksum(first, first_checksum)
    legal_documents = third_party.load_legal_documents(legal_root)
    third_party.verify_bundle(first, legal_documents, artifacts)
    with pytest.raises(ValueError, match="patch document set differs"):
        third_party.verify_bundle(
            first,
            legal_documents,
            artifacts,
            patch_documents={},
        )

    with zipfile.ZipFile(first) as archive:
        manifest = json.loads(
            archive.read(
                f"{third_party.BUNDLE_ROOT}/{third_party.MANIFEST_NAME}"
            )
        )
        assert manifest["release"] == (
            f"Rastrio {third_party.RELEASE_VERSION}"
        )
        assert manifest["format_version"] == 2
        assert len(manifest["artifacts"]) == 7
        assert {
            item["filename"] for item in manifest["patches"]
        } == {
            patch.filename for patch in third_party.COMPATIBILITY_PATCHES
        }
        for artifact in artifacts:
            name = f"{third_party.BUNDLE_ROOT}/archives/{artifact.filename}"
            assert archive.read(name) == payloads[artifact.filename]
            assert archive.getinfo(name).compress_type == zipfile.ZIP_STORED
        for patch in third_party.COMPATIBILITY_PATCHES:
            name = f"{third_party.BUNDLE_ROOT}/patches/{patch.filename}"
            expected = (
                third_party.PROJECT_ROOT / "patches" / patch.filename
            ).read_bytes()
            assert archive.read(name) == expected
        assert all(info.date_time == third_party.SOURCE_TIMESTAMP for info in archive.infolist())


def test_outer_checksum_rejects_bundle_replacement(tmp_path: Path) -> None:
    bundle = tmp_path / third_party.BUNDLE_NAME
    checksum = tmp_path / third_party.OUTER_CHECKSUM_NAME
    bundle.write_bytes(b"first")
    third_party.write_outer_checksum(bundle, checksum)
    third_party.verify_outer_checksum(bundle, checksum)

    bundle.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="outer checksum does not match"):
        third_party.verify_outer_checksum(bundle, checksum)


def test_archive_verification_rejects_a_missing_expected_member(
    tmp_path: Path,
) -> None:
    original = third_party.ARTIFACTS[0]
    path = tmp_path / original.filename
    with tarfile.open(path, mode="w:gz") as archive:
        member = tarfile.TarInfo(f"{original.archive_root}/COPYING")
        member.size = 0
        archive.addfile(member, BytesIO())
    fixture = replace(
        original,
        size=path.stat().st_size,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )

    with pytest.raises(ValueError, match="required members missing"):
        third_party.verify_source_archive(path, fixture)


def test_offline_mode_rejects_an_unverified_cached_archive(
    tmp_path: Path,
) -> None:
    artifact = third_party.ARTIFACTS[0]
    destination = tmp_path / artifact.filename
    destination.write_bytes(b"not the requested source")

    with pytest.raises(ValueError, match="wrong byte size"):
        third_party.download_artifact(artifact, destination, offline=True)


class FakeResponse(BytesIO):
    status = 200

    def __init__(self, payload: bytes, url: str) -> None:
        super().__init__(payload)
        self.headers = {"Content-Length": str(len(payload))}
        self._url = url

    def geturl(self) -> str:
        return self._url


def test_download_is_atomic_and_verified_before_installation(
    tmp_path: Path,
) -> None:
    original = third_party.ARTIFACTS[0]
    fixture_path = tmp_path / "fixture.tar.gz"
    payload = make_source_archive(fixture_path, original)
    artifact = replace(
        original,
        size=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )
    destination = tmp_path / "cache" / artifact.filename

    def opener(_request, *, timeout: float):  # type: ignore[no-untyped-def]
        assert timeout == 7.0
        return FakeResponse(payload, artifact.url)

    result = third_party.download_artifact(
        artifact,
        destination,
        timeout=7.0,
        opener=opener,
    )
    assert result == destination
    assert destination.read_bytes() == payload
    assert list(destination.parent.glob(f".{artifact.filename}.*.download")) == []

    invalid = replace(artifact, sha256="0" * 64)
    failed_destination = tmp_path / "failed" / artifact.filename
    with pytest.raises(ValueError, match="wrong SHA-256"):
        third_party.download_artifact(
            invalid,
            failed_destination,
            timeout=7.0,
            opener=opener,
        )
    assert not failed_destination.exists()
    assert list(
        failed_destination.parent.glob(f".{artifact.filename}.*.download")
    ) == []
