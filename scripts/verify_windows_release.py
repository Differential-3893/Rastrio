#!/usr/bin/env python3
"""Build-time verification for Rastrio Windows x64 portable releases."""

from __future__ import annotations

import argparse
import ast
from contextlib import suppress
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import tomllib
from typing import Any
import zipfile


APP_NAME = "Rastrio"
EXECUTABLE_NAME = "Rastrio.exe"
INTERNAL_DIRECTORY = "_internal"
WINDOWS_LOCK_NAME = "requirements-lock-windows-x64.txt"
EXPECTED_PYTHON = (3, 14, 6)
EXPECTED_PDF_ENGINE = ("1.28.0", "1.28.0")
EXPECTED_MUPDF_LOCATION = "../../mupdf/mupdf-1.28.0-source"
EXPECTED_MACHINE = 0x8664
EXPECTED_PE32_PLUS_MAGIC = 0x20B
EXPECTED_GUI_SUBSYSTEM = 2
FIXED_ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
LEGAL_DOCUMENTS = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "PRIVACY.md",
    "SOURCE_OFFER.md",
)
SELF_TEST_KEYS = {"version", "platform", "pdf", "gui", "status"}
OPTIONAL_SELF_TEST_KEYS = {"error"}
_LOCK_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_WHEEL_DISTRIBUTION_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._]*")
_WHEEL_VERSION_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+!]*")
_WHEEL_BUILD_PATTERN = re.compile(r"[0-9][0-9A-Za-z_.]*")
_WHEEL_TAG_PATTERN = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_bytes_atomic(destination: Path, data: bytes) -> None:
    destination = destination.expanduser().absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def write_json_atomic(destination: Path, value: object) -> None:
    data = (
        json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    write_bytes_atomic(destination, data)


def project_metadata(root: Path) -> tuple[str, str]:
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    return str(project["project"]["name"]), str(project["project"]["version"])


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


def numeric_version(value: str) -> tuple[int, int, int, int]:
    parts = [int(part) for part in re.findall(r"\d+", value)[:4]]
    if not parts:
        raise ValueError(f"version cannot be represented in PE metadata: {value!r}")
    parts.extend([0] * (4 - len(parts)))
    if any(part > 65535 for part in parts):
        raise ValueError(f"version cannot be represented in PE metadata: {value!r}")
    return tuple(parts)  # type: ignore[return-value]


def archive_root_name(version: str) -> str:
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._+-]*", version) or ".." in version:
        raise ValueError(f"version is not archive-safe: {version!r}")
    return f"{APP_NAME}-{version}-Windows-x64"


def canonicalize_distribution_name(name: str) -> str:
    """Apply the PEP 503 project-name normalization without dependencies."""
    stripped = name.strip()
    if not _LOCK_NAME_PATTERN.fullmatch(stripped):
        raise ValueError(f"invalid distribution name: {name!r}")
    return re.sub(r"[-_.]+", "-", stripped).lower()


def parse_lock(lock_path: Path) -> dict[str, str]:

    locked: dict[str, str] = {}
    for raw_line in lock_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.count("==") != 1 or any(character in line for character in "<>;@"):
            raise ValueError(f"lock entry is not one unconditional exact pin: {line}")
        name, version = line.split("==", 1)
        canonical = canonicalize_distribution_name(name)
        version = version.strip()
        if not canonical or not version or canonical in locked:
            raise ValueError(f"invalid or duplicate lock entry: {line}")
        locked[canonical] = version
    if not locked:
        raise ValueError(f"dependency lock is empty: {lock_path}")
    return locked


def verify_pdf_engine_runtime(pymupdf_module: Any | None = None) -> dict[str, str]:
    """Require the Windows binary to match the conveyed PDF-engine sources."""
    if pymupdf_module is None:
        import pymupdf as pymupdf_module

    actual = tuple(pymupdf_module.version[:2])
    if actual != EXPECTED_PDF_ENGINE:
        raise ValueError(
            "Windows PyMuPDF/MuPDF runtime does not match corresponding source: "
            f"{actual!r}; expected {EXPECTED_PDF_ENGINE!r}"
        )
    location = str(pymupdf_module.mupdf_location)
    if location != EXPECTED_MUPDF_LOCATION:
        raise ValueError(
            "Windows PyMuPDF build provenance is unstable or unexpected: "
            f"{location!r}; expected {EXPECTED_MUPDF_LOCATION!r}"
        )
    return {
        "pymupdf": actual[0],
        "mupdf": actual[1],
        "mupdf_location": location,
    }


def verify_environment(root: Path) -> dict[str, object]:
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    if sys.platform != "win32":
        raise ValueError(f"Windows build requires sys.platform == 'win32': {sys.platform}")
    if sys.version_info[:3] != EXPECTED_PYTHON:
        raise ValueError(
            "Windows build requires Python "
            f"{'.'.join(map(str, EXPECTED_PYTHON))}; found "
            f"{'.'.join(map(str, sys.version_info[:3]))}"
        )
    if struct.calcsize("P") != 8:
        raise ValueError("Windows build requires a 64-bit Python process")
    if platform.machine().lower() not in {"amd64", "x86_64"}:
        raise ValueError(f"Windows build requires x64; found {platform.machine()!r}")

    project_name, project_version = project_metadata(root)
    if package_source_version(root) != project_version:
        raise ValueError("package and pyproject versions do not match")
    if Version(metadata.version(project_name)) != Version(project_version):
        raise ValueError("installed and source project versions do not match")

    lock_path = root / WINDOWS_LOCK_NAME
    locked = parse_lock(lock_path)
    mismatches: list[str] = []
    for name, expected in locked.items():
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            mismatches.append(f"{name}: missing")
            continue
        if installed != expected:
            mismatches.append(f"{name}: installed {installed}, expected {expected}")
    if mismatches:
        raise ValueError("installed dependency mismatch:\n- " + "\n- ".join(mismatches))

    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    declared_runtime: set[str] = set()
    for requirement in project["project"]["dependencies"]:
        name = re.split(r"[<>=!~;\[]", requirement, maxsplit=1)[0].strip()
        declared_runtime.add(canonicalize_name(name))
    missing_runtime = sorted(declared_runtime - set(locked))
    if missing_runtime:
        raise ValueError(f"Windows lock omits runtime dependencies: {missing_runtime}")
    if locked.get("pyinstaller") != "6.21.0":
        raise ValueError("Windows lock must pin PyInstaller 6.21.0")
    pdf_engine = verify_pdf_engine_runtime()

    result = subprocess.run(
        [sys.executable, "-m", "pip", "check"],
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise ValueError(f"pip check failed:\n{result.stdout}")

    return {
        "python": platform.python_version(),
        "architecture": platform.machine(),
        "project": project_name,
        "version": project_version,
        "lock_sha256": sha256_file(lock_path),
        "locked_distributions": len(locked),
        "pdf_engine": pdf_engine,
    }


def parse_wheel_filename_bootstrap(
    filename: str,
) -> tuple[str, str, frozenset[str]]:
    """Parse the security-relevant wheel fields before dependencies exist.

    Wheel distribution, version, build, and compatibility-tag components
    cannot contain ``-`` after wheel escaping, so splitting from the right is
    unambiguous. The installed, locked ``packaging`` parser independently
    checks the same fields later in the workflow.
    """
    if not filename.casefold().endswith(".whl"):
        raise ValueError(f"not a wheel filename: {filename}")
    stem = filename[:-4]
    try:
        prefix, python_tag, abi_tag, platform_tag = stem.rsplit("-", 3)
    except ValueError as exc:
        raise ValueError(f"invalid wheel filename: {filename}") from exc

    prefix_parts = prefix.split("-")
    if len(prefix_parts) not in {2, 3}:
        raise ValueError(f"invalid wheel filename prefix: {filename}")
    distribution, version = prefix_parts[:2]
    if not _WHEEL_DISTRIBUTION_PATTERN.fullmatch(distribution):
        raise ValueError(f"invalid wheel distribution component: {filename}")
    if not _WHEEL_VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"invalid wheel version component: {filename}")
    if len(prefix_parts) == 3 and not _WHEEL_BUILD_PATTERN.fullmatch(
        prefix_parts[2]
    ):
        raise ValueError(f"invalid wheel build component: {filename}")
    for label, value in (
        ("Python", python_tag),
        ("ABI", abi_tag),
        ("platform", platform_tag),
    ):
        if not _WHEEL_TAG_PATTERN.fullmatch(value):
            raise ValueError(f"invalid wheel {label} tag: {filename}")

    return (
        canonicalize_distribution_name(distribution),
        version,
        frozenset(platform_tag.split(".")),
    )


def parse_wheel_filename_with_packaging(
    filename: str,
) -> tuple[str, str, frozenset[str]]:
    """Parse a wheel with the installed, locked packaging implementation."""
    try:
        from packaging.utils import canonicalize_name, parse_wheel_filename
    except ModuleNotFoundError as exc:
        raise ValueError(
            "the locked packaging parser is required for this wheelhouse check"
        ) from exc

    name, wheel_version, _build, tags = parse_wheel_filename(
        filename,
        validate_order=True,
    )
    return (
        str(canonicalize_name(name)),
        str(wheel_version),
        frozenset(tag.platform for tag in tags),
    )


def verify_locked_packaging_parser(locked: dict[str, str]) -> str:
    expected = locked.get("packaging")
    if expected is None:
        raise ValueError(
            "dependency lock must pin packaging for strict wheel validation"
        )
    try:
        installed = metadata.version("packaging")
    except metadata.PackageNotFoundError as exc:
        raise ValueError(
            "the locked packaging parser is not installed"
        ) from exc
    if installed != expected:
        raise ValueError(
            "installed packaging parser does not match the dependency lock: "
            f"installed {installed}, expected {expected}"
        )
    return installed


def wheelhouse_inventory_bytes(
    wheelhouse: Path,
    lock_path: Path,
    *,
    require_packaging: bool = False,
) -> bytes:
    locked = parse_lock(lock_path)
    if require_packaging:
        verify_locked_packaging_parser(locked)
    entries = sorted(
        wheelhouse.iterdir(),
        key=lambda path: path.name.casefold(),
    )
    unsupported_entries = [
        path.name
        for path in entries
        if path.is_symlink() or not path.is_file()
    ]
    if unsupported_entries:
        raise ValueError(
            "wheelhouse contains non-regular entries: "
            f"{unsupported_entries}"
        )
    wheels = entries
    if not wheels:
        raise ValueError(f"wheelhouse is empty: {wheelhouse}")
    if len({path.name.casefold() for path in wheels}) != len(wheels):
        raise ValueError("wheelhouse contains case-insensitive filename collisions")
    unexpected = [path.name for path in wheels if path.suffix.lower() != ".whl"]
    if unexpected:
        raise ValueError(f"wheelhouse contains non-wheel files: {unexpected}")

    found: dict[str, str] = {}
    for wheel in wheels:
        canonical, version_text, platforms = parse_wheel_filename_bootstrap(
            wheel.name
        )
        if require_packaging:
            parsed_with_packaging = parse_wheel_filename_with_packaging(wheel.name)
            if parsed_with_packaging != (canonical, version_text, platforms):
                raise ValueError(
                    "bootstrap and locked packaging wheel parsers disagree: "
                    f"{wheel.name}"
                )
        if canonical in found:
            raise ValueError(f"wheelhouse contains duplicate distribution: {canonical}")
        found[canonical] = version_text
        if not platforms <= {"any", "win_amd64"}:
            raise ValueError(
                f"wheel is not Windows x64/pure Python: {wheel.name} ({platforms})"
            )

    if found != locked:
        missing = sorted(set(locked) - set(found))
        extra = sorted(set(found) - set(locked))
        wrong = sorted(
            name
            for name in set(found) & set(locked)
            if found[name] != locked[name]
        )
        raise ValueError(
            "wheelhouse does not exactly implement the lock; "
            f"missing={missing}, extra={extra}, wrong_versions={wrong}"
        )

    lines = [f"{sha256_file(path)}  {path.name}\n" for path in wheels]
    return "".join(lines).encode("utf-8")


def verify_or_write_wheelhouse_inventory(
    wheelhouse: Path,
    lock_path: Path,
    inventory: Path,
    *,
    check: bool,
    require_packaging: bool = False,
) -> None:
    expected = wheelhouse_inventory_bytes(
        wheelhouse,
        lock_path,
        require_packaging=require_packaging,
    )
    if check:
        if not inventory.is_file() or inventory.read_bytes() != expected:
            raise ValueError("wheelhouse SHA-256 inventory is missing or stale")
    else:
        write_bytes_atomic(inventory, expected)


def verify_ico_structure(path: Path) -> None:
    data = path.read_bytes()
    if len(data) < 6:
        raise ValueError(f"ICO is truncated: {path}")
    reserved, image_type, count = struct.unpack_from("<HHH", data)
    if (reserved, image_type) != (0, 1) or count < 7:
        raise ValueError(f"ICO does not contain a multi-resolution icon set: {path}")
    expected_offset = 6 + count * 16
    sizes: list[int] = []
    for index in range(count):
        values = struct.unpack_from("<BBBBHHII", data, 6 + index * 16)
        raw_width, raw_height, colors, entry_reserved, planes, bits, length, offset = (
            values
        )
        width = 256 if raw_width == 0 else raw_width
        height = 256 if raw_height == 0 else raw_height
        if width != height or (colors, entry_reserved, planes, bits) != (0, 0, 1, 32):
            raise ValueError(f"ICO entry has unexpected metadata: {path}")
        if offset != expected_offset or offset + length > len(data):
            raise ValueError(f"ICO payload table is invalid: {path}")
        payload = data[offset : offset + length]
        if not payload.startswith(b"\x89PNG\r\n\x1a\n") or len(payload) < 24:
            raise ValueError(f"ICO entry is not a valid PNG resource: {path}")
        png_width, png_height = struct.unpack_from(">II", payload, 16)
        if (png_width, png_height) != (width, height):
            raise ValueError(f"ICO PNG dimensions do not match its directory: {path}")
        sizes.append(width)
        expected_offset = offset + length
    if sizes != sorted(sizes) or len(sizes) != len(set(sizes)) or sizes[-1] != 256:
        raise ValueError(f"ICO slots are incomplete or unordered: {sizes}")
    if expected_offset != len(data):
        raise ValueError(f"ICO contains trailing bytes: {path}")


def legal_file_map(root: Path) -> dict[Path, Path]:
    expected = {Path(name): root / name for name in LEGAL_DOCUMENTS}
    legal_root = root / "legal"
    for source in legal_root.rglob("*"):
        if source.is_file():
            expected[source.relative_to(legal_root)] = source
    return expected


def verify_bundled_resources(root: Path, bundle: Path) -> dict[str, object]:
    internal = bundle / INTERNAL_DIRECTORY
    if not internal.is_dir():
        raise ValueError(f"PyInstaller internal directory is missing: {internal}")

    expected_assets = (
        "Rastrio-artwork-1024.png",
        "Rastrio.ico",
    )
    for name in expected_assets:
        source = root / "assets" / name
        bundled = internal / "assets" / name
        if not source.is_file() or not source.read_bytes():
            raise ValueError(f"source asset is missing or empty: {source}")
        if not bundled.is_file() or bundled.read_bytes() != source.read_bytes():
            raise ValueError(f"bundled asset is missing or differs: {bundled}")
    verify_ico_structure(root / "assets" / "Rastrio.ico")

    expected_legal = legal_file_map(root)
    legal_root = internal / "legal"
    for relative, source in expected_legal.items():
        bundled = legal_root / relative
        if not source.is_file() or not source.read_bytes():
            raise ValueError(f"source legal file is missing or empty: {source}")
        if not bundled.is_file() or bundled.read_bytes() != source.read_bytes():
            raise ValueError(f"bundled legal file is missing or differs: {relative}")
    actual_legal = {
        path.relative_to(legal_root)
        for path in legal_root.rglob("*")
        if path.is_file()
    }
    if actual_legal != set(expected_legal):
        raise ValueError("bundled legal directory contains missing or unexpected files")

    qwindows = list(internal.rglob("qwindows.dll"))
    qoffscreen = list(internal.rglob("qoffscreen.dll"))
    if len(qwindows) != 1 or not qwindows[0].read_bytes():
        raise ValueError(f"expected exactly one qwindows.dll, found {qwindows}")
    if len(qoffscreen) != 1 or not qoffscreen[0].read_bytes():
        raise ValueError(f"expected exactly one qoffscreen.dll, found {qoffscreen}")
    for plugin in (*qwindows, *qoffscreen):
        normalized = plugin.relative_to(internal).as_posix().casefold()
        if "pyside6/plugins/platforms/" not in normalized:
            raise ValueError(f"Qt platform plugin is in an unexpected path: {plugin}")

    return {
        "legal_files": len(expected_legal),
        "qwindows": qwindows[0].relative_to(bundle).as_posix(),
        "qoffscreen": qoffscreen[0].relative_to(bundle).as_posix(),
    }


def _resource_payloads(pe: Any, resource_id: int) -> list[bytes]:
    payloads: list[bytes] = []
    resources = getattr(pe, "DIRECTORY_ENTRY_RESOURCE", None)
    if resources is None:
        return payloads
    for type_entry in resources.entries:
        if type_entry.id != resource_id or not hasattr(type_entry, "directory"):
            continue
        for name_entry in type_entry.directory.entries:
            if not hasattr(name_entry, "directory"):
                continue
            for language_entry in name_entry.directory.entries:
                data_entry = getattr(language_entry, "data", None)
                if data_entry is None:
                    continue
                data = data_entry.struct
                payloads.append(pe.get_data(data.OffsetToData, data.Size))
    return payloads


def _decode_pe_value(value: object) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").rstrip("\x00")
    return str(value).rstrip("\x00")


def _walk_objects(value: object):  # type: ignore[no-untyped-def]
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from _walk_objects(item)
    else:
        yield value


def pe_version_strings(pe: Any) -> dict[str, str]:
    strings: dict[str, str] = {}
    for value in _walk_objects(getattr(pe, "FileInfo", [])):
        for table in getattr(value, "StringTable", []):
            for key, item in table.entries.items():
                strings[_decode_pe_value(key)] = _decode_pe_value(item)
    return strings


def fixed_pe_version(pe: Any) -> str | None:
    fixed = getattr(pe, "VS_FIXEDFILEINFO", [])
    if len(fixed) != 1:
        return None
    item = fixed[0]
    parts = (
        item.FileVersionMS >> 16,
        item.FileVersionMS & 0xFFFF,
        item.FileVersionLS >> 16,
        item.FileVersionLS & 0xFFFF,
    )
    return ".".join(map(str, parts))


def inspect_native_binary(path: Path, relative_path: str) -> dict[str, object]:
    try:
        import pefile
    except ImportError as exc:
        raise ValueError("pefile is required to inventory Windows binaries") from exc

    try:
        pe = pefile.PE(str(path), fast_load=False)
    except pefile.PEFormatError as exc:
        raise ValueError(
            f"native-looking bundle file is not a valid PE image: {relative_path}"
        ) from exc
    try:
        machine = pe.FILE_HEADER.Machine
        if machine != EXPECTED_MACHINE:
            raise ValueError(
                f"native bundle file is not AMD64 ({machine:#x}): {relative_path}"
            )
        if pe.OPTIONAL_HEADER.Magic != EXPECTED_PE32_PLUS_MAGIC:
            raise ValueError(f"native bundle file is not PE32+: {relative_path}")

        suffix = path.suffix.casefold()
        is_dll = bool(pe.FILE_HEADER.Characteristics & 0x2000)
        if suffix == ".exe" and is_dll:
            raise ValueError(f".exe is marked as a DLL: {relative_path}")
        if suffix in {".dll", ".pyd"} and not is_dll:
            raise ValueError(f"{suffix} is not marked as a DLL: {relative_path}")

        subsystem_value = int(pe.OPTIONAL_HEADER.Subsystem)
        subsystem_names = {
            1: "Native",
            2: "Windows GUI",
            3: "Windows Console",
            7: "POSIX Console",
            9: "Windows CE GUI",
            10: "EFI Application",
            11: "EFI Boot Service Driver",
            12: "EFI Runtime Driver",
            13: "EFI ROM",
            14: "Xbox",
            16: "Windows Boot Application",
        }
        kind = {
            ".exe": "application",
            ".dll": "dynamic-library",
            ".pyd": "python-extension",
        }[suffix]
        return {
            "path": relative_path,
            "kind": kind,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "machine": "AMD64",
            "machine_value": f"0x{machine:04x}",
            "pe32_plus": True,
            "subsystem": subsystem_names.get(
                subsystem_value,
                f"Unknown ({subsystem_value})",
            ),
            "subsystem_value": subsystem_value,
            "file_version": fixed_pe_version(pe),
        }
    finally:
        pe.close()


def validate_native_requirements(inventory: list[dict[str, object]]) -> None:
    paths = [str(item["path"]).casefold() for item in inventory]

    def has(predicate):  # type: ignore[no-untyped-def]
        return any(predicate(path) for path in paths)

    requirements = {
        "Rastrio application": lambda path: path == "rastrio.exe",
        "CPython 3.14 runtime": lambda path: path.endswith("/python314.dll"),
        "PyMuPDF native extension": lambda path: (
            path.endswith("/_mupdf.pyd")
            or ("/pymupdf/" in path and path.endswith(".pyd"))
        ),
        "PySide6 QtCore extension": lambda path: (
            "/pyside6/" in path
            and Path(path).name.startswith("qtcore")
            and path.endswith(".pyd")
        ),
        "PySide6 QtGui extension": lambda path: (
            "/pyside6/" in path
            and Path(path).name.startswith("qtgui")
            and path.endswith(".pyd")
        ),
        "PySide6 QtWidgets extension": lambda path: (
            "/pyside6/" in path
            and Path(path).name.startswith("qtwidgets")
            and path.endswith(".pyd")
        ),
        "Shiboken6 native component": lambda path: (
            "shiboken6" in path and path.endswith((".dll", ".pyd"))
        ),
        "Qt6Core runtime": lambda path: Path(path).name == "qt6core.dll",
        "Qt6Gui runtime": lambda path: Path(path).name == "qt6gui.dll",
        "Qt6Widgets runtime": lambda path: Path(path).name == "qt6widgets.dll",
        "Pillow imaging extension": lambda path: (
            "/pil/_imaging" in path and path.endswith(".pyd")
        ),
        "Qt Windows platform plugin": lambda path: (
            Path(path).name == "qwindows.dll"
            and "/plugins/platforms/" in path
        ),
        "Qt offscreen platform plugin": lambda path: (
            Path(path).name == "qoffscreen.dll"
            and "/plugins/platforms/" in path
        ),
    }
    missing = sorted(label for label, predicate in requirements.items() if not has(predicate))
    if missing:
        raise ValueError("Windows bundle omits required native components: " + ", ".join(missing))


def native_binary_inventory(bundle: Path) -> list[dict[str, object]]:
    candidates = sorted(
        (
            path
            for path in bundle.rglob("*")
            if path.is_file() and path.suffix.casefold() in {".exe", ".dll", ".pyd"}
        ),
        key=lambda path: (
            path.relative_to(bundle).as_posix().casefold(),
            path.relative_to(bundle).as_posix(),
        ),
    )
    if not candidates:
        raise ValueError("Windows bundle contains no native binaries")
    inventory = [
        inspect_native_binary(path, path.relative_to(bundle).as_posix())
        for path in candidates
    ]
    validate_native_requirements(inventory)
    return inventory


def verify_pe(executable: Path, expected_version: str) -> dict[str, object]:
    try:
        import pefile
    except ImportError as exc:
        raise ValueError("pefile is required to inspect the Windows executable") from exc

    # Parse the resource directory exactly once below.  With fast_load=False,
    # pefile performs a full load here and appends the same version records
    # again when parse_data_directories() is called explicitly.
    pe = pefile.PE(str(executable), fast_load=True)
    try:
        if pe.FILE_HEADER.Machine != EXPECTED_MACHINE:
            raise ValueError(f"Rastrio.exe is not AMD64: {pe.FILE_HEADER.Machine:#x}")
        if pe.OPTIONAL_HEADER.Magic != EXPECTED_PE32_PLUS_MAGIC:
            raise ValueError("Rastrio.exe is not a PE32+ executable")
        if pe.OPTIONAL_HEADER.Subsystem != EXPECTED_GUI_SUBSYSTEM:
            raise ValueError("Rastrio.exe is not linked as a Windows GUI application")
        section_names = {
            section.Name.rstrip(b"\x00").decode("ascii", errors="replace").upper()
            for section in pe.sections
        }
        if any(name.startswith("UPX") for name in section_names):
            raise ValueError("Rastrio.exe contains UPX sections")

        pe.parse_data_directories(
            directories=[
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"],
            ]
        )
        resource_directory = getattr(pe, "DIRECTORY_ENTRY_RESOURCE", None)
        if resource_directory is None:
            raise ValueError("Rastrio.exe has no PE resource directory")
        resource_ids = {
            entry.id
            for entry in resource_directory.entries
            if entry.id is not None
        }
        if not {3, 14, 16, 24} <= resource_ids:
            raise ValueError(
                "Rastrio.exe is missing icon, version, or manifest PE resources"
            )

        fixed = getattr(pe, "VS_FIXEDFILEINFO", [])
        if len(fixed) != 1:
            raise ValueError("Rastrio.exe must contain exactly one fixed version record")
        item = fixed[0]
        fixed_version = (
            item.FileVersionMS >> 16,
            item.FileVersionMS & 0xFFFF,
            item.FileVersionLS >> 16,
            item.FileVersionLS & 0xFFFF,
        )
        if fixed_version != numeric_version(expected_version):
            raise ValueError(
                f"unexpected fixed PE version: {fixed_version}, "
                f"expected {numeric_version(expected_version)}"
            )
        strings = pe_version_strings(pe)
        expected_strings = {
            "FileDescription": "Rastrio PDF to PowerPoint converter",
            "FileVersion": expected_version,
            "InternalName": "Rastrio",
            "OriginalFilename": EXECUTABLE_NAME,
            "ProductName": APP_NAME,
            "ProductVersion": expected_version,
        }
        for key, expected in expected_strings.items():
            if strings.get(key) != expected:
                raise ValueError(
                    f"unexpected PE version string {key}: {strings.get(key)!r}"
                )

        manifests = _resource_payloads(pe, 24)
        if len(manifests) != 1:
            raise ValueError(f"expected one embedded manifest, found {len(manifests)}")
        manifest = manifests[0].decode("utf-8-sig", errors="strict")
        compact = re.sub(r"\s+", "", manifest).casefold()
        required_fragments = (
            'requestedexecutionlevellevel="asinvoker"uiaccess="false"',
            ">permonitorv2</dpiawareness>",
            ">true</longpathaware>",
        )
        if any(fragment not in compact for fragment in required_fragments):
            raise ValueError("embedded manifest lacks asInvoker/DPI/long-path settings")
        if "requireadministrator" in compact or "highestavailable" in compact:
            raise ValueError("embedded manifest requests elevated privileges")

        return {
            "machine": "AMD64",
            "subsystem": "Windows GUI",
            "pe_version": ".".join(map(str, fixed_version)),
            "manifest": "asInvoker, PerMonitorV2, longPathAware",
            "icon_resource": "present",
            "upx": False,
        }
    finally:
        pe.close()


def validate_self_test_report(path: Path, expected_version: str) -> dict[str, str]:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"self-test report is missing or invalid: {path}") from exc
    if not isinstance(report, dict):
        raise ValueError("self-test report must be a JSON object")
    keys = set(report)
    if not SELF_TEST_KEYS <= keys or not keys <= SELF_TEST_KEYS | OPTIONAL_SELF_TEST_KEYS:
        raise ValueError(f"self-test report keys are invalid: {sorted(keys)}")
    if report.get("status") == "failed":
        if not isinstance(report.get("error"), str) or not report["error"].strip():
            raise ValueError("failed self-test report must include a diagnostic error")
    elif "error" in report:
        raise ValueError("successful self-test report must not include error")
    expected = {
        "version": expected_version,
        "platform": "win32",
        "pdf": "passed",
        "gui": "passed",
        "status": "passed",
    }
    for key, value in expected.items():
        if report.get(key) != value:
            raise ValueError(
                f"unexpected self-test report {key}: {report.get(key)!r}"
            )
    return {key: str(value) for key, value in report.items()}


def run_self_test(executable: Path, expected_version: str, temporary: Path) -> dict[str, str]:
    report = temporary / "self-test-report.json"
    report.unlink(missing_ok=True)
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    try:
        result = subprocess.run(
            [
                str(executable),
                "--self-test",
                "--self-test-report",
                str(report),
            ],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=environment,
            timeout=240,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("packaged self-test timed out after 240 seconds") from exc
    if result.returncode != 0:
        diagnostic = ""
        if report.is_file():
            with suppress(OSError):
                diagnostic = f": {report.read_text(encoding='utf-8')}"
        raise ValueError(
            f"packaged self-test exited with {result.returncode}{diagnostic}"
        )
    return validate_self_test_report(report, expected_version)


def verify_bundle(
    root: Path,
    bundle: Path,
    expected_version: str,
    *,
    run_packaged_self_test: bool,
) -> dict[str, object]:
    root = root.resolve()
    bundle = bundle.resolve()
    executable = bundle / EXECUTABLE_NAME
    if not bundle.is_dir() or not executable.is_file() or not executable.read_bytes():
        raise ValueError(f"Windows onedir bundle is incomplete: {bundle}")
    if any(path.is_symlink() for path in bundle.rglob("*")):
        raise ValueError("Windows bundle must not contain symlinks")
    root_entries = {path.name for path in bundle.iterdir()}
    if root_entries != {EXECUTABLE_NAME, INTERNAL_DIRECTORY}:
        raise ValueError(f"unexpected onedir root layout: {sorted(root_entries)}")
    if any(path.name.casefold() == "upx.exe" for path in bundle.rglob("*")):
        raise ValueError("Windows bundle contains UPX")

    project_name, source_version = project_metadata(root)
    del project_name
    if source_version != expected_version or package_source_version(root) != expected_version:
        raise ValueError("source version does not match requested Windows package version")

    resources = verify_bundled_resources(root, bundle)
    pe = verify_pe(executable, expected_version)
    native_inventory = native_binary_inventory(bundle)
    self_test: dict[str, str] | None = None
    if run_packaged_self_test:
        with tempfile.TemporaryDirectory(prefix="Rastrio-self-test-") as temporary:
            self_test = run_self_test(
                executable,
                expected_version,
                Path(temporary),
            )

    files = [path for path in bundle.rglob("*") if path.is_file()]
    result: dict[str, object] = {
        "application": APP_NAME,
        "version": expected_version,
        "target": "Windows-x64",
        "bundle_files": len(files),
        "bundle_bytes": sum(path.stat().st_size for path in files),
        "executable_sha256": sha256_file(executable),
        "resources": resources,
        "pe": pe,
        "native_binary_inventory": native_inventory,
        "native_binary_count": len(native_inventory),
        "native_binary_bytes": sum(
            int(item["bytes"]) for item in native_inventory
        ),
        "status": "passed",
    }
    if self_test is not None:
        result["self_test"] = self_test
    return result


def zip_info(name: str, *, directory: bool, executable: bool = False) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIMESTAMP)
    info.create_system = 3
    info.compress_type = zipfile.ZIP_DEFLATED
    mode = 0o755 if directory or executable else 0o644
    file_type = stat.S_IFDIR if directory else stat.S_IFREG
    info.external_attr = (file_type | mode) << 16
    if directory:
        info.external_attr |= 0x10
    return info


def create_archive(bundle: Path, destination: Path, version: str) -> None:
    bundle = bundle.resolve()
    if bundle.name != APP_NAME:
        raise ValueError(f"bundle directory must be named {APP_NAME}: {bundle}")
    archive_root = archive_root_name(version)
    entries = sorted(
        bundle.rglob("*"),
        key=lambda path: (
            path.relative_to(bundle).as_posix().casefold(),
            path.relative_to(bundle).as_posix(),
        ),
    )
    if any(path.is_symlink() for path in entries):
        raise ValueError("Windows archive must not contain symlinks")
    casefolded = [
        path.relative_to(bundle).as_posix().casefold() for path in entries
    ]
    if len(casefolded) != len(set(casefolded)):
        raise ValueError("bundle contains case-insensitive path collisions")

    destination = destination.expanduser().absolute()
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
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
                zip_info(f"{archive_root}/", directory=True),
                b"",
                compresslevel=9,
            )
            for path in entries:
                relative = path.relative_to(bundle).as_posix()
                name = f"{archive_root}/{relative}"
                if path.is_dir():
                    archive.writestr(
                        zip_info(f"{name}/", directory=True),
                        b"",
                        compresslevel=9,
                    )
                elif path.is_file():
                    archive.writestr(
                        zip_info(
                            name,
                            directory=False,
                            executable=path.name == EXECUTABLE_NAME,
                        ),
                        path.read_bytes(),
                        compresslevel=9,
                    )
                else:
                    raise ValueError(f"unsupported bundle entry: {path}")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def verify_archive_members(archive_path: Path, expected_root: str) -> None:
    with zipfile.ZipFile(archive_path) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if not names or names[0] != f"{expected_root}/":
            raise ValueError(
                f"Windows ZIP does not begin with the exact root {expected_root}/"
            )
        if len(names) != len(set(names)) or len({name.casefold() for name in names}) != len(
            names
        ):
            raise ValueError("Windows ZIP contains duplicate or colliding paths")
        for info in infos:
            name = info.filename
            pure = PurePosixPath(name)
            if (
                "\\" in name
                or pure.is_absolute()
                or not pure.parts
                or pure.parts[0] != expected_root
                or any(part in {"", ".", ".."} for part in pure.parts)
                or ":" in pure.parts[0]
            ):
                raise ValueError(f"unsafe Windows ZIP member: {name!r}")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f"Windows ZIP contains a symlink: {name}")
            if info.flag_bits & 0x1:
                raise ValueError(f"Windows ZIP contains an encrypted member: {name}")
            if info.date_time != FIXED_ZIP_TIMESTAMP:
                raise ValueError(f"Windows ZIP timestamp is not deterministic: {name}")
        bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"Windows ZIP CRC validation failed: {bad}")


def verify_archive(
    root: Path,
    archive_path: Path,
    expected_version: str,
    *,
    run_packaged_self_test: bool,
) -> dict[str, object]:
    expected_name = f"{APP_NAME}-{expected_version}-Windows-x64.zip"
    if archive_path.name != expected_name:
        raise ValueError(
            f"unexpected Windows archive name: {archive_path.name}; expected {expected_name}"
        )
    archive_root = archive_root_name(expected_version)
    verify_archive_members(archive_path, archive_root)
    with tempfile.TemporaryDirectory(prefix="Rastrio-Windows-extract-") as temporary:
        extraction_root = Path(temporary)
        with zipfile.ZipFile(archive_path) as archive:
            archive.extractall(extraction_root)
        bundle_result = verify_bundle(
            root,
            extraction_root / archive_root,
            expected_version,
            run_packaged_self_test=run_packaged_self_test,
        )
    return {
        **bundle_result,
        "archive": archive_path.name,
        "archive_sha256": sha256_file(archive_path),
        "archive_bytes": archive_path.stat().st_size,
        "verified_after_fresh_extraction": True,
    }


def write_checksum(archive_path: Path, destination: Path) -> None:
    data = f"{sha256_file(archive_path)}  {archive_path.name}\n".encode("ascii")
    write_bytes_atomic(destination, data)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    environment = subparsers.add_parser("check-environment")
    environment.add_argument("root", type=Path)

    wheelhouse = subparsers.add_parser("wheelhouse-inventory")
    wheelhouse.add_argument("wheelhouse", type=Path)
    wheelhouse.add_argument("lock", type=Path)
    wheelhouse.add_argument("inventory", type=Path)
    wheelhouse.add_argument("--check", action="store_true")
    wheelhouse.add_argument("--require-packaging", action="store_true")

    bundle = subparsers.add_parser("check-bundle")
    bundle.add_argument("root", type=Path)
    bundle.add_argument("bundle", type=Path)
    bundle.add_argument("--version", required=True)
    bundle.add_argument("--run-self-test", action="store_true")
    bundle.add_argument("--report", type=Path)

    package = subparsers.add_parser("create-archive")
    package.add_argument("bundle", type=Path)
    package.add_argument("archive", type=Path)
    package.add_argument("--version", required=True)

    archive = subparsers.add_parser("check-archive")
    archive.add_argument("root", type=Path)
    archive.add_argument("archive", type=Path)
    archive.add_argument("--version", required=True)
    archive.add_argument("--run-self-test", action="store_true")
    archive.add_argument("--report", type=Path)

    checksum = subparsers.add_parser("write-checksum")
    checksum.add_argument("archive", type=Path)
    checksum.add_argument("destination", type=Path)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        if args.command == "check-environment":
            result = verify_environment(args.root.resolve())
            print(json.dumps(result, sort_keys=True))
        elif args.command == "wheelhouse-inventory":
            verify_or_write_wheelhouse_inventory(
                args.wheelhouse.resolve(),
                args.lock.resolve(),
                args.inventory.expanduser().absolute(),
                check=args.check,
                require_packaging=args.require_packaging,
            )
            action = "verified" if args.check else "written"
            print(f"Wheelhouse SHA-256 inventory {action}: {args.inventory}")
        elif args.command == "check-bundle":
            result = verify_bundle(
                args.root.resolve(),
                args.bundle.resolve(),
                args.version,
                run_packaged_self_test=args.run_self_test,
            )
            if args.report:
                write_json_atomic(args.report, result)
            print(json.dumps(result, sort_keys=True))
        elif args.command == "create-archive":
            create_archive(args.bundle, args.archive, args.version)
            verify_archive_members(args.archive, archive_root_name(args.version))
            print(f"Windows archive created: {args.archive}")
        elif args.command == "check-archive":
            result = verify_archive(
                args.root.resolve(),
                args.archive.resolve(),
                args.version,
                run_packaged_self_test=args.run_self_test,
            )
            if args.report:
                write_json_atomic(args.report, result)
            print(json.dumps(result, sort_keys=True))
        elif args.command == "write-checksum":
            write_checksum(args.archive.resolve(), args.destination)
            print(f"SHA-256 checksum written: {args.destination}")
        else:  # pragma: no cover - argparse enforces the subcommand
            raise AssertionError(args.command)
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile) as exc:
        print(f"Windows release verification failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
