"""Read image dimensions and resolve screenshots for embedding."""

from __future__ import annotations

import base64
import mimetypes
import re
import struct
import urllib.request
from pathlib import Path
from typing import Any

from unmaze.markup import safe_http_url


def gif_dimensions(data: bytes) -> tuple[int, int] | None:
    if len(data) >= 10 and data[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", data[6:10])
        if w > 0 and h > 0:
            return int(w), int(h)
    return None


def gif_duration_ms(data: bytes) -> int:
    """Total playback duration of a GIF in milliseconds (pure Python, no ffprobe)."""
    if len(data) < 14 or data[:6] not in (b"GIF87a", b"GIF89a"):
        return 0
    pos = 13
    packed = data[10]
    if packed & 0x80:
        pos += 3 * (1 << ((packed & 0x07) + 1))

    def skip_sub_blocks(i: int) -> int:
        n = len(data)
        while i < n:
            size = data[i]
            i += 1
            if size == 0:
                break
            i += size
        return min(i, n)

    total_ms = 0
    pending_delay = 100
    frames = 0
    n = len(data)
    while pos < n:
        block = data[pos]
        if block == 0x3B:  # Trailer
            break
        if block == 0x21:  # Extension
            if pos + 2 >= n:
                break
            label = data[pos + 1]
            if label == 0xF9 and pos + 7 < n and data[pos + 2] == 4:
                delay_cs = struct.unpack("<H", data[pos + 4 : pos + 6])[0]
                pending_delay = delay_cs * 10 if delay_cs >= 2 else 100
                pos += 8
            else:
                pos = skip_sub_blocks(pos + 2)
        elif block == 0x2C:  # Image descriptor
            if pos + 10 > n:
                break
            img_packed = data[pos + 9]
            pos += 10
            if img_packed & 0x80:
                pos += 3 * (1 << ((img_packed & 0x07) + 1))
            if pos >= n:
                break
            pos += 1  # LZW minimum code size
            pos = skip_sub_blocks(pos)
            total_ms += pending_delay
            pending_delay = 100
            frames += 1
        else:
            break
    return total_ms if frames else 0


def parse_image_dimensions(data: bytes, mime: str = "") -> tuple[int, int] | None:
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        if w > 0 and h > 0:
            return int(w), int(h)
    gif_size = gif_dimensions(data)
    if gif_size:
        return gif_size
    if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if chunk == b"VP8 " and len(data) >= 30:
            w, h = struct.unpack("<HH", data[26:30])
            return (w & 0x3FFF), (h & 0x3FFF)
        if chunk == b"VP8L" and len(data) >= 25:
            bits = int.from_bytes(data[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker == 0xFF:
                idx += 1
                continue
            if marker in {0xD8, 0xD9} or (0xD0 <= marker <= 0xD7):
                idx += 2
                continue
            seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
            if seg_len < 2 or idx + 2 + seg_len > len(data):
                break
            if 0xC0 <= marker <= 0xCF and marker not in {0xC4, 0xC8, 0xCC}:
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                if w > 0 and h > 0:
                    return int(w), int(h)
            idx += 2 + seg_len
    if "svg" in mime or data.lstrip()[:5] in (b"<svg ", b"<?xml"):
        txt = data[:4096].decode("utf-8", errors="ignore")
        vb = re.search(r'viewBox=["\']\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)\s+([\d.]+)', txt)
        if vb:
            w, h = float(vb.group(1)), float(vb.group(2))
            if w > 0 and h > 0:
                return int(round(w)), int(round(h))
    return None


def resolve_visual_asset(
    visual: dict[str, Any], *, search_dirs: list[Path]
) -> tuple[str | None, int, int]:
    default_w = int(visual.get("width") or 1200)
    default_h = int(visual.get("height") or 720)
    raw_src = str(visual.get("src") or "").strip()
    if not raw_src:
        return None, default_w, default_h

    if raw_src.startswith("data:image/"):
        m = re.match(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", raw_src, re.DOTALL)
        if m and "svg" not in m.group(1).lower():
            try:
                raw_bytes = base64.b64decode(m.group(2))
                dims = parse_image_dimensions(raw_bytes, m.group(1).lower())
                if dims:
                    return raw_src, dims[0], dims[1]
            except Exception:
                pass
            return raw_src, default_w, default_h
        return None, default_w, default_h

    safe_remote = safe_http_url(raw_src)
    if safe_remote:
        try:
            req = urllib.request.Request(safe_remote, headers={"User-Agent": "unmaze/0.3"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype.startswith("image/") and "svg" not in ctype:
                    body = resp.read(8 * 1024 * 1024 + 1)
                    if len(body) <= 8 * 1024 * 1024:
                        dims = parse_image_dimensions(body, ctype) or (default_w, default_h)
                        b64 = base64.b64encode(body).decode("ascii")
                        return f"data:{ctype};base64,{b64}", dims[0], dims[1]
        except Exception:
            pass
        return safe_remote, default_w, default_h

    cand_path = Path(raw_src)
    resolved_file: Path | None = None
    if cand_path.is_absolute():
        if cand_path.is_file():
            resolved_file = cand_path
    else:
        for base_dir in search_dirs:
            probe = (base_dir / cand_path).resolve()
            if probe.is_file():
                resolved_file = probe
                break

    if resolved_file is None:
        return None, default_w, default_h

    raw_bytes = resolved_file.read_bytes()
    guessed_mime, _ = mimetypes.guess_type(resolved_file.name)
    mime = guessed_mime if (guessed_mime and guessed_mime.startswith("image/")) else "image/png"
    dims = parse_image_dimensions(raw_bytes, mime) or (default_w, default_h)
    b64 = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{mime};base64,{b64}", dims[0], dims[1]
