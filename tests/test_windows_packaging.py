from __future__ import annotations

import builtins
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import zipfile

from PIL import Image
import pytest

from scripts import make_ico
from scripts import verify_windows_release as windows_release


ROOT = Path(__file__).resolve().parents[1]


def _fake_pefile_module(
    fixed_records_per_resource_parse: int,
) -> tuple[SimpleNamespace, dict[str, object]]:
    state: dict[str, object] = {
        "closed": 0,
        "fast_load": [],
        "resource_parses": 0,
    }
    manifest = (
        b'<?xml version="1.0"?>'
        b"<assembly><trustInfo>"
        b'<requestedExecutionLevel level="asInvoker" uiAccess="false"/>'
        b"</trustInfo>"
        b"<dpiAwareness>PerMonitorV2</dpiAwareness>"
        b"<longPathAware>true</longPathAware>"
        b"</assembly>"
    )
    version_strings = {
        b"FileDescription": b"Rastrio PDF to PowerPoint converter",
        b"FileVersion": b"0.4.0-beta.1",
        b"InternalName": b"Rastrio",
        b"OriginalFilename": b"Rastrio.exe",
        b"ProductName": b"Rastrio",
        b"ProductVersion": b"0.4.0-beta.1",
    }
    fixed_record = SimpleNamespace(
        FileVersionMS=4,
        FileVersionLS=1,
    )

    class FakePE:
        def __init__(self, _path: str, *, fast_load: bool) -> None:
            fast_load_values = state["fast_load"]
            assert isinstance(fast_load_values, list)
            fast_load_values.append(fast_load)
            self.FILE_HEADER = SimpleNamespace(
                Machine=windows_release.EXPECTED_MACHINE,
            )
            self.OPTIONAL_HEADER = SimpleNamespace(
                Magic=windows_release.EXPECTED_PE32_PLUS_MAGIC,
                Subsystem=windows_release.EXPECTED_GUI_SUBSYSTEM,
            )
            self.sections = [SimpleNamespace(Name=b".text\x00\x00\x00")]
            self.VS_FIXEDFILEINFO: list[SimpleNamespace] = []
            self.FileInfo: list[list[SimpleNamespace]] = []
            if not fast_load:
                self.parse_data_directories()

        def parse_data_directories(self, directories=None) -> None:  # type: ignore[no-untyped-def]
            state["resource_parses"] = int(state["resource_parses"]) + 1
            if directories is not None:
                assert directories == [2]
            self.VS_FIXEDFILEINFO.extend(
                [fixed_record] * fixed_records_per_resource_parse
            )
            self.FileInfo.append(
                [
                    SimpleNamespace(
                        StringTable=[
                            SimpleNamespace(entries=version_strings),
                        ],
                    ),
                ]
            )
            manifest_data = SimpleNamespace(
                struct=SimpleNamespace(
                    OffsetToData=4096,
                    Size=len(manifest),
                ),
            )
            manifest_language = SimpleNamespace(data=manifest_data)
            manifest_name = SimpleNamespace(
                directory=SimpleNamespace(entries=[manifest_language]),
            )
            self.DIRECTORY_ENTRY_RESOURCE = SimpleNamespace(
                entries=[
                    SimpleNamespace(id=3),
                    SimpleNamespace(id=14),
                    SimpleNamespace(id=16),
                    SimpleNamespace(
                        id=24,
                        directory=SimpleNamespace(entries=[manifest_name]),
                    ),
                ],
            )

        def get_data(self, offset: int, size: int) -> bytes:
            assert (offset, size) == (4096, len(manifest))
            return manifest

        def close(self) -> None:
            state["closed"] = int(state["closed"]) + 1

    module = SimpleNamespace(
        DIRECTORY_ENTRY={"IMAGE_DIRECTORY_ENTRY_RESOURCE": 2},
        PE=FakePE,
    )
    return module, state


def test_windows_ico_is_deterministic_and_uses_taskbar_friendly_slots() -> None:
    artwork = ROOT / "assets" / "Rastrio-artwork-1024.png"
    expected = make_ico.make_ico(make_ico.icon_images(artwork))
    tracked = ROOT / "assets" / "Rastrio.ico"

    if tracked.is_file():
        assert tracked.read_bytes() == expected
    make_ico.validate_ico(expected, make_ico.icon_images(artwork))

    master = make_ico.windows_icon_master(artwork)
    thresholded = master.getchannel("A").point(
        lambda value: 255 if value >= 128 else 0
    )
    assert thresholded.getbbox() == (64, 64, 960, 960)
    assert make_ico.ICON_SIZES == (16, 20, 24, 32, 40, 48, 64, 128, 256)

    with Image.open(BytesIO(expected)) as opened:
        assert opened.format == "ICO"
        assert opened.size == (256, 256)


def test_windows_manifest_is_non_elevated_and_dpi_aware() -> None:
    manifest = (ROOT / "assets" / "Rastrio.exe.manifest").read_text(
        encoding="utf-8"
    )
    compact = "".join(manifest.split()).casefold()
    assert 'requestedexecutionlevellevel="asinvoker"uiaccess="false"' in compact
    assert "requireadministrator" not in compact
    assert "highestavailable" not in compact
    assert ">permonitorv2</dpiawareness>" in compact
    assert ">true</longpathaware>" in compact
    assert "processorarchitecture=\"amd64\"" in compact


def test_windows_spec_is_onedir_windowed_x64_packaging() -> None:
    spec = (ROOT / "Rastrio-Windows.spec").read_text(encoding="utf-8")
    assert "console=False" in spec
    assert spec.count("upx=False") == 2
    assert 'contents_directory="_internal"' in spec
    assert 'icon=str(root / "assets" / "Rastrio.ico")' in spec
    assert 'manifest=str(root / "assets" / "Rastrio.exe.manifest")' in spec
    assert 'root / "assets" / "Rastrio-1024.png"' not in spec
    assert "BUNDLE(" not in spec
    assert "COLLECT(" in spec
    gui = (ROOT / "rastrio_app" / "gui.py").read_text(encoding="utf-8")
    assert (
        'APP_ICON_NAME = "Rastrio.ico" if sys.platform == "win32" '
        'else "Rastrio-1024.png"'
    ) in gui
    verifier = (ROOT / "scripts" / "verify_windows_release.py").read_text(
        encoding="utf-8"
    )
    expected_assets = verifier.split("expected_assets = (", 1)[1].split(")", 1)[0]
    assert '"Rastrio.ico"' in expected_assets
    assert '"Rastrio-artwork-1024.png"' in expected_assets
    assert "Rastrio-1024.png" not in expected_assets


def test_windows_lock_is_exact_and_contains_packaging_requirements() -> None:
    locked = windows_release.parse_lock(
        ROOT / "requirements-lock-windows-x64.txt"
    )
    assert locked["pyinstaller"] == "6.21.0"
    assert locked["pymupdf"] == "1.28.0"
    assert locked["pyside6-essentials"] == "6.11.1"
    assert locked["pefile"] == "2024.8.26"
    assert locked["pywin32-ctypes"] == "0.2.3"
    assert locked["libclang"] == "18.1.1"
    assert locked["pipcl"] == "12"
    assert locked["swig"] == "4.4.1"


def test_windows_pdf_engine_runtime_requires_exact_source_provenance() -> None:
    expected = SimpleNamespace(
        version=("1.28.0", "1.28.0", "fixture"),
        mupdf_location="../../mupdf/mupdf-1.28.0-source",
    )
    assert windows_release.verify_pdf_engine_runtime(expected) == {
        "pymupdf": "1.28.0",
        "mupdf": "1.28.0",
        "mupdf_location": "../../mupdf/mupdf-1.28.0-source",
    }

    wrong_engine = SimpleNamespace(
        version=("1.28.0", "1.29.0", "fixture"),
        mupdf_location="../../mupdf/mupdf-1.28.0-source",
    )
    with pytest.raises(ValueError, match="does not match corresponding source"):
        windows_release.verify_pdf_engine_runtime(wrong_engine)

    wrong_location = SimpleNamespace(
        version=("1.28.0", "1.28.0", "fixture"),
        mupdf_location=r"..\..\mupdf\mupdf-1.28.0-source",
    )
    with pytest.raises(ValueError, match="provenance is unstable"):
        windows_release.verify_pdf_engine_runtime(wrong_location)

    app_source = (ROOT / "app.py").read_text(encoding="utf-8")
    assert 'sys.platform in {"darwin", "win32"}' in app_source
    assert "pymupdf.mupdf_location != expected_mupdf_location" in app_source


def test_wheelhouse_inventory_is_exact_sorted_and_recheckable(
    tmp_path: Path,
) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    alpha = wheelhouse / "alpha-1.0-py3-none-any.whl"
    beta = wheelhouse / "beta-2.0-cp314-cp314-win_amd64.whl"
    packaging_wheel = wheelhouse / "packaging-26.2-py3-none-any.whl"
    alpha.write_bytes(b"alpha wheel")
    beta.write_bytes(b"beta wheel")
    packaging_wheel.write_bytes(b"packaging wheel")
    lock = tmp_path / "requirements.txt"
    lock.write_text(
        "alpha==1.0\nbeta==2.0\npackaging==26.2\n",
        encoding="utf-8",
    )
    inventory = tmp_path / "WINDOWS_WHEELHOUSE_SHA256SUMS.txt"

    windows_release.verify_or_write_wheelhouse_inventory(
        wheelhouse,
        lock,
        inventory,
        check=False,
    )
    assert inventory.read_text(encoding="utf-8") == (
        f"{hashlib.sha256(alpha.read_bytes()).hexdigest()}  {alpha.name}\n"
        f"{hashlib.sha256(beta.read_bytes()).hexdigest()}  {beta.name}\n"
        f"{hashlib.sha256(packaging_wheel.read_bytes()).hexdigest()}  "
        f"{packaging_wheel.name}\n"
    )
    windows_release.verify_or_write_wheelhouse_inventory(
        wheelhouse,
        lock,
        inventory,
        check=True,
        require_packaging=True,
    )
    beta.write_bytes(b"changed")
    with pytest.raises(ValueError, match="missing or stale"):
        windows_release.verify_or_write_wheelhouse_inventory(
            wheelhouse,
            lock,
            inventory,
            check=True,
        )


def test_wheelhouse_bootstrap_verification_does_not_import_packaging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheel = wheelhouse / "sample_project-1.2.3-py3-none-any.whl"
    wheel.write_bytes(b"sample wheel")
    lock = tmp_path / "requirements.txt"
    lock.write_text("sample-project==1.2.3\n", encoding="utf-8")

    original_import = builtins.__import__

    def import_without_packaging(
        name: str,
        globals=None,  # type: ignore[no-untyped-def]
        locals=None,  # type: ignore[no-untyped-def]
        fromlist=(),  # type: ignore[no-untyped-def]
        level: int = 0,
    ):
        if name == "packaging" or name.startswith("packaging."):
            raise AssertionError("bootstrap verification imported packaging")
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", import_without_packaging)
    result = windows_release.wheelhouse_inventory_bytes(wheelhouse, lock)
    assert result == (
        f"{hashlib.sha256(wheel.read_bytes()).hexdigest()}  {wheel.name}\n"
    ).encode()


def test_wheelhouse_bootstrap_cli_runs_without_site_packages(
    tmp_path: Path,
) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheel = wheelhouse / "sample_project-1.2.3-py3-none-any.whl"
    wheel.write_bytes(b"sample wheel")
    packaging_wheel = wheelhouse / "packaging-26.2-py3-none-any.whl"
    packaging_wheel.write_bytes(b"packaging wheel")
    lock = tmp_path / "requirements.txt"
    lock.write_text(
        "packaging==26.2\nsample-project==1.2.3\n",
        encoding="utf-8",
    )
    inventory = tmp_path / "WINDOWS_WHEELHOUSE_SHA256SUMS.txt"
    command = [
        sys.executable,
        "-I",
        "-S",
        str(ROOT / "scripts" / "verify_windows_release.py"),
        "wheelhouse-inventory",
        str(wheelhouse),
        str(lock),
        str(inventory),
    ]

    written = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    assert written.returncode == 0, written.stdout + written.stderr
    assert inventory.read_text(encoding="utf-8") == (
        f"{hashlib.sha256(packaging_wheel.read_bytes()).hexdigest()}  "
        f"{packaging_wheel.name}\n"
        f"{hashlib.sha256(wheel.read_bytes()).hexdigest()}  {wheel.name}\n"
    )
    checked = subprocess.run(
        [*command, "--check"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    strict = subprocess.run(
        [*command, "--check", "--require-packaging"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert strict.returncode == 1
    assert "locked packaging parser is not installed" in strict.stderr


def test_strict_wheel_parser_requires_the_locked_packaging_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    locked = {"packaging": "26.2"}

    def missing(_name: str) -> str:
        raise windows_release.metadata.PackageNotFoundError("packaging")

    monkeypatch.setattr(windows_release.metadata, "version", missing)
    with pytest.raises(ValueError, match="parser is not installed"):
        windows_release.verify_locked_packaging_parser(locked)

    monkeypatch.setattr(
        windows_release.metadata,
        "version",
        lambda _name: "26.1",
    )
    with pytest.raises(ValueError, match="installed 26.1, expected 26.2"):
        windows_release.verify_locked_packaging_parser(locked)


def test_strict_wheel_parser_rejects_bootstrap_disagreement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "packaging-26.2-py3-none-any.whl").write_bytes(b"packaging")
    (wheelhouse / "sample-1.0-py3-none-any.whl").write_bytes(b"sample")
    lock = tmp_path / "requirements.txt"
    lock.write_text("packaging==26.2\nsample==1.0\n", encoding="utf-8")

    monkeypatch.setattr(
        windows_release.metadata,
        "version",
        lambda _name: "26.2",
    )
    monkeypatch.setattr(
        windows_release,
        "parse_wheel_filename_with_packaging",
        lambda _filename: ("different", "1.0", frozenset({"any"})),
    )
    with pytest.raises(ValueError, match="wheel parsers disagree"):
        windows_release.wheelhouse_inventory_bytes(
            wheelhouse,
            lock,
            require_packaging=True,
        )


@pytest.mark.parametrize(
    "platform_tag",
    ("win32", "win_arm64", "manylinux_2_28_x86_64", "macosx_14_0_arm64"),
)
def test_wheelhouse_bootstrap_parser_rejects_non_windows_platform(
    tmp_path: Path,
    platform_tag: str,
) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / f"sample-1.0-cp314-cp314-{platform_tag}.whl").write_bytes(
        b"unsupported wheel"
    )
    lock = tmp_path / "requirements.txt"
    lock.write_text("sample==1.0\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Windows x64/pure Python"):
        windows_release.wheelhouse_inventory_bytes(wheelhouse, lock)


def test_wheelhouse_bootstrap_accepts_build_and_compressed_tags(
    tmp_path: Path,
) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheel = wheelhouse / "sample_project-1.2.3-1-py2.py3-none-any.whl"
    wheel.write_bytes(b"sample wheel")
    lock = tmp_path / "requirements.txt"
    lock.write_text("sample-project==1.2.3\n", encoding="utf-8")

    inventory = windows_release.wheelhouse_inventory_bytes(wheelhouse, lock)
    assert wheel.name.encode() in inventory


def test_wheelhouse_rejects_canonical_name_collisions(tmp_path: Path) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "sample_project-1.0-py3-none-any.whl").write_bytes(b"one")
    (wheelhouse / "sample.project-1.0-py3-none-any.whl").write_bytes(b"two")
    lock = tmp_path / "requirements.txt"
    lock.write_text("sample-project==1.0\n", encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate distribution"):
        windows_release.wheelhouse_inventory_bytes(wheelhouse, lock)


def test_wheelhouse_rejects_non_regular_entries(tmp_path: Path) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "nested").mkdir()
    lock = tmp_path / "requirements.txt"
    lock.write_text("sample==1.0\n", encoding="utf-8")

    with pytest.raises(ValueError, match="non-regular entries"):
        windows_release.wheelhouse_inventory_bytes(wheelhouse, lock)


def test_wheelhouse_rejects_lock_version_mismatch(tmp_path: Path) -> None:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "sample-2.0-py3-none-any.whl").write_bytes(b"sample")
    lock = tmp_path / "requirements.txt"
    lock.write_text("sample==1.0\n", encoding="utf-8")

    with pytest.raises(ValueError, match="wrong_versions=\\['sample'\\]"):
        windows_release.wheelhouse_inventory_bytes(wheelhouse, lock)


@pytest.mark.parametrize(
    "filename",
    (
        "sample.whl",
        "sample-1.0-py3-any.whl",
        "sample-1.0-not-a-build-py3-none-any.whl",
        "sample-1.0-py3-none-any-extra.whl",
    ),
)
def test_bootstrap_parser_rejects_malformed_wheel_names(filename: str) -> None:
    with pytest.raises(ValueError, match="invalid wheel"):
        windows_release.parse_wheel_filename_bootstrap(filename)


def test_windows_archive_is_byte_stable_and_has_one_safe_root(
    tmp_path: Path,
) -> None:
    bundle = tmp_path / "Rastrio"
    internal = bundle / "_internal"
    internal.mkdir(parents=True)
    (bundle / "Rastrio.exe").write_bytes(b"fixture executable")
    (internal / "fixture.txt").write_text("fixture\n", encoding="utf-8")

    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    version = "0.4.0-beta.1"
    windows_release.create_archive(bundle, first, version)
    windows_release.create_archive(bundle, second, version)

    assert first.read_bytes() == second.read_bytes()
    windows_release.verify_archive_members(
        first,
        windows_release.archive_root_name(version),
    )
    with zipfile.ZipFile(first) as archive:
        assert archive.namelist() == [
            "Rastrio-0.4.0-beta.1-Windows-x64/",
            "Rastrio-0.4.0-beta.1-Windows-x64/_internal/",
            "Rastrio-0.4.0-beta.1-Windows-x64/_internal/fixture.txt",
            "Rastrio-0.4.0-beta.1-Windows-x64/Rastrio.exe",
        ]


def test_windows_archive_rejects_path_traversal(tmp_path: Path) -> None:
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            windows_release.zip_info(
                "Rastrio-0.4.0-beta.1-Windows-x64/",
                directory=True,
            ),
            b"",
        )
        archive.writestr(
            windows_release.zip_info(
                "Rastrio-0.4.0-beta.1-Windows-x64/../outside.txt",
                directory=False,
            ),
            b"unsafe",
        )
    with pytest.raises(ValueError, match="unsafe Windows ZIP member"):
        windows_release.verify_archive_members(
            archive_path,
            windows_release.archive_root_name("0.4.0-beta.1"),
        )


def test_self_test_report_contract_accepts_success_and_rejects_failed_without_error(
    tmp_path: Path,
) -> None:
    report = tmp_path / "self-test.json"
    report.write_text(
        json.dumps(
            {
                "version": "0.4.0-beta.1",
                "platform": "win32",
                "pdf": "passed",
                "gui": "passed",
                "status": "passed",
            }
        ),
        encoding="utf-8",
    )
    parsed = windows_release.validate_self_test_report(report, "0.4.0-beta.1")
    assert parsed["status"] == "passed"

    report.write_text(
        json.dumps(
            {
                "version": "0.4.0-beta.1",
                "platform": "win32",
                "pdf": "failed",
                "gui": "not_run",
                "status": "failed",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="diagnostic error"):
        windows_release.validate_self_test_report(report, "0.4.0-beta.1")


def test_native_inventory_gate_requires_every_runtime_family() -> None:
    paths = [
        "Rastrio.exe",
        "_internal/python314.dll",
        "_internal/pymupdf/_mupdf.pyd",
        "_internal/PySide6/QtCore.pyd",
        "_internal/PySide6/QtGui.pyd",
        "_internal/PySide6/QtWidgets.pyd",
        "_internal/shiboken6/Shiboken.pyd",
        "_internal/PySide6/Qt/bin/Qt6Core.dll",
        "_internal/PySide6/Qt/bin/Qt6Gui.dll",
        "_internal/PySide6/Qt/bin/Qt6Widgets.dll",
        "_internal/PIL/_imaging.cp314-win_amd64.pyd",
        "_internal/PySide6/plugins/platforms/qwindows.dll",
        "_internal/PySide6/plugins/platforms/qoffscreen.dll",
    ]
    inventory = [{"path": path} for path in paths]
    windows_release.validate_native_requirements(inventory)

    without_qwindows = [
        item
        for item in inventory
        if not str(item["path"]).endswith("qwindows.dll")
    ]
    with pytest.raises(ValueError, match="Qt Windows platform plugin"):
        windows_release.validate_native_requirements(without_qwindows)


def test_verify_pe_parses_one_fixed_version_resource_exactly_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pefile_module, state = _fake_pefile_module(1)
    monkeypatch.setitem(sys.modules, "pefile", pefile_module)
    executable = tmp_path / "Rastrio.exe"
    executable.write_bytes(b"fixture executable")

    report = windows_release.verify_pe(executable, "0.4.0-beta.1")

    assert state == {
        "closed": 1,
        "fast_load": [True],
        "resource_parses": 1,
    }
    assert report["pe_version"] == "0.4.0.1"


@pytest.mark.parametrize("fixed_record_count", (0, 2))
def test_verify_pe_rejects_non_unique_fixed_version_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_record_count: int,
) -> None:
    pefile_module, state = _fake_pefile_module(fixed_record_count)
    monkeypatch.setitem(sys.modules, "pefile", pefile_module)
    executable = tmp_path / "Rastrio.exe"
    executable.write_bytes(b"fixture executable")

    with pytest.raises(
        ValueError,
        match="must contain exactly one fixed version record",
    ):
        windows_release.verify_pe(executable, "0.4.0-beta.1")

    assert state == {
        "closed": 1,
        "fast_load": [True],
        "resource_parses": 1,
    }


def test_archive_root_preserves_raw_public_beta_version() -> None:
    assert windows_release.archive_root_name("0.4.0-beta.1") == (
        "Rastrio-0.4.0-beta.1-Windows-x64"
    )
    assert windows_release.numeric_version("0.4.0-beta.1") == (0, 4, 0, 1)


def test_windows_workflow_builds_without_release_permissions() -> None:
    workflow = (ROOT / ".github" / "workflows" / "windows-ci.yml").read_text(
        encoding="utf-8"
    )
    assert "runs-on: windows-2022" in workflow
    assert "runs-on: windows-2025" in workflow
    assert "python-version: 3.14.6" in workflow
    assert "--only-binary=:all:" in workflow
    assert "--no-index" in workflow
    assert "WINDOWS_WHEELHOUSE_SHA256SUMS.txt" in workflow
    assert workflow.count("wheelhouse-inventory") == 5
    assert workflow.count(
        "python -I -S scripts/verify_windows_release.py wheelhouse-inventory"
    ) == 4
    assert "--require-packaging" in workflow
    download_step = workflow.split(
        "- name: Download and inventory locked binary wheels except PyMuPDF", 1
    )[1].split("- name: Install pinned PDF source-build prerequisites", 1)[0]
    assert "pip download" in download_step
    assert "requirements-binary-wheels.txt" in download_step
    assert "PyMuPDF==1\\.28\\.0" in download_step
    assert "official PyMuPDF wheel must not enter" in download_step
    assert download_step.count("wheelhouse-inventory") == 2
    assert "BINARY_WHEELHOUSE_SHA256SUMS.txt" in download_step
    assert "pip install" not in download_step
    assert "--require-packaging" not in download_step
    prerequisite_step = workflow.split(
        "- name: Install pinned PDF source-build prerequisites", 1
    )[1].split("- name: Build PyMuPDF against the verified MuPDF source", 1)[0]
    for requirement in (
        "pip==26.1.2",
        "setuptools==82.0.1",
        "libclang==18.1.1",
        "pipcl==12",
        "swig==4.4.1",
    ):
        assert requirement in prerequisite_step
    assert "--no-index" in prerequisite_step
    build_step = workflow.split(
        "- name: Build PyMuPDF against the verified MuPDF source", 1
    )[1].split("- name: Record and recheck the final wheelhouse", 1)[0]
    assert "timeout-minutes: 25" in build_step
    assert "scripts/install_pymupdf_from_source.py" in build_step
    assert "--wheel-directory wheelhouse" in build_step
    inventory_step = workflow.split(
        "- name: Record and recheck the final wheelhouse", 1
    )[1].split("- name: Install only from the recorded final wheelhouse", 1)[0]
    assert inventory_step.count("wheelhouse-inventory") == 2
    install_step = workflow.split(
        "- name: Install only from the recorded final wheelhouse", 1
    )[1].split("- name: Generate and verify the Windows application icon", 1)[0]
    assert install_step.index("--editable .") < install_step.index(
        "--require-packaging"
    )
    assert install_step.index("--require-packaging") < install_step.index(
        "check-environment"
    )
    icon_step = workflow.split(
        "- name: Generate and verify the Windows application icon", 1
    )[1].split("- name: Run the complete test suite", 1)[0]
    assert icon_step.count("scripts/make_ico.py") == 2
    assert "assets/Rastrio-artwork-1024.png" in icon_step
    assert "assets/Rastrio.ico" in icon_step
    assert "--check" in icon_step
    assert workflow.index(
        "- name: Generate and verify the Windows application icon"
    ) < workflow.index(
        "- name: Run the complete test suite with live diagnostics"
    )
    test_step = workflow.split(
        "- name: Run the complete test suite with live diagnostics", 1
    )[1].split("- name: Build and verify the portable ZIP", 1)[0]
    assert "timeout-minutes: 12" in test_step
    assert "scripts/run_with_timeout.py" in test_step
    assert "--timeout-seconds 600" in test_step
    assert "--grace-seconds 8" in test_step
    assert "--verbosity=2" in test_step
    assert "--capture=no" in test_step
    assert "--showlocals" not in test_step
    assert "--full-trace" not in test_step
    assert "faulthandler_timeout=540" in test_step
    assert "actions/checkout@v6" in workflow
    assert "actions/upload-artifact@v7" in workflow
    assert "actions/download-artifact@v8" in workflow
    assert "permissions:\n  contents: read" in workflow
    assert "gh release" not in workflow
    assert "softprops/action-gh-release" not in workflow


def test_windows_smoke_job_installs_icon_tooling_and_fails_fast() -> None:
    workflow = (ROOT / ".github" / "workflows" / "windows-ci.yml").read_text(
        encoding="utf-8"
    )
    smoke_job = workflow.split("  smoke:\n", 1)[1]
    install_step = smoke_job.split(
        "- name: Install the pinned smoke-test verifiers", 1
    )[1].split("- name: Download the Windows candidate", 1)[0]
    assert "shell: pwsh" in install_step
    assert "--only-binary=:all:" in install_step
    assert "Pillow==12.2.0" in install_step
    assert "pefile==2024.8.26" in install_step

    verification_step = smoke_job.split(
        "- name: Verify checksum and rerun the extracted executable", 1
    )[1].split("- name: Upload the independent smoke report", 1)[0]
    error_preference = '$ErrorActionPreference = "Stop"'
    native_error_preference = "$PSNativeCommandUseErrorActionPreference = $true"
    first_native_command = "python scripts/make_ico.py"
    assert "shell: pwsh" in verification_step
    assert verification_step.count(error_preference) == 1
    assert verification_step.count(native_error_preference) == 1
    assert verification_step.index(error_preference) < verification_step.index(
        first_native_command
    )
    assert verification_step.index(native_error_preference) < verification_step.index(
        first_native_command
    )


def test_build_script_uses_fresh_extraction_report_contract() -> None:
    script = (ROOT / "build_windows.ps1").read_text(encoding="utf-8")
    assert "Rastrio-$Version-Windows-x64.zip" in script
    assert '"check-bundle"' in script
    assert '"check-archive"' in script
    assert script.count('"--run-self-test"') == 2
    assert "windows-verification-report.json" in script
    assert "SHA256SUMS.txt" in script
    assert "scripts/make_app_icon.py" not in script
    assert script.index("scripts/make_ico.py") < script.index(
        '"-m", "PyInstaller"'
    )


def test_build_script_removes_only_stale_windows_release_outputs() -> None:
    script = (ROOT / "build_windows.ps1").read_text(encoding="utf-8")
    cleanup = """
    Get-ChildItem -LiteralPath $OutputDirectory -File | Where-Object {
        $_.Name -like "Rastrio-*-Windows-x64.zip" -or
        $_.Name -in @(
            "SHA256SUMS.txt",
            "WINDOWS_WHEELHOUSE_SHA256SUMS.txt",
            "windows-verification-report.json"
        )
    } | Remove-Item -Force
"""
    assert cleanup.strip() in script
    assert "Remove-Item -LiteralPath $OutputDirectory" not in script
