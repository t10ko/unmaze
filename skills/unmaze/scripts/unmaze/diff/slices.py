"""Parse hunk claims and find their changed rows."""

from __future__ import annotations

import re
from typing import Any


HUNK_SPEC_RE = re.compile(r"^(H\d{3,})(?::([\d,\-\s]+))?$")


def compute_hunk_changed_anchors(hunk: dict[str, Any]) -> dict[int, int]:
    """Return `{row_idx: anchor_line}` for every changed (`add`/`del`/`meta` synthetic) row in `hunk`."""
    if hunk.get("is_synthetic"):
        return {0: 1}

    pure_deletion = hunk.get("new_count", 0) == 0 or hunk.get("file_status") == "deleted"
    cursor_new = max(1, int(hunk.get("new_start") or 1))
    anchors: dict[int, int] = {}

    for idx, ln in enumerate(hunk.get("lines") or []):
        kind = ln["kind"]
        if kind == "ctx":
            if ln.get("new_line") is not None:
                cursor_new = int(ln["new_line"]) + 1
        elif kind == "add":
            nln = int(ln["new_line"]) if ln.get("new_line") is not None else cursor_new
            anchors[idx] = nln
            cursor_new = nln + 1
        elif kind == "del":
            if pure_deletion:
                anchors[idx] = int(ln["old_line"] or 1)
            else:
                anchors[idx] = cursor_new

    # Fallback if a hunk somehow had only context/meta lines
    if not anchors and hunk.get("lines"):
        anchors[0] = cursor_new
    return anchors


def parse_line_ranges(range_part: str, context_label: str = "") -> list[tuple[int, int]]:
    """Parse `'10-25,40'` into `[(10, 25), (40, 40)]`."""
    ctx_suffix = f" in `{context_label}`" if context_label else ""
    ranges: list[tuple[int, int]] = []
    for piece in str(range_part).split(","):
        tok = piece.strip()
        if not tok:
            continue
        if "-" in tok:
            lo_s, hi_s = tok.split("-", 1)
            try:
                lo, hi = int(lo_s.strip()), int(hi_s.strip())
            except ValueError as exc:
                raise ValueError(f"Invalid line range `{tok}`{ctx_suffix}.") from exc
            if lo <= 0 or hi < lo:
                raise ValueError(f"Invalid line range `{tok}`{ctx_suffix}.")
            ranges.append((lo, hi))
        else:
            try:
                ln = int(tok)
            except ValueError as exc:
                raise ValueError(f"Invalid line number `{tok}`{ctx_suffix}.") from exc
            if ln <= 0:
                raise ValueError(f"Invalid line number `{tok}`{ctx_suffix}.")
            ranges.append((ln, ln))
    if not ranges:
        raise ValueError(f"Empty line range{ctx_suffix}.")
    return ranges


def parse_hunk_spec(raw_spec: str) -> tuple[str, list[tuple[int, int]] | None]:
    """Parse `'H007'` or `'H007:1-31,52'` into `(hunk_id, ranges_or_None)`."""
    spec = str(raw_spec).strip()
    m = HUNK_SPEC_RE.match(spec)
    if not m:
        raise ValueError(
            f"Invalid hunk selector `{raw_spec}`. Expected `H001` or `H001:10-25,40`."
        )
    hid = m.group(1)
    range_part = m.group(2)
    if not range_part:
        return hid, None
    return hid, parse_line_ranges(range_part, raw_spec)


def match_slice_rows(
    anchors: dict[int, int], ranges: list[tuple[int, int]] | None
) -> list[int]:
    if ranges is None:
        return sorted(anchors.keys())
    matched: list[int] = []
    for row_idx, anchor in sorted(anchors.items()):
        if any(lo <= anchor <= hi for lo, hi in ranges):
            matched.append(row_idx)
    return matched
