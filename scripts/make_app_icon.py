#!/usr/bin/env python3
"""Create a legacy macOS Dock icon master from full-bleed square artwork."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
from math import cos, pi, sin
import os
from pathlib import Path
import tempfile

from PIL import Image, ImageDraw


CANVAS_SIZE = 1024
TILE_SIZE = 824
TILE_OFFSET = (CANVAS_SIZE - TILE_SIZE) // 2
SUPERELLIPSE_POWER = 5.0
SUPERSAMPLE = 4
CURVE_POINTS = 2048
EXPECTED_SHAPE_BBOX = (
    TILE_OFFSET,
    TILE_OFFSET,
    TILE_OFFSET + TILE_SIZE,
    TILE_OFFSET + TILE_SIZE,
)


def load_artwork(source: Path) -> Image.Image:
    try:
        with Image.open(source) as opened:
            opened.load()
            if opened.format != "PNG":
                raise ValueError("artwork must be a PNG image")
            if opened.size != (CANVAS_SIZE, CANVAS_SIZE):
                raise ValueError(
                    f"artwork must be {CANVAS_SIZE} x {CANVAS_SIZE} pixels, "
                    f"got {opened.width} x {opened.height}"
                )
            if getattr(opened, "n_frames", 1) != 1:
                raise ValueError("animated PNG artwork is not supported")
            artwork = opened.convert("RGBA")
            if artwork.getchannel("A").getextrema() != (255, 255):
                raise ValueError("artwork must be fully opaque and full-bleed")
            return artwork
    except (OSError, ValueError) as exc:
        raise ValueError(f"invalid icon artwork {source}: {exc}") from exc


def superellipse_mask() -> Image.Image:
    scaled_canvas = CANVAS_SIZE * SUPERSAMPLE
    center = scaled_canvas / 2
    radius = TILE_SIZE * SUPERSAMPLE / 2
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
    return mask.resize(
        (CANVAS_SIZE, CANVAS_SIZE),
        Image.Resampling.LANCZOS,
    )


def shape_bbox(image: Image.Image) -> tuple[int, int, int, int] | None:
    alpha = image.convert("RGBA").getchannel("A")
    thresholded = alpha.point(lambda value: 255 if value >= 128 else 0)
    return thresholded.getbbox()


def make_icon_master(artwork: Image.Image) -> Image.Image:
    if artwork.size != (CANVAS_SIZE, CANVAS_SIZE):
        raise ValueError("artwork must be 1024 x 1024 pixels")
    if artwork.convert("RGBA").getchannel("A").getextrema() != (255, 255):
        raise ValueError("artwork must be fully opaque and full-bleed")

    tile = artwork.convert("RGBA").resize(
        (TILE_SIZE, TILE_SIZE),
        Image.Resampling.LANCZOS,
    )
    mask = superellipse_mask()
    tile_mask = mask.crop(
        (
            TILE_OFFSET,
            TILE_OFFSET,
            TILE_OFFSET + TILE_SIZE,
            TILE_OFFSET + TILE_SIZE,
        )
    )
    result = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    result.paste(tile, (TILE_OFFSET, TILE_OFFSET), tile_mask)
    validate_icon_master(result)
    return result


def validate_icon_master(image: Image.Image) -> None:
    if image.size != (CANVAS_SIZE, CANVAS_SIZE):
        raise ValueError("icon master must be 1024 x 1024 pixels")
    alpha = image.convert("RGBA").getchannel("A")
    if alpha.getextrema() != (0, 255):
        raise ValueError("icon master must contain opaque artwork and transparent margins")
    if shape_bbox(image) != EXPECTED_SHAPE_BBOX:
        raise ValueError(
            f"icon shape must occupy {EXPECTED_SHAPE_BBOX}, got {shape_bbox(image)}"
        )
    if any(
        alpha.getpixel(point) != 0
        for point in (
            (0, 0),
            (CANVAS_SIZE - 1, 0),
            (0, CANVAS_SIZE - 1),
            (CANVAS_SIZE - 1, CANVAS_SIZE - 1),
        )
    ):
        raise ValueError("icon master corners must be transparent")


def png_bytes(image: Image.Image) -> bytes:
    output = BytesIO()
    image.save(output, "PNG", optimize=False, compress_level=9)
    return output.getvalue()


def write_atomic(destination: Path, data: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        prefix=f"{destination.name}.tmp-",
        dir=destination.parent,
    )
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(data)
            output.flush()
            os.fchmod(output.fileno(), 0o644)
            os.fsync(output.fileno())
        os.replace(temp_path, destination)
    finally:
        temp_path.unlink(missing_ok=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="opaque 1024 x 1024 PNG artwork")
    parser.add_argument("destination", type=Path, help="masked 1024 x 1024 PNG")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = args.source.expanduser().resolve()
    destination = args.destination.expanduser().resolve()
    if destination.suffix.lower() != ".png":
        raise SystemExit("destination must use the .png extension")
    if source == destination:
        raise SystemExit("source and destination must be different files")

    try:
        master = make_icon_master(load_artwork(source))
        data = png_bytes(master)
        write_atomic(destination, data)
        with Image.open(destination) as written:
            written.load()
            validate_icon_master(written)
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc

    print(f"Dock icon master generated: {destination}")
    print(f"Visible shape: {TILE_SIZE} x {TILE_SIZE} pixels")
    print(f"SHA-256: {sha256(data).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
