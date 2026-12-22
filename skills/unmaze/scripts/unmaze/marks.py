"""Lay out red marks on a screenshot so neither outlines nor labels hide what a reviewer must see.

Labels go on empty space next to their mark. When a picture has no room for its labels, every label
becomes a numbered dot and the words move to a key below the picture.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from unmaze.markup import esc
from unmaze.pixels import Canvas


RED = "#e11d48"
FONT = "-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif"
LABEL_HEIGHT = 22.0
DOT_SIZE = 20.0
MARGIN = 5.0
# Farther than this, a reader can't tell which mark a label belongs to.
MAX_REACH = 150.0
# A stray content pixel or two is image noise, not text.
CLEAR = 1
LEADER_FROM = 9.0
ARROW_REACH = (26.0, 240.0)
# An arrow stops at the first content it meets this close to its target.
ARROW_STOP = 40.0
# Fewer content pixels than this under a dot is a border or a shadow, not something to read.
COVERED = 12

Box = tuple[float, float, float, float]


@dataclass
class Mark:
    kind: str
    label: str
    box: Box
    tail: tuple[float, float] | None = None
    round: bool = False
    spot: Box | None = None
    line_end: tuple[float, float] | None = None


@dataclass
class MarkLayout:
    svg: str = ""
    # The words for numbered dots, in order; empty when the labels are on the picture.
    key: list[str] = field(default_factory=list)
    # Labels that still cover something.
    covered: list[str] = field(default_factory=list)
    checked: bool = True


def _text_width(text: str) -> float:
    width = 0.0
    for ch in text:
        if ch in "iljtfrI.,:;'|!()[] ":
            width += 4.6
        elif ch in "mwMW@%" or ord(ch) > 0x2E7F:
            width += 12.6
        elif ch.isupper():
            width += 9.4
        else:
            width += 7.7
    return width


def _center(box: Box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


def _apart(a: Box, b: Box, gap: float) -> bool:
    return a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1]


def _inside(inner: Box, outer: Box, gap: float) -> bool:
    return (inner[0] >= outer[0] + gap and inner[1] >= outer[1] + gap
            and inner[2] <= outer[2] - gap and inner[3] <= outer[3] - gap)


def _nearest(box: Box, point: tuple[float, float]) -> tuple[float, float]:
    return min(max(point[0], box[0]), box[2]), min(max(point[1], box[1]), box[3])


def _gap(a: Box, b: Box) -> float:
    return math.hypot(max(a[0] - b[2], b[0] - a[2], 0.0), max(a[1] - b[3], b[1] - a[3], 0.0))


def _number(ann: dict[str, Any], key: str, default: float) -> float:
    return float(ann.get(key, default))


def _read_marks(annotations: list[dict[str, Any]], vh: float) -> list[Mark]:
    marks: list[Mark] = []
    for ann in annotations:
        kind = str(ann.get("kind") or "circle").lower()
        label = " ".join(str(ann.get("label") or "").split())
        if kind == "circle":
            cx, cy = _number(ann, "x", 50.0) * 10.0, _number(ann, "y", 50.0) * vh / 100.0
            if "rx" in ann or "ry" in ann:
                fallback = _number(ann, "r", 7.0)
                rx = max(8.0, _number(ann, "rx", fallback) * 10.0)
                ry = max(8.0, _number(ann, "ry", fallback) * vh / 100.0)
            else:
                rx = ry = max(12.0, _number(ann, "r", 6.5) * 10.0)
            marks.append(Mark(kind, label, (cx - rx, cy - ry, cx + rx, cy + ry), round=True))
        elif kind == "box":
            x, y = _number(ann, "x", 10.0) * 10.0, _number(ann, "y", 10.0) * vh / 100.0
            w, h = max(14.0, _number(ann, "w", 25.0) * 10.0), max(12.0, _number(ann, "h", 15.0) * vh / 100.0)
            marks.append(Mark(kind, label, (x, y, x + w, y + h)))
        elif kind == "arrow":
            tail = (_number(ann, "from_x", 25.0) * 10.0, _number(ann, "from_y", 25.0) * vh / 100.0)
            tip = (_number(ann, "to_x", 50.0) * 10.0, _number(ann, "to_y", 50.0) * vh / 100.0)
            if math.dist(tail, tip) >= 4.0:
                marks.append(Mark(kind, label, (tip[0] - 2, tip[1] - 2, tip[0] + 2, tip[1] + 2), tail=tail))
    return marks


def _side_strips(box: Box) -> tuple[Box, Box, Box, Box]:
    x0, y0, x1, y1 = box
    half = 2.5
    return (
        (x0 - half, y0, x0 + half, y1), (x0, y0 - half, x1, y0 + half),
        (x1 - half, y0, x1 + half, y1), (x0, y1 - half, x1, y1 + half),
    )


def _ring_content(canvas: Canvas, box: Box) -> int:
    cx, cy = _center(box)
    rx, ry = (box[2] - box[0]) / 2.0, (box[3] - box[1]) / 2.0
    total = 0
    for i in range(48):
        x, y = cx + rx * math.cos(i * math.pi / 24), cy + ry * math.sin(i * math.pi / 24)
        total += canvas.content(x - 2, y - 2, x + 2, y + 2)
    return total


def _fit_outline(mark: Mark, canvas: Canvas) -> None:
    """Nudge an outline off nearby text; coordinates read off a picture by eye are a few units out."""
    if mark.kind == "arrow":
        return
    if mark.round:
        best = (_ring_content(canvas, mark.box), 0.0, mark.box)
        for dx in range(-6, 13, 2):
            for dy in range(-6, 13, 2):
                box = (mark.box[0] - dx, mark.box[1] - dy, mark.box[2] + dx, mark.box[3] + dy)
                if best[0] == 0 or box[2] - box[0] < 16 or box[3] - box[1] < 14:
                    continue
                best = min(best, (_ring_content(canvas, box), abs(dx) + abs(dy), box))
        if best[0] == 0 and best[1] <= 6:
            mark.box = best[2]
            return
        # An ellipse bulges into the lines around wide text; a rounded box doesn't.
        boxed = Mark("box", mark.label, mark.box)
        _fit_outline(boxed, canvas)
        cost = sum(canvas.content(*strip) for strip in _side_strips(boxed.box))
        if cost <= best[0]:
            mark.box, mark.round = boxed.box, False
        else:
            mark.box = best[2]
        return
    sides = list(mark.box)
    for side in (0, 1, 2, 3, 0, 1, 2, 3):
        outward = -1 if side < 2 else 1
        start = mark.box[side]
        choices = []
        for step in range(-4, 11):
            trial = list(sides)
            trial[side] = start + outward * step
            if trial[2] - trial[0] < 12 or trial[3] - trial[1] < 10:
                continue
            strip = _side_strips((trial[0], trial[1], trial[2], trial[3]))[side]
            choices.append((canvas.content(*strip), abs(step), -step, trial[side]))
        if choices:
            sides[side] = min(choices)[3]
    mark.box = (sides[0], sides[1], sides[2], sides[3])


def _line_hits(canvas: Canvas, start: tuple[float, float], end: tuple[float, float]) -> list[float]:
    """Distances from `start` at which a straight line runs over content."""
    length = math.dist(start, end)
    hits = []
    for i in range(int(length)):
        x, y = start[0] + (end[0] - start[0]) * i / length, start[1] + (end[1] - start[1]) * i / length
        if canvas.content(x - 1, y - 1, x + 1, y + 1):
            hits.append(float(i))
    return hits


def _line_crosses(start: tuple[float, float], end: tuple[float, float], box: Box) -> bool:
    steps = max(2, int(math.dist(start, end) / 3))
    for i in range(1, steps):
        x, y = start[0] + (end[0] - start[0]) * i / steps, start[1] + (end[1] - start[1]) * i / steps
        if box[0] < x < box[2] and box[1] < y < box[3]:
            return True
    return False


def _connect(mark: Mark, spot: Box, others: list[Box], canvas: Canvas) -> tuple[float, float] | None | bool:
    """Where the line from a label ends: `None` when the label needs no line, `False` when it can't have one."""
    if mark.kind != "arrow" and _gap(spot, mark.box) <= LEADER_FROM:
        return None
    goal = _center(mark.box) if mark.kind == "arrow" else _nearest(mark.box, _center(spot))
    start = _nearest(spot, goal)
    length = math.dist(start, goal)
    if any(_line_crosses(start, goal, other) for other in others if not _inside((*goal, *goal), other, 0.0)):
        return False
    hits = _line_hits(canvas, start, goal)
    near = ARROW_STOP if mark.kind == "arrow" else 6.0
    if sum(1 for h in hits if h < length - near) > 3:
        return False
    stop = min((h for h in hits if h >= length - near), default=length)
    if mark.kind != "arrow" or stop == length:
        return goal
    keep = max(0.0, stop - 3.0) / length
    return start[0] + (goal[0] - start[0]) * keep, start[1] + (goal[1] - start[1]) * keep


def _steps(low: float, high: float, step: float = 4.0) -> list[float]:
    return [low + step * i for i in range(int((high - low) // step) + 1)] if high >= low else []


def _spot_for(mark: Mark, size: tuple[float, float], marks: list[Mark], canvas: Canvas, *, reach: float) -> bool:
    w, h = size
    others = [m.box for m in marks if m is not mark]
    taken = [m.spot for m in marks if m is not mark and m.spot]
    low, high = ARROW_REACH if mark.kind == "arrow" else (3.0, reach)
    want = mark.tail or _center(mark.box)
    span_x, span_y = high + w, high + h
    left = max(MARGIN, mark.box[0] - span_x)
    right = min(canvas.width - MARGIN - w, mark.box[2] + high)
    top = max(MARGIN, mark.box[1] - span_y)
    bottom = min(canvas.height - MARGIN - h, mark.box[3] + high)
    found: list[tuple[float, Box]] = []
    middle_y = _center(mark.box)[1] - h / 2
    # Right beside the mark first: a thin gap between two rows can fall between the grid's steps.
    corners = [(mark.box[2] + 6.0, middle_y), (mark.box[0] - w - 6.0, middle_y)]
    corners += [(x, y) for y in _steps(top, bottom) for x in _steps(left, right)]
    for x, y in corners:
        if left <= x <= right and top <= y <= bottom:
            spot = (x, y, x + w, y + h)
            gap = _gap(spot, mark.box)
            # Next to the mark, or well inside a large one.
            if gap < low and not (mark.kind != "arrow" and _inside(spot, mark.box, 6.0)):
                continue
            if gap > high or canvas.content(spot[0] - 2, spot[1] - 2, spot[2] + 2, spot[3] + 2) > CLEAR:
                continue
            if any(not _apart(spot, t, 4.0) for t in taken):
                continue
            inside_other = False
            clash = False
            for box in others:
                if not _apart(spot, box, 4.0):
                    if not _inside(spot, box, 6.0):
                        clash = True
                        break
                    inside_other = True
            if clash:
                continue
            # A label halfway between two marks could belong to either, unless it's straight beside its own.
            nearest_other = min((_gap(spot, box) for box in others), default=high)
            middle = _center(spot)
            score = gap + 0.06 * math.dist(middle, want) + (40.0 if inside_other else 0.0)
            if abs(middle[1] - middle_y - h / 2) >= 3.0 or gap >= 9.0:
                score += max(0.0, 16.0 - max(0.0, nearest_other - gap))
            if mark.kind == "arrow":
                score = math.dist(middle, want)
            elif gap < low:
                score += 20.0
            found.append((score, spot))
    found.sort()
    for _, spot in found[:400]:
        end = _connect(mark, spot, others + taken, canvas)
        if end is not False:
            mark.spot, mark.line_end = spot, end
            return True
    return False


def _place(marks: list[Mark], canvas: Canvas, *, numbered: bool) -> bool:
    """Find an empty spot for every label. Tries each order, since an early label can block a later one."""
    labelled = [m for m in marks if m.label]
    orders = [labelled, labelled[::-1], sorted(labelled, key=lambda m: -len(m.label))]
    for order in orders:
        for m in marks:
            m.spot = m.line_end = None
        for m in order:
            size = (DOT_SIZE, DOT_SIZE) if numbered else (_text_width(m.label) + 16.0, LABEL_HEIGHT)
            if not _spot_for(m, size, marks, canvas, reach=MAX_REACH):
                break
        else:
            return True
    return False


def _corner_dots(marks: list[Mark], width: float, height: float, canvas: Canvas | None) -> list[str]:
    """Last resort: put each number on the emptiest corner of its mark. Returns labels that cover something."""
    covered: list[str] = []
    half = DOT_SIZE / 2.0
    for m in marks:
        m.line_end = None
        if not m.label:
            continue
        x0, y0, x1, y1 = m.box
        cy = (y0 + y1) / 2.0
        points = [(x0 - half - 3, cy), (x1 + half + 3, cy), (x1 + half, y0 - half), (x0 - half, y0 - half),
                  (x1 + half, y1 + half), (x0 - half, y1 + half)]
        if m.tail:
            points = [m.tail]
        choices = []
        for i, (px, py) in enumerate(points):
            px = min(max(px, half + MARGIN), width - half - MARGIN)
            py = min(max(py, half + MARGIN), height - half - MARGIN)
            spot = (px - half, py - half, px + half, py + half)
            clash = any(o.spot and not _apart(spot, o.spot, 1.0) for o in marks if o is not m)
            choices.append((clash, canvas.content(*spot) if canvas else 0, i, spot))
        clash, content, _, m.spot = min(choices)
        hides = canvas is not None and (clash or content > COVERED)
        if m.tail:
            end = _connect(m, m.spot, [], canvas) if canvas else _center(m.box)
            hides = hides or end is False
            m.line_end = end or _center(m.box)
        if hides:
            covered.append(m.label)
    return covered


def _outline_svg(m: Mark) -> str:
    x0, y0, x1, y1 = m.box
    if m.round:
        cx, cy = _center(m.box)
        shape = f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{(x1 - x0) / 2:.1f}" ry="{(y1 - y0) / 2:.1f}" fill="none" '
    else:
        shape = f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}" rx="6" fill="none" '
    return f'{shape}stroke="#ffffff" stroke-width="4.6"/>{shape}stroke="{RED}" stroke-width="2.8"/>'


def _line_svg(start: tuple[float, float], end: tuple[float, float]) -> str:
    line = f'<line x1="{start[0]:.1f}" y1="{start[1]:.1f}" x2="{end[0]:.1f}" y2="{end[1]:.1f}" stroke-linecap="round" '
    return f'{line}stroke="#ffffff" stroke-width="4"/>{line}stroke="{RED}" stroke-width="2.2"/>'


def _arrow_svg(start: tuple[float, float], tip: tuple[float, float]) -> str:
    dist = math.dist(start, tip)
    if dist < 1.0:
        return ""
    ux, uy = (tip[0] - start[0]) / dist, (tip[1] - start[1]) / dist
    head = min(16.0, max(9.0, dist * 0.3))
    half = head * 0.5
    bx, by = tip[0] - ux * head, tip[1] - uy * head
    pts = (f"{tip[0]:.1f},{tip[1]:.1f} {bx - uy * half:.1f},{by + ux * half:.1f} "
           f"{bx + uy * half:.1f},{by - ux * half:.1f}")
    return (
        f'<polygon points="{pts}" fill="#ffffff" stroke="#ffffff" stroke-width="3" stroke-linejoin="round"/>'
        f'{_line_svg(start, (bx, by))}<polygon points="{pts}" fill="{RED}"/>'
    )


def _label_svg(spot: Box, text: str, *, dot: bool) -> str:
    x0, y0, x1, y1 = spot
    cx, cy = _center(spot)
    radius = (y1 - y0) / 2.0 if dot else 6
    # Keeps the words inside their pill whatever font the reader's system has.
    fit = "" if dot else f' textLength="{_text_width(text):.1f}" lengthAdjust="spacingAndGlyphs"'
    return (
        f'<g class="ann-label{" ann-dot" if dot else ""}">'
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{x1 - x0:.1f}" height="{y1 - y0:.1f}" rx="{radius:g}" '
        f'fill="{RED}" stroke="#ffffff" stroke-width="1.2"/>'
        f'<text x="{cx:.1f}" y="{cy + 4.6:.1f}" text-anchor="middle" fill="#ffffff" font-size="13" '
        f'font-weight="700" font-family="{FONT}"{fit}>{esc(text)}</text></g>'
    )


def lay_out_marks(annotations: list[dict[str, Any]], width: int, height: int, canvas: Canvas | None) -> MarkLayout:
    """Place every mark and label of one picture. Without `canvas` the result can't be checked."""
    if not annotations:
        return MarkLayout()
    vh = max(1.0, 1000.0 * float(height) / max(1.0, float(width)))
    marks = _read_marks(annotations, vh)
    if canvas:
        for m in marks:
            _fit_outline(m, canvas)
    layout = MarkLayout(checked=canvas is not None)
    numbered = not (canvas and _place(marks, canvas, numbered=False))
    if numbered and not (canvas and _place(marks, canvas, numbered=True)):
        layout.covered = _corner_dots(marks, 1000.0, vh, canvas)

    shapes: list[str] = []
    labels: list[str] = []
    for m in marks:
        if m.kind != "arrow":
            shapes.append(_outline_svg(m))
        if m.spot:
            if m.line_end:
                start = _nearest(m.spot, m.line_end)
                shapes.append(_arrow_svg(start, m.line_end) if m.kind == "arrow" else _line_svg(start, m.line_end))
            if numbered:
                layout.key.append(m.label)
            labels.append(_label_svg(m.spot, str(len(layout.key)) if numbered else m.label, dot=numbered))
        elif m.tail:
            shapes.append(_arrow_svg(m.tail, _center(m.box)))
    layout.svg = (
        f'<svg class="visual-overlay" viewBox="0 0 1000 {vh:.2f}" aria-hidden="true">'
        f'{"".join(shapes)}{"".join(labels)}</svg>'
    )
    return layout


def mark_key_html(key: list[str]) -> str:
    """The words for a picture's numbered dots."""
    if not key:
        return ""
    items = "".join(
        f'<li><span class="mark-num" aria-hidden="true">{n}</span><span>{esc(text)}</span></li>'
        for n, text in enumerate(key, start=1)
    )
    return f'<ol class="mark-key" aria-label="What the numbers mark">{items}</ol>'
