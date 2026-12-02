"""Manage exported GIFs, freshness checks, and reuse of base recordings."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import time
from typing import Any

from unmaze.e2e.runs import run_dir
from unmaze.e2e.scenarios import load_plan
from unmaze.json_files import read_json, write_json


def gif_names(sid: str, entry: dict[str, Any]) -> tuple[list[str], list[str]]:
    n = len(entry["steps"])
    after = [f"{sid}-step{i}.gif" for i in range(1, n + 1)]
    before = [f"{sid}-step{i}-before.gif" for i in range(1, n + 1)] if entry["compare"] else []
    return after, before


def before_ledger(folder: Path) -> dict[str, Any]:
    try:
        data = read_json(folder / "before.json")
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def missing_gifs(repo: str, branch: str | None, ids: list[str]) -> dict[str, dict[str, list[str]]]:
    """Planned GIFs of these scenarios that are not in media/, or are older than the last preflight (a GIF left
    from an earlier run doesn't count for a scenario being run again). Reused "before" GIFs count as they are."""
    folder = run_dir(repo, branch)
    plan = load_plan(folder)
    try:
        pre = read_json(folder / "preflight.json")
    except (OSError, json.JSONDecodeError):
        pre = {}
    since = float(pre.get("started_at") or 0)
    reused = {r["id"]: set(r.get("before_gifs") or []) for r in pre.get("browser") or [] if r.get("before") == "reuse"}
    out = {}
    for sid in ids:
        entry = plan.get(sid)
        if not entry or entry["kind"] != "browser":
            continue
        after, before = gif_names(sid, entry)

        def fresh(name: str, ok_old: bool = False) -> bool:
            path = folder / "media" / name
            return path.is_file() and (ok_old or path.stat().st_mtime >= since)

        out[sid] = {
            "missing": [g for g in after if not fresh(g)],
            "missing_before": [g for g in before if not fresh(g, g in reused.get(sid, set()))],
        }
    return out


def before_done(repo: str, branch: str | None, sid: str, base_sha: str) -> list[str]:
    folder = run_dir(repo, branch)
    entry = load_plan(folder).get(sid)
    if not entry or not entry["compare"]:
        return [f"{sid} is not a `Compare: yes` scenario in scenarios.md"]
    _, before = gif_names(sid, entry)
    have = [g for g in before if (folder / "media" / g).is_file()]
    if not have:
        return [f"{sid} has no before GIFs in media/"]
    ledger = before_ledger(folder)
    ledger[sid] = {"base_sha": base_sha, "plan_hash": entry["hash"], "gifs": have,
                   "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    write_json(folder / "before.json", ledger)
    return []


def take_gif(repo: str, branch: str | None, name: str, downloads: Path, max_age: float) -> Path:
    """Move the newest `<name>` (or a browser-renamed `<stem> (1).gif`) from Downloads into media/."""
    stem = Path(name).stem
    now = time.time()
    candidates = [
        p for p in downloads.glob(f"{stem}*.gif")
        if p.is_file() and (p.name == name or p.name.startswith(f"{stem} (")) and now - p.stat().st_mtime <= max_age
    ]
    if not candidates:
        raise SystemExit(
            f"Error: no {name} in {downloads} from the last {int(max_age)} seconds; export the GIF again."
        )
    newest = max(candidates, key=lambda p: p.stat().st_mtime)
    media = run_dir(repo, branch) / "media"
    media.mkdir(parents=True, exist_ok=True)
    target = media / name
    shutil.move(str(newest), target)
    return target
