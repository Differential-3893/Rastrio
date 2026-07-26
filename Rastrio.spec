# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
import sys
import tomllib


root = Path(SPECPATH)
sys.path.insert(0, str(root / "scripts"))
from versioning import mac_bundle_versions


project_version = tomllib.loads(
    (root / "pyproject.toml").read_text(encoding="utf-8")
)["project"]["version"]
mac_short_version, mac_build_version = mac_bundle_versions(project_version)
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
    argv_emulation=False,
    target_arch="arm64",
    codesign_identity=None,
    entitlements_file=None,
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
app = BUNDLE(
    coll,
    name="Rastrio.app",
    icon=str(root / "assets" / "Rastrio.icns"),
    bundle_identifier="com.sangwonlee.rastrio",
    version=mac_short_version,
    info_plist={
        "CFBundleName": "Rastrio",
        "CFBundleDisplayName": "Rastrio",
        "NSPrincipalClass": "NSApplication",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "26.0",
        "CFBundleDevelopmentRegion": "en",
        "CFBundleLocalizations": ["en"],
        "CFBundleShortVersionString": mac_short_version,
        "CFBundleVersion": mac_build_version,
        "CFBundleDocumentTypes": [
            {
                "CFBundleTypeName": "PDF Document",
                "CFBundleTypeRole": "Viewer",
                "LSHandlerRank": "Alternate",
                "LSItemContentTypes": ["com.adobe.pdf"],
            }
        ],
    },
)
