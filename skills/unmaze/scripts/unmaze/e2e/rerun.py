"""Match file changes and the QA planner’s decisions to saved scenarios."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from unmaze.e2e.results import path_covers
from unmaze.e2e.runs import run_dir, saved_by_id, saved_scenarios
from unmaze.e2e.scenarios import load_plan
from unmaze.git import git_output
from unmaze.json_files import write_json


_TEST_OR_DOC_RE = re.compile(
    r"(^|/)(tests?|__tests__|e2e|cypress|docs?)/|\.(test|spec)\.[a-z]+$|_test\.(py|go)$|(^|/)test_[^/]+\.py$|\.(md|mdx|rst|txt)$",
    re.I,
)


def _failed_scenario(sc: dict[str, Any] | None) -> bool:
    if not isinstance(sc, dict):
        return False
    if sc.get("status") == "fail":
        return True
    return any(isinstance(st, dict) and st.get("status") == "fail" for st in (sc.get("steps") or []))


def affected(repo: str, branch: str | None, since: str) -> dict[str, Any]:
    """Split the saved scenarios into the ones to run again and the ones whose files didn't change.

    A scenario is affected when any changed file (committed since `since`, or uncommitted now) is one
    of its `files` or sits inside a folder it lists. A scenario with no `files`, or one that failed on
    the previous run, always runs again. Changes that only touch tests or docs affect no passing check.
    """
    folder = run_dir(repo, branch)
    committed = git_output(["diff", "--name-only", f"{since}..HEAD"], repo) or ""
    dirty = git_output(["diff", "--name-only", "HEAD"], repo) or ""
    changed = sorted({ln.strip() for ln in (committed + "\n" + dirty).splitlines() if ln.strip()})
    code_changed = [p for p in changed if not _TEST_OR_DOC_RE.search(p)]
    rerun, keep, failed = [], [], []
    for sc in saved_scenarios(folder):
        sid = sc.get("id")
        if _failed_scenario(sc):
            failed.append(sid)
            rerun.append(sid)
            continue
        files = [str(f) for f in sc.get("files") or []]
        hit = not files or any(path_covers(p, f) for p in code_changed for f in files)
        (rerun if hit and code_changed else keep).append(sid)
    return {
        "since": since,
        "changed_files": changed,
        "only_tests_or_docs": bool(changed) and not code_changed,
        "failed": failed,
        "rerun": rerun,
        "keep": keep,
    }


_DECISION_HEAD_RE = re.compile(r"^##\s+Run again or keep\s*$", re.M | re.I)
_DECISION_RE = re.compile(r"^\s*[-*]\s*(S\d+)\s*[—–:-]+\s*(run again|keep)\b\s*[—–:-]*\s*(.*)$", re.I)


def parse_decisions(answer: str) -> dict[str, tuple[str, str]]:
    """`- S3 — run again — why` / `- S5 — keep — why` lines under the planner's `## Run again or keep`."""
    head = _DECISION_HEAD_RE.search(answer)
    if not head:
        return {}
    section = answer[head.end() :]
    nxt = re.search(r"^##\s", section, re.M)
    out: dict[str, tuple[str, str]] = {}
    for ln in (section[: nxt.start()] if nxt else section).splitlines():
        m = _DECISION_RE.match(ln)
        if m:
            out[m.group(1)] = (m.group(2).lower(), m.group(3).strip())
    return out


def triage(repo: str, branch: str | None, since: str, answer: str) -> dict[str, Any]:
    """Narrow `affected` by behavior: of the saved passing/skipped scenarios whose files changed, the
    planner may keep one when it says why the change can't alter anything its steps do or show. A
    previously failed scenario, an undecided scenario, or a keep without a reason always runs again."""
    folder = run_dir(repo, branch)
    aff = affected(repo, branch, since)
    decisions = parse_decisions(answer)
    saved = saved_by_id(folder)
    plan = load_plan(folder)
    file_reason = "only tests or docs changed" if aff["only_tests_or_docs"] else "no file it exercises changed"
    keep = [{"id": sid, "by": "files", "why": file_reason} for sid in aff["keep"]]
    run, undecided = [], []
    for sid in aff["rerun"]:
        if _failed_scenario(saved.get(sid)):
            run.append(sid)
            continue
        verdict, why = decisions.get(sid, ("", ""))
        if verdict == "keep" and why and sid in saved:
            keep.append({"id": sid, "by": "behavior", "why": why})
            continue
        if not verdict:
            undecided.append(sid)
        run.append(sid)
    new = [sid for sid in plan if sid not in saved]
    order = {sid: i for i, sid in enumerate(plan)}
    run = sorted(set(run) | set(new), key=lambda s: order.get(s, len(order)))
    short = since[:7]
    by_why: dict[str, list[str]] = {}
    for k in keep:
        by_why.setdefault(k["why"], []).append(k["id"])
    carried = "; ".join(f"{', '.join(ids)} ({why.rstrip('.')})" for why, ids in by_why.items())
    out = {
        "since": since,
        "head": git_output(["rev-parse", "HEAD"], repo),
        "changed_files": aff["changed_files"],
        "only_tests_or_docs": aff["only_tests_or_docs"],
        "files_would_rerun": aff["rerun"],
        "run": run,
        "new": new,
        "keep": keep,
        "undecided": undecided,
        "carried_note": f"Carried over from {short} without running again: {carried}." if keep else "",
    }
    write_json(folder / "rerun.json", out)
    return out
