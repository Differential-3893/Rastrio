#!/usr/bin/env python3
"""Release-version transforms required by platform bundle metadata."""

from __future__ import annotations

import re
import sys


_RAW_VERSION_PATTERN = re.compile(
    r"(?P<major>0|[1-9][0-9]*)\."
    r"(?P<minor>0|[1-9][0-9]*)\."
    r"(?P<patch>0|[1-9][0-9]*)"
    r"(?:-(?P<stage>alpha|beta|rc)\.(?P<number>0|[1-9][0-9]*))?"
)
_STAGE_OFFSETS = {
    "alpha": 100,
    "beta": 200,
    "rc": 300,
}
_STABLE_OFFSET = 900
_MAX_PRERELEASE_NUMBER = 99


def mac_bundle_versions(raw_version: str) -> tuple[str, str]:
    """Return Apple's three-component marketing and numeric build versions."""
    match = _RAW_VERSION_PATTERN.fullmatch(raw_version)
    if match is None:
        raise ValueError(
            "release version must be MAJOR.MINOR.PATCH or "
            "MAJOR.MINOR.PATCH-(alpha|beta|rc).NUMBER"
        )

    major = int(match.group("major"))
    minor = int(match.group("minor"))
    patch = int(match.group("patch"))
    stage = match.group("stage")
    number_text = match.group("number")
    if stage is None:
        stage_value = _STABLE_OFFSET
    else:
        assert number_text is not None
        prerelease_number = int(number_text)
        if not 1 <= prerelease_number <= _MAX_PRERELEASE_NUMBER:
            raise ValueError("prerelease number must be between 1 and 99")
        stage_value = _STAGE_OFFSETS[stage] + prerelease_number

    short_version = f"{major}.{minor}.{patch}"
    build_version = f"{major}.{minor}.{patch * 1000 + stage_value}"
    return short_version, build_version


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: versioning.py RAW_VERSION")
    try:
        short_version, build_version = mac_bundle_versions(sys.argv[1])
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(f"{short_version}\t{build_version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
