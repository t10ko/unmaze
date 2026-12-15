"""Locate a branch’s saved runs and validate the evidence in its results."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from unmaze.e2e.results import E2EResultsError, load_results
from unmaze.e2e.scenarios import planned_scenarios
from unmaze.git import current_branch, git_output, git_state_dir, slugify
from unmaze.json_files import read_json


def run_dir(repo: str, branch: str | None) -> Path:
    state_dir = git_state_dir(repo)
    if not state_dir:
        raise SystemExit("Error: not inside a git repository.")
    branch = branch or current_branch(repo)
    if not branch:
        raise SystemExit("Error: detached HEAD (for example mid-rebase); pass --branch <the PR's head branch>.")
    return state_dir / "e2e" / slugify(branch)


def status(repo: str, branch: str | None, sha: str | None = None) -> dict[str, Any]:
    """`stale` means the checks ran on a different commit than `sha` (default: HEAD), so they need a
    rerun. Uncommitted changes alone never make a run stale: rerunning on a dirty tree would only
    produce another dirty run, so they're reported separately."""
    folder = run_dir(repo, branch)
    results_path = folder / "results.json"
    target = git_output(["rev-parse", sha or "HEAD"], repo)
    out: dict[str, Any] = {
        "dir": str(folder),
        "scenarios": str(folder / "scenarios.md") if (folder / "scenarios.md").is_file() else None,
        "results": None,
        "tested_sha": None,
        "compared_with": target,
        "stale": False,
        "stale_reason": None,
        "uncommitted_changes": False,
        "has_failures": False,
        "counts": None,
    }
    if not results_path.is_file():
        return out
    out["results"] = str(results_path)
    try:
        raw = read_json(results_path)
    except (OSError, json.JSONDecodeError):
        raw = None
    if not isinstance(raw, dict):
        out.update(stale=True, stale_reason="unreadable")
        return out
    tested = str(raw.get("tested_sha") or "").strip().lower()
    out["tested_sha"] = tested or None
    out["uncommitted_changes"] = raw.get("uncommitted_changes") is True
    if not tested or not target or not target.lower().startswith(tested):
        out.update(stale=True, stale_reason="older_commit")
    scenarios = raw.get("scenarios") if isinstance(raw.get("scenarios"), list) else []
    out["counts"] = {
        k: sum(1 for s in scenarios if isinstance(s, dict) and s.get("status") == k)
        for k in ("pass", "fail", "skipped")
    }
    out["has_failures"] = bool(out["counts"]["fail"]) or any(
        isinstance(s, dict)
        and any(isinstance(st, dict) and st.get("status") == "fail" for st in (s.get("steps") or []))
        for s in scenarios
    )
    return out


def saved_scenarios(folder: Path) -> list[dict[str, Any]]:
    try:
        raw = read_json(folder / "results.json")
    except (OSError, json.JSONDecodeError):
        return []
    scenarios = raw.get("scenarios") if isinstance(raw, dict) else None
    return [s for s in scenarios if isinstance(s, dict)] if isinstance(scenarios, list) else []


def saved_by_id(folder: Path) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in saved_scenarios(folder) if s.get("id")}


def check(repo: str, branch: str | None) -> list[str]:
    folder = run_dir(repo, branch)
    try:
        model = load_results(folder / "results.json")
    except E2EResultsError as exc:
        return [str(exc)]
    problems = []
    scenarios_md = folder / "scenarios.md"
    if scenarios_md.is_file():
        plan = planned_scenarios(scenarios_md.read_text(encoding="utf-8"))
        ran = {sc["id"]: sc["kind"] for sc in model["scenarios"]}
        for sid, kind in plan.items():
            if sid not in ran:
                problems.append(f"- {sid} is in scenarios.md but not in results.json; run it or mark it skipped with a note.")
            elif kind and ran[sid] != kind:
                problems.append(f"- {sid} is a {kind} scenario in scenarios.md but `{ran[sid]}` in results.json.")
    on_current_branch = branch is None or branch == current_branch(repo)
    head = git_output(["rev-parse", "HEAD"], repo)
    if on_current_branch and head and not head.lower().startswith(model["tested_sha"]):
        problems.append(f"- `tested_sha` is {model['tested_sha']}, but HEAD is {head}; record the commit you tested.")
    for sc in model["scenarios"]:
        if sc["status"] == "pass" and any(st["status"] != "pass" for st in sc["steps"]):
            problems.append(f"- {sc['id']} is marked pass, but not every step passed.")
        for n, st in enumerate(sc["steps"], 1):
            if st["status"] != "pass":
                continue
            if sc["kind"] == "browser" and not (st["gif"] or st["compare_gif"]):
                problems.append(f"- {sc['id']} step {n}: a passing browser step needs its GIF in media/.")
            if sc["kind"] in ("api", "job") and not st.get("response"):
                problems.append(f"- {sc['id']} step {n}: a passing {sc['kind']} step needs the `response` it got.")
    return problems
