"""Read and write the places of a recording's red marks, saved next to its GIF."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def marks_path(gif: Path) -> Path:
    return gif.with_name(f"{gif.stem}.marks.json")


def parse_marks(text: str) -> dict[str, Any]:
    """Read what `__unmazeMark` returned; raises ValueError when it isn't that."""
    data = json.loads(text)
    if isinstance(data, str):
        data = json.loads(data)
    marks = data.get("marks") if isinstance(data, dict) else None
    if not isinstance(marks, list):
        raise ValueError("expected the JSON that __unmazeMark returned")
    clean = []
    for m in marks:
        if not isinstance(m, dict) or not all(isinstance(m.get(k), (int, float)) for k in ("x", "y", "w", "h")):
            raise ValueError("every mark needs numeric x, y, w and h")
        mark: dict[str, Any] = {"kind": "box", **{k: m[k] for k in ("x", "y", "w", "h")}}
        if str(m.get("label") or "").strip():
            mark["label"] = str(m["label"]).strip()
        clean.append(mark)
    return {"numbered": bool(data.get("numbered")), "marks": clean}


def load_marks(gif: Path) -> dict[str, Any] | None:
    """The marks saved next to a recording, or `None` for one recorded without them."""
    try:
        return parse_marks(marks_path(gif).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def number_key(gif: Path) -> list[str]:
    """The words for a recording whose marks carry numbers; empty when the words are in the recording."""
    saved = load_marks(gif)
    return [m["label"] for m in saved["marks"] if m.get("label")] if saved and saved["numbered"] else []
