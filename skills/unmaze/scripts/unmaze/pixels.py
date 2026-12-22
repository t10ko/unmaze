"""Find where a screenshot shows something, so red-mark labels can sit on empty space."""

from __future__ import annotations

import base64
import hashlib
from itertools import accumulate
import re
import shutil
import struct
import subprocess
import zlib

from unmaze.images import parse_image_dimensions

# The annotation overlay is 1000 units wide, so one unit here is one unit there.
CANVAS_WIDTH = 1000
MAX_CANVAS_HEIGHT = 6000
# How much brightness has to change between neighbouring pixels to count as content.
EDGE_STEP = 18

_cache: dict[str, "Canvas | None"] = {}


class Canvas:
    """Where a picture has text, icons or borders. Coordinates are overlay units."""

    def __init__(self, width: int, height: int, gray: bytes) -> None:
        self.width = width
        self.height = height
        rows = [gray[y * width : (y + 1) * width] for y in range(height)]
        above = [0] * (width + 1)
        self._sums = [above]
        for y, row in enumerate(rows):
            nxt = rows[y + 1] if y + 1 < height else row
            right = row[1:] + row[-1:]
            edges = [
                1 if (a - b > EDGE_STEP or b - a > EDGE_STEP or a - c > EDGE_STEP or c - a > EDGE_STEP) else 0
                for a, b, c in zip(row, right, nxt)
            ]
            above = [p + q for p, q in zip(above, accumulate(edges, initial=0))]
            self._sums.append(above)

    def content(self, x0: float, y0: float, x1: float, y1: float) -> int:
        """How many content pixels a box covers."""
        left, right = max(0, int(x0)), min(self.width, int(x1 + 0.999))
        top, bottom = max(0, int(y0)), min(self.height, int(y1 + 0.999))
        if right <= left or bottom <= top:
            return 0
        low, high = self._sums[bottom], self._sums[top]
        return low[right] - high[right] - low[left] + high[left]


def _png_gray(data: bytes, height: int) -> bytes | None:
    """Decode an 8-bit PNG to gray at canvas size, for machines without ffmpeg."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, packed, palette, alphas = 8, bytearray(), b"", b""
    src_w = src_h = channels = color = 0
    while pos + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[pos : pos + 8])
        body = data[pos + 8 : pos + 8 + size]
        pos += size + 12
        if kind == b"IHDR":
            src_w, src_h, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", body)
            channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color, 0)
            if depth != 8 or interlace or not channels:
                return None
        elif kind == b"PLTE":
            palette = body
        elif kind == b"tRNS":
            alphas = body
        elif kind == b"IDAT":
            packed += body
        elif kind == b"IEND":
            break
    raw = zlib.decompress(bytes(packed))
    stride = src_w * channels
    if len(raw) < (stride + 1) * src_h:
        return None

    def shade(r: int, g: int, b: int, a: int = 255) -> int:
        value = (r * 299 + g * 587 + b * 114) // 1000
        return (value * a + 255 * (255 - a)) // 255

    if color == 3:
        table = bytes(
            shade(*palette[i * 3 : i * 3 + 3], alphas[i] if i < len(alphas) else 255)
            for i in range(len(palette) // 3)
        ).ljust(256, b"\xff")
    columns = [x * src_w // CANVAS_WIDTH * channels for x in range(CANVAS_WIDTH)]
    wanted: dict[int, int] = {}
    for y in range(height):
        wanted.setdefault(min(src_h - 1, y * src_h // height), 0)
        wanted[min(src_h - 1, y * src_h // height)] += 1
    out = bytearray()
    prior = bytearray(stride)
    for y in range(src_h):
        start = y * (stride + 1)
        mode, line = raw[start], bytearray(raw[start + 1 : start + 1 + stride])
        if mode == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 255
        elif mode == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, prior))
        elif mode == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + (left + prior[i]) // 2) & 255
        elif mode == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                corner = prior[i - channels] if i >= channels else 0
                up = prior[i]
                guess = left + up - corner
                da, db, dc = abs(guess - left), abs(guess - up), abs(guess - corner)
                line[i] = (line[i] + (left if da <= db and da <= dc else up if db <= dc else corner)) & 255
        prior = line
        if y not in wanted:
            continue
        if color == 3:
            row = bytes(table[line[c]] for c in columns)
        elif color == 0:
            row = bytes(line[c] for c in columns)
        elif color == 4:
            row = bytes(shade(line[c], line[c], line[c], line[c + 1]) for c in columns)
        else:
            row = bytes(shade(*line[c : c + channels]) for c in columns)
        out += row * wanted[y]
    return bytes(out)


def _ffmpeg_gray(data: bytes, height: int) -> bytes | None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-frames:v", "1",
             "-vf", f"scale={CANVAS_WIDTH}:{height}:flags=area,format=gray", "-f", "rawvideo", "pipe:1"],
            input=data, capture_output=True, timeout=30, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout if res.returncode == 0 and len(res.stdout) == CANVAS_WIDTH * height else None


def load_canvas(resolved_src: str | None) -> Canvas | None:
    """Read a resolved `data:` picture; `None` when its pixels can't be read here."""
    match = re.match(r"^data:(image/[\w.+-]+);base64,(.+)$", resolved_src or "", re.DOTALL)
    if not match or "svg" in match.group(1).lower():
        return None
    key = hashlib.sha1(match.group(2).encode("ascii", "ignore")).hexdigest()
    if key in _cache:
        return _cache[key]
    canvas = None
    try:
        data = base64.b64decode(match.group(2))
        dims = parse_image_dimensions(data, match.group(1))
        if dims:
            height = round(CANVAS_WIDTH * dims[1] / dims[0])
            if 0 < height <= MAX_CANVAS_HEIGHT:
                gray = _ffmpeg_gray(data, height) or _png_gray(data, height)
                if gray:
                    canvas = Canvas(CANVAS_WIDTH, height, gray)
    except (ValueError, IndexError, struct.error, zlib.error):
        canvas = None
    _cache[key] = canvas
    return canvas
