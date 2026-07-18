#!/usr/bin/env python3
"""Build a deterministic macOS ICNS file from a 1024 x 1024 PNG master."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import struct
import tempfile

from PIL import Image


MASTER_SIZE = (1024, 1024)
ICON_SIZES = (16, 32, 64, 128, 256, 512, 1024)
PNG_RESOURCE_SPECS = (
    (b"ic11", 32),
    (b"ic12", 64),
    (b"ic07", 128),
    (b"ic13", 256),
    (b"ic08", 256),
    (b"ic14", 512),
    (b"ic09", 512),
    (b"ic10", 1024),
)
LEGACY_RESOURCE_SPECS = (
    (b"is32", b"s8mk", 16),
    (b"il32", b"l8mk", 32),
)


def icon_images(source: Path) -> dict[int, Image.Image]:
    try:
        with Image.open(source) as opened:
            opened.load()
            if opened.format != "PNG":
                raise ValueError("master must be a PNG image")
            if opened.size != MASTER_SIZE:
                raise ValueError(
                    f"master must be 1024 x 1024 pixels, got "
                    f"{opened.width} x {opened.height}"
                )
            if getattr(opened, "n_frames", 1) != 1:
                raise ValueError("animated PNG masters are not supported")
            master = opened.convert("RGBA")
            if master.getchannel("A").getextrema() != (0, 255):
                raise ValueError(
                    "master must contain opaque artwork and transparent "
                    "macOS Dock margins"
                )
    except (OSError, ValueError) as exc:
        raise ValueError(f"invalid icon master {source}: {exc}") from exc

    return {
        pixels: (
            master
            if pixels == MASTER_SIZE[0]
            else master.resize((pixels, pixels), Image.Resampling.LANCZOS)
        )
        for pixels in ICON_SIZES
    }


def png_streams(images: dict[int, Image.Image]) -> dict[int, bytes]:
    streams: dict[int, bytes] = {}
    for pixels, image in images.items():
        buffer = BytesIO()
        image.save(buffer, "PNG", optimize=False, compress_level=9)
        streams[pixels] = buffer.getvalue()
    return streams


def encode_legacy_rgb(image: Image.Image) -> bytes:
    output = bytearray()
    rgb = image.convert("RGB")
    for channel in rgb.split():
        raw = channel.tobytes()
        for offset in range(0, len(raw), 128):
            chunk = raw[offset : offset + 128]
            output.append(len(chunk) - 1)
            output.extend(chunk)
    return bytes(output)


def decode_legacy_rgb(data: bytes, pixels: int) -> Image.Image:
    pixel_count = pixels * pixels
    offset = 0
    bands: list[Image.Image] = []
    for _ in range(3):
        decoded = bytearray()
        while len(decoded) < pixel_count:
            if offset >= len(data):
                raise ValueError("truncated legacy ICNS RGB resource")
            marker = data[offset]
            offset += 1
            if marker & 0x80:
                count = marker - 125
                if offset >= len(data):
                    raise ValueError("truncated legacy ICNS RGB repeat run")
                decoded.extend(data[offset : offset + 1] * count)
                offset += 1
            else:
                count = marker + 1
                if offset + count > len(data):
                    raise ValueError("truncated legacy ICNS RGB literal run")
                decoded.extend(data[offset : offset + count])
                offset += count
            if len(decoded) > pixel_count:
                raise ValueError("legacy ICNS RGB run exceeds its color band")
        bands.append(Image.frombytes("L", (pixels, pixels), bytes(decoded)))
    if offset != len(data):
        raise ValueError("legacy ICNS RGB resource has trailing data")
    return Image.merge("RGB", bands)


def make_icns(images: dict[int, Image.Image]) -> bytes:
    streams = png_streams(images)
    resource_data: dict[bytes, bytes] = {
        code: streams[pixels] for code, pixels in PNG_RESOURCE_SPECS
    }
    for rgb_code, alpha_code, pixels in LEGACY_RESOURCE_SPECS:
        image = images[pixels]
        resource_data[rgb_code] = encode_legacy_rgb(image)
        resource_data[alpha_code] = image.getchannel("A").tobytes()

    resource_order = (
        b"is32",
        b"s8mk",
        b"ic11",
        b"il32",
        b"l8mk",
        b"ic12",
        b"ic07",
        b"ic13",
        b"ic08",
        b"ic14",
        b"ic09",
        b"ic10",
    )
    entries = [
        (code, 8 + len(resource_data[code]), resource_data[code])
        for code in resource_order
    ]
    toc_length = 8 + 8 * len(entries)
    total_length = 8 + toc_length + sum(length for _, length, _ in entries)

    output = BytesIO()
    output.write(b"icns" + struct.pack(">I", total_length))
    output.write(b"TOC " + struct.pack(">I", toc_length))
    for code, length, _ in entries:
        output.write(code + struct.pack(">I", length))
    for code, length, data in entries:
        output.write(code + struct.pack(">I", length) + data)
    result = output.getvalue()
    if len(result) != total_length:
        raise RuntimeError("internal ICNS length mismatch")
    return result


def validate_icns(data: bytes, expected_images: dict[int, Image.Image]) -> None:
    if len(data) < 8 or data[:4] != b"icns":
        raise ValueError("output does not have an ICNS header")
    declared_length = struct.unpack(">I", data[4:8])[0]
    if declared_length != len(data):
        raise ValueError("ICNS header length does not match the file size")

    resources: dict[bytes, bytes] = {}
    offset = 8
    while offset < len(data):
        if offset + 8 > len(data):
            raise ValueError("truncated ICNS resource header")
        code = data[offset : offset + 4]
        length = struct.unpack(">I", data[offset + 4 : offset + 8])[0]
        if length < 8 or offset + length > len(data):
            raise ValueError(f"invalid ICNS resource length for {code!r}")
        if code != b"TOC ":
            if code in resources:
                raise ValueError(f"duplicate ICNS resource {code!r}")
            resources[code] = data[offset + 8 : offset + length]
        offset += length
    if offset != len(data):
        raise ValueError("ICNS resource table does not end at the file boundary")

    expected_codes = {code for code, _ in PNG_RESOURCE_SPECS}
    for rgb_code, alpha_code, _ in LEGACY_RESOURCE_SPECS:
        expected_codes.update((rgb_code, alpha_code))
    if set(resources) != expected_codes:
        raise ValueError("ICNS resource set does not match the required icon slots")

    for code, pixels in PNG_RESOURCE_SPECS:
        try:
            with Image.open(BytesIO(resources[code])) as image:
                image.load()
                if image.format != "PNG" or image.size != (pixels, pixels):
                    raise ValueError(
                        f"resource {code.decode()} must be a {pixels} x {pixels} PNG"
                    )
                if image.convert("RGBA").tobytes() != expected_images[pixels].tobytes():
                    raise ValueError(
                        f"resource {code.decode()} pixels do not match the source"
                    )
        except OSError as exc:
            raise ValueError(f"resource {code.decode()} is not a valid PNG") from exc

    for rgb_code, alpha_code, pixels in LEGACY_RESOURCE_SPECS:
        alpha = resources[alpha_code]
        if len(alpha) != pixels * pixels:
            raise ValueError(
                f"resource {alpha_code.decode()} must contain a raw {pixels} x {pixels} mask"
            )
        rgb = decode_legacy_rgb(resources[rgb_code], pixels)
        decoded = rgb.convert("RGBA")
        decoded.putalpha(Image.frombytes("L", (pixels, pixels), alpha))
        if decoded.tobytes() != expected_images[pixels].tobytes():
            raise ValueError(
                f"legacy resources {rgb_code.decode()}/{alpha_code.decode()} "
                "do not match the source"
            )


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
    parser.add_argument("source", type=Path, help="1024 x 1024 PNG master")
    parser.add_argument("destination", type=Path, help="output .icns path")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source = args.source.expanduser().resolve()
    destination = args.destination.expanduser().resolve()
    if destination.suffix.lower() != ".icns":
        raise SystemExit("destination must use the .icns extension")
    if source == destination:
        raise SystemExit("source and destination must be different files")

    try:
        images = icon_images(source)
        result = make_icns(images)
        validate_icns(result, images)
        write_atomic(destination, result)
        validate_icns(destination.read_bytes(), images)
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc

    print(f"ICNS generated: {destination}")
    print(f"SHA-256: {sha256(result).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
