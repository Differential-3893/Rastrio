#!/usr/bin/env python3
"""Create a deterministic multi-resolution Windows ICO from Rastrio artwork."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
from math import cos, pi, sin
import os
from pathlib import Path
import struct
import tempfile

from PIL import Image, ImageDraw

if __package__:
    from .make_app_icon import load_artwork
else:
    from make_app_icon import load_artwork


ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
ICON_HEADER = struct.Struct("<HHH")
ICON_ENTRY = struct.Struct("<BBBBHHII")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CANVAS_SIZE = 1024
WINDOWS_TILE_SIZE = 896
WINDOWS_TILE_OFFSET = (CANVAS_SIZE - WINDOWS_TILE_SIZE) // 2
SUPERELLIPSE_POWER = 5.0
SUPERSAMPLE = 4
CURVE_POINTS = 2048


def windows_icon_master(source: Path) -> Image.Image:
    """Use the shared artwork with slightly fuller Windows taskbar padding."""
    artwork = load_artwork(source)
    scaled_canvas = CANVAS_SIZE * SUPERSAMPLE
    center = scaled_canvas / 2
    radius = WINDOWS_TILE_SIZE * SUPERSAMPLE / 2
    mask = Image.new("L", (scaled_canvas, scaled_canvas), 0)
    points: list[tuple[int, int]] = []
    for index in range(CURVE_POINTS):
        angle = 2 * pi * index / CURVE_POINTS
        cosine = cos(angle)
        sine = sin(angle)
        x = center + radius * (1 if cosine >= 0 else -1) * (
            abs(cosine) ** (2 / SUPERELLIPSE_POWER)
        )
        y = center + radius * (1 if sine >= 0 else -1) * (
            abs(sine) ** (2 / SUPERELLIPSE_POWER)
        )
        points.append((round(x), round(y)))
    ImageDraw.Draw(mask).polygon(points, fill=255)
    mask = mask.resize((CANVAS_SIZE, CANVAS_SIZE), Image.Resampling.LANCZOS)

    tile = artwork.resize(
        (WINDOWS_TILE_SIZE, WINDOWS_TILE_SIZE),
        Image.Resampling.LANCZOS,
    )
    tile_mask = mask.crop(
        (
            WINDOWS_TILE_OFFSET,
            WINDOWS_TILE_OFFSET,
            WINDOWS_TILE_OFFSET + WINDOWS_TILE_SIZE,
            WINDOWS_TILE_OFFSET + WINDOWS_TILE_SIZE,
        )
    )
    master = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    master.paste(
        tile,
        (WINDOWS_TILE_OFFSET, WINDOWS_TILE_OFFSET),
        tile_mask,
    )
    alpha = master.getchannel("A")
    thresholded = alpha.point(lambda value: 255 if value >= 128 else 0)
    expected_bbox = (
        WINDOWS_TILE_OFFSET,
        WINDOWS_TILE_OFFSET,
        WINDOWS_TILE_OFFSET + WINDOWS_TILE_SIZE,
        WINDOWS_TILE_OFFSET + WINDOWS_TILE_SIZE,
    )
    if thresholded.getbbox() != expected_bbox:
        raise ValueError(
            f"Windows icon shape must occupy {expected_bbox}, "
            f"got {thresholded.getbbox()}"
        )
    return master


def icon_images(source: Path) -> dict[int, Image.Image]:
    master = windows_icon_master(source)
    return {
        size: (
            master.copy()
            if size == master.width
            else master.resize((size, size), Image.Resampling.LANCZOS)
        )
        for size in ICON_SIZES
    }


def png_bytes(image: Image.Image) -> bytes:
    output = BytesIO()
    image.save(output, "PNG", optimize=False, compress_level=9)
    return output.getvalue()


def make_ico(images: dict[int, Image.Image]) -> bytes:
    if tuple(images) != ICON_SIZES:
        raise ValueError("ICO image sizes do not match the required ordered slots")

    payloads = {size: png_bytes(images[size]) for size in ICON_SIZES}
    offset = ICON_HEADER.size + ICON_ENTRY.size * len(ICON_SIZES)
    entries: list[bytes] = []
    for size in ICON_SIZES:
        payload = payloads[size]
        dimension = 0 if size == 256 else size
        entries.append(
            ICON_ENTRY.pack(
                dimension,
                dimension,
                0,
                0,
                1,
                32,
                len(payload),
                offset,
            )
        )
        offset += len(payload)

    result = (
        ICON_HEADER.pack(0, 1, len(ICON_SIZES))
        + b"".join(entries)
        + b"".join(payloads[size] for size in ICON_SIZES)
    )
    validate_ico(result, images)
    return result


def validate_ico(data: bytes, expected_images: dict[int, Image.Image]) -> None:
    if len(data) < ICON_HEADER.size:
        raise ValueError("ICO header is truncated")
    reserved, image_type, count = ICON_HEADER.unpack_from(data)
    if (reserved, image_type, count) != (0, 1, len(ICON_SIZES)):
        raise ValueError("ICO header does not describe the required icon set")

    expected_offset = ICON_HEADER.size + ICON_ENTRY.size * count
    found_sizes: list[int] = []
    for index in range(count):
        entry_offset = ICON_HEADER.size + index * ICON_ENTRY.size
        (
            raw_width,
            raw_height,
            color_count,
            entry_reserved,
            planes,
            bit_count,
            byte_count,
            payload_offset,
        ) = ICON_ENTRY.unpack_from(data, entry_offset)
        width = 256 if raw_width == 0 else raw_width
        height = 256 if raw_height == 0 else raw_height
        if width != height:
            raise ValueError("ICO entry must be square")
        if (color_count, entry_reserved, planes, bit_count) != (0, 0, 1, 32):
            raise ValueError(f"ICO entry {width}px has unexpected metadata")
        if payload_offset != expected_offset:
            raise ValueError("ICO image payloads are not tightly ordered")
        payload_end = payload_offset + byte_count
        if payload_end > len(data):
            raise ValueError("ICO image payload is truncated")
        payload = data[payload_offset:payload_end]
        if not payload.startswith(PNG_SIGNATURE):
            raise ValueError(f"ICO entry {width}px is not PNG-compressed")
        try:
            with Image.open(BytesIO(payload)) as image:
                image.load()
                if image.format != "PNG" or image.size != (width, height):
                    raise ValueError(f"ICO entry {width}px has invalid PNG dimensions")
                if image.convert("RGBA").tobytes() != expected_images[width].tobytes():
                    raise ValueError(f"ICO entry {width}px differs from the artwork")
        except OSError as exc:
            raise ValueError(f"ICO entry {width}px contains an invalid PNG") from exc
        found_sizes.append(width)
        expected_offset = payload_end

    if tuple(found_sizes) != ICON_SIZES:
        raise ValueError(f"ICO slots differ: {found_sizes!r}")
    if expected_offset != len(data):
        raise ValueError("ICO file contains trailing bytes")


def write_atomic(destination: Path, data: bytes) -> None:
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="opaque 1024 x 1024 PNG artwork")
    parser.add_argument("destination", type=Path, help="output .ico path")
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify that destination already matches deterministic output",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = args.source.expanduser().resolve()
    destination = args.destination.expanduser().resolve()
    if destination.suffix.lower() != ".ico":
        raise SystemExit("destination must use the .ico extension")
    if source == destination:
        raise SystemExit("source and destination must be different files")

    try:
        images = icon_images(source)
        result = make_ico(images)
        if args.check:
            if not destination.is_file():
                raise ValueError(f"generated ICO is missing: {destination}")
            actual = destination.read_bytes()
            validate_ico(actual, images)
            if actual != result:
                raise ValueError(
                    "generated ICO is stale; rerun scripts/make_ico.py without --check"
                )
        else:
            write_atomic(destination, result)
            validate_ico(destination.read_bytes(), images)
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc

    action = "verified" if args.check else "generated"
    print(f"Windows icon {action}: {destination}")
    print("ICO slots: " + ", ".join(f"{size}x{size}" for size in ICON_SIZES))
    print(f"SHA-256: {sha256(result).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
