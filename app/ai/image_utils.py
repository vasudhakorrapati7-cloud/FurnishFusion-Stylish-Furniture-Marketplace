"""Pure-Python image validation, metadata extraction, and color analysis."""

from __future__ import annotations

import base64
import struct
import zlib
from pathlib import Path
from typing import Any


ALLOWED_MAGIC = {
    "png": b"\x89PNG\r\n\x1a\n",
    "jpeg": b"\xff\xd8\xff",
}


def detect_image_format(data: bytes) -> str | None:
    """Detect supported image format strictly from file magic bytes."""
    if len(data) < 12:
        return None
    if data.startswith(ALLOWED_MAGIC["png"]):
        return "png"
    if data.startswith(ALLOWED_MAGIC["jpeg"]):
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def extract_image_dimensions(data: bytes, fmt: str | None = None) -> tuple[int, int] | None:
    """Extract (width, height) in pixels from PNG, JPEG, or WebP bytes."""
    fmt = fmt or detect_image_format(data)
    if fmt == "png" and len(data) >= 24:
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)

    if fmt == "jpeg":
        idx = 2
        length = len(data)
        while idx + 9 < length:
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            idx += 2
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                continue
            if idx + 2 > length:
                break
            seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3) and idx + 7 < length:
                h, w = struct.unpack(">HH", data[idx + 3 : idx + 7])
                return int(w), int(h)
            if seg_len < 2:
                break
            idx += seg_len

    if fmt == "webp" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return w & 0x3FFF, h & 0x3FFF
        if chunk == b"VP8L" and len(data) >= 25:
            b0, b1, b2, b3 = data[21:25]
            w = 1 + (((b1 & 0x3F) << 8) | b0)
            h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
            return w, h

    return None


def analyze_png_average_rgb(data: bytes) -> tuple[int, int, int] | None:
    """Decode uncompressed/zlib PNG scanlines (8-bit RGB/RGBA) to estimate average color."""
    if detect_image_format(data) != "png" or len(data) < 33:
        return None
    try:
        w, h, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
        if bit_depth != 8 or color_type not in (2, 6) or w == 0 or h == 0:
            return None
        channels = 3 if color_type == 2 else 4
        pos = 8
        idat_chunks = []
        while pos + 8 <= len(data):
            chunk_len = struct.unpack(">I", data[pos : pos + 4])[0]
            chunk_type = data[pos + 4 : pos + 8]
            chunk_data = data[pos + 8 : pos + 8 + chunk_len]
            if chunk_type == b"IDAT":
                idat_chunks.append(chunk_data)
            elif chunk_type == b"IEND":
                break
            pos += 12 + chunk_len
        raw = zlib.decompress(b"".join(idat_chunks))
        stride = w * channels
        step_y = max(1, h // 24)
        step_x = max(1, w // 24)
        r_sum = g_sum = b_sum = count = 0
        for y in range(0, h, step_y):
            row_start = y * (1 + stride)
            if row_start + 1 + stride > len(raw):
                break
            filter_type = raw[row_start]
            if filter_type != 0:
                continue
            for x in range(0, w, step_x):
                px = row_start + 1 + x * channels
                r_sum += raw[px]
                g_sum += raw[px + 1]
                b_sum += raw[px + 2]
                count += 1
        if count > 0:
            return r_sum // count, g_sum // count, b_sum // count
    except Exception:
        return None
    return None


def rgb_to_furniture_tone(rgb: tuple[int, int, int] | None) -> str:
    """Map an RGB triplet to a readable furniture material/color family."""
    if not rgb:
        return "Neutral"
    r, g, b = rgb
    brightness = (r + g + b) / 3.0
    if brightness > 215:
        return "Ivory / White"
    if brightness < 65:
        return "Charcoal / Espresso"
    if r > g + 22 and r > b + 35:
        return "Walnut / Cognac"
    if r > b + 25 and g > b + 15:
        return "Natural Oak / Warm Beige"
    if g >= r and g >= b:
        return "Sage / Olive"
    if b > r + 15 and b > g + 10:
        return "Slate Blue"
    return "Warm Stone / Linen"


def image_file_to_data_uri(file_path: Path, mime_type: str) -> str:
    """Encode an image file safely as a base64 data URI for private composite previews."""
    encoded = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def validate_and_inspect_upload(file_storage, max_bytes: int = 5 * 1024 * 1024) -> dict[str, Any]:
    """Validate an uploaded FileStorage object using extension, size, and magic bytes."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        return {"ok": False, "error": "No image file was provided."}

    filename = file_storage.filename.strip()
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in {"png", "jpg", "jpeg", "webp"}:
        return {
            "ok": False,
            "error": "Unsupported file type. Please upload a PNG, JPG, JPEG, or WebP image.",
        }

    data = file_storage.read()
    file_storage.seek(0)
    if not data:
        return {"ok": False, "error": "Uploaded file is empty."}
    if len(data) > max_bytes:
        return {
            "ok": False,
            "error": f"File exceeds the {max_bytes // (1024 * 1024)} MB upload limit.",
        }

    fmt = detect_image_format(data)
    if fmt is None:
        return {
            "ok": False,
            "error": "File contents do not match a valid PNG, JPEG, or WebP image.",
        }

    dims = extract_image_dimensions(data, fmt)
    avg_rgb = analyze_png_average_rgb(data) if fmt == "png" else None
    mime_map = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}
    return {
        "ok": True,
        "filename": filename,
        "format": fmt,
        "mime_type": mime_map[fmt],
        "size_bytes": len(data),
        "width_px": dims[0] if dims else None,
        "height_px": dims[1] if dims else None,
        "aspect_ratio": round(dims[0] / dims[1], 2) if dims and dims[1] else None,
        "avg_rgb": avg_rgb,
        "estimated_tone": rgb_to_furniture_tone(avg_rgb),
        "bytes": data,
    }
