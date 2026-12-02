"""Read workflow JSON files and persist human-edited plans."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any, *, ensure_ascii: bool = True) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=ensure_ascii) + "\n", encoding="utf-8")


def write_plan(path: Path, plan: dict[str, Any]) -> None:
    write_json(path, plan, ensure_ascii=False)
