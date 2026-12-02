"""Read the QA plan and its numbered steps from scenarios.md."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Any


_PLAN_SCENARIO_RE = re.compile(r"^###\s+(S\d+)\b", re.M)
_PLAN_KIND_RE = re.compile(r"^-\s*Kind:\s*(browser|api|job)\b", re.M)
_STEP_RE = re.compile(r"^\s+\d+\.\s")
_TOP_BULLET_RE = re.compile(r"^-\s*[A-Za-z]")


def scenario_blocks(text: str) -> dict[str, str]:
    """Scenario id -> its `### S<n> — title` block from scenarios.md, word for word."""
    heads = list(_PLAN_SCENARIO_RE.finditer(text))
    blocks: dict[str, str] = {}
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        blocks[m.group(1)] = text[m.start() : end].split("\n## ", 1)[0].rstrip() + "\n"
    return blocks


def _kind(block: str) -> str | None:
    match = _PLAN_KIND_RE.search(block)
    return match.group(1) if match else None


def planned_scenarios(text: str) -> dict[str, str | None]:
    """Map each scenario ID in the QA plan to its kind."""
    return {sid: _kind(block) for sid, block in scenario_blocks(text).items()}


def scenario_steps(block: str) -> list[str]:
    """The text of each numbered step under a block's `- Steps:` line."""
    lines = block.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.match(r"^-\s*Steps:", ln)), None)
    if start is None:
        return []
    steps: list[str] = []
    for ln in lines[start + 1 :]:
        if _TOP_BULLET_RE.match(ln):
            break
        if _STEP_RE.match(ln):
            steps.append(ln.strip())
        elif steps and ln.strip():
            steps[-1] += " " + ln.strip()
    return steps


def load_plan(folder: Path) -> dict[str, dict[str, Any]]:
    path = folder / "scenarios.md"
    if not path.is_file():
        return {}
    plan: dict[str, dict[str, Any]] = {}
    for sid, block in scenario_blocks(path.read_text(encoding="utf-8")).items():
        compare = re.search(r"^-\s*Compare:\s*yes\b", block, re.M | re.I)
        plan[sid] = {
            "kind": _kind(block),
            "compare": bool(compare),
            "steps": scenario_steps(block),
            # Whitespace-insensitive, so re-wrapping a line keeps the reused "before" GIFs.
            "hash": hashlib.sha256(" ".join(block.split()).encode("utf-8")).hexdigest()[:12],
        }
    return plan
