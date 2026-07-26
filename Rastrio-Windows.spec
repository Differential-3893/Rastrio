# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir/windowed specification for Windows x64."""

import os
from pathlib import Path
import re
import tomllib


root = Path(SPECPATH)
project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
project_version = str(project["project"]["version"])


def numeric_version(value):
    parts = [int(part) for part in re.findall(r"\d+", value)[:4]]
    if not parts:
        raise ValueError(f"version cannot be represented in a PE resource: {value!r}")
    parts.extend([0] * (4 - len(parts)))
    if any(part > 65535 for part in parts):
        raise ValueError(f"version cannot be represented in a PE resource: {value!r}")
    return tuple(parts)


file_version = numeric_version(project_version)
metadata_directory = Path(
    os.environ.get(
        "RASTRIO_WINDOWS_METADATA_DIR",
        str(root / "build" / "windows-metadata"),
    )
)
metadata_directory.mkdir(parents=True, exist_ok=True)
version_file = metadata_directory / "Rastrio-version-info.txt"
version_file.write_text(
    f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={file_version!r},
    prodvers={file_version!r},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', 'Sangwon Lee'),
          StringStruct('FileDescription', 'Rastrio PDF to PowerPoint converter'),
          StringStruct('FileVersion', '{project_version}'),
          StringStruct('InternalName', 'Rastrio'),
          StringStruct('LegalCopyright', 'Copyright (c) 2026 Sangwon Lee'),
          StringStruct('OriginalFilename', 'Rastrio.exe'),
          StringStruct('ProductName', 'Rastrio'),
          StringStruct('ProductVersion', '{project_version}')
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""",
    encoding="utf-8",
    newline="\n",
)

legal_documents = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "PRIVACY.md",
    "SOURCE_OFFER.md",
)
legal_root = root / "legal"
legal_files = tuple(sorted(path for path in legal_root.rglob("*") if path.is_file()))

a = Analysis(
    [str(root / "app.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "assets" / "Rastrio-1024.png"), "assets"),
        (str(root / "assets" / "Rastrio-artwork-1024.png"), "assets"),
        (str(root / "assets" / "Rastrio.ico"), "assets"),
        *((str(root / document), "legal") for document in legal_documents),
        *(
            (
                str(path),
                str(Path("legal") / path.relative_to(legal_root).parent),
            )
            for path in legal_files
        ),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Rastrio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(root / "assets" / "Rastrio.ico"),
    version=str(version_file),
    manifest=str(root / "assets" / "Rastrio.exe.manifest"),
    contents_directory="_internal",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Rastrio",
)
