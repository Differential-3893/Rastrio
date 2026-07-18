from __future__ import annotations

import plistlib
import re
import subprocess
import sys
from pathlib import Path


VERSION_PATTERN = re.compile(r"^\s*(?:minos|version)\s+([0-9]+(?:\.[0-9]+){0,2})\s*$")
TARGET_ARCHITECTURE = "arm64"


def version_tuple(value: str) -> tuple[int, int, int]:
    parts = [int(part) for part in value.split(".")]
    return tuple((parts + [0, 0, 0])[:3])  # type: ignore[return-value]


def is_mach_o(path: Path) -> bool:
    result = subprocess.run(
        ["/usr/bin/file", "-b", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return "Mach-O" in result.stdout


def parse_minimum_versions(output: str) -> list[str]:
    versions: list[str] = []
    active_command: str | None = None
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith("cmd "):
            active_command = stripped.removeprefix("cmd ")
            continue
        if active_command not in {"LC_BUILD_VERSION", "LC_VERSION_MIN_MACOSX"}:
            continue
        match = VERSION_PATTERN.match(line)
        if match:
            versions.append(match.group(1))
            active_command = None
    return versions


def minimum_versions(path: Path) -> list[str]:
    result = subprocess.run(
        ["/usr/bin/otool", "-l", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return parse_minimum_versions(result.stdout)


def parse_architectures(output: str) -> tuple[str, ...]:
    return tuple(part for part in output.split() if part)


def architectures(path: Path) -> tuple[str, ...]:
    result = subprocess.run(
        ["/usr/bin/lipo", "-archs", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return parse_architectures(result.stdout)


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: check_macos_compat.py APP_PATH", file=sys.stderr)
        return 2

    app_path = Path(sys.argv[1]).resolve()
    plist_path = app_path / "Contents" / "Info.plist"
    with plist_path.open("rb") as stream:
        plist = plistlib.load(stream)

    declared = str(plist.get("LSMinimumSystemVersion", ""))
    if not declared:
        print("Info.plist does not contain LSMinimumSystemVersion.", file=sys.stderr)
        return 1
    declared_tuple = version_tuple(declared)

    incompatible: list[tuple[Path, str]] = []
    wrong_architecture: list[tuple[Path, tuple[str, ...]]] = []
    checked = 0
    highest = "0.0"
    for path in app_path.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        try:
            if not is_mach_o(path):
                continue
            file_architectures = architectures(path)
            versions = minimum_versions(path)
        except subprocess.CalledProcessError as exc:
            print(f"Mach-O inspection failed: {path}\n{exc}", file=sys.stderr)
            return 1

        checked += 1
        if file_architectures != (TARGET_ARCHITECTURE,):
            wrong_architecture.append(
                (path.relative_to(app_path), file_architectures)
            )
        for version in versions:
            if version_tuple(version) > version_tuple(highest):
                highest = version
            if version_tuple(version) > declared_tuple:
                incompatible.append((path.relative_to(app_path), version))

    if checked == 0:
        print("App bundle does not contain any Mach-O files.", file=sys.stderr)
        return 1

    if wrong_architecture:
        print(
            f"Mach-O files must contain only {TARGET_ARCHITECTURE}:",
            file=sys.stderr,
        )
        for path, found in wrong_architecture[:30]:
            description = ", ".join(found) if found else "no architecture reported"
            print(f"- {path}: {description}", file=sys.stderr)
        return 1

    if incompatible:
        print(
            f"Mach-O files require a newer macOS than Info.plist {declared}:",
            file=sys.stderr,
        )
        for path, version in incompatible[:30]:
            print(f"- {path}: macOS {version}", file=sys.stderr)
        return 1

    print(
        f"macOS compatibility: Info.plist {declared}, "
        f"highest Mach-O minimum {highest}, files checked {checked}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
