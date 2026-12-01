#!/usr/bin/env python3
"""Where unmaze:e2e keeps a branch's end-to-end checks, and small helpers around them.

Everything lives inside the repository's git directory, so it is never committed, survives
across sessions, and is shared by every worktree of the same clone:

    <git-common-dir>/unmaze/e2e/<branch-slug>/scenarios.md    # the QA plan (only the QA subagent writes it)
    <git-common-dir>/unmaze/e2e/<branch-slug>/results.json    # the latest run (references/e2e-results.md)
    <git-common-dir>/unmaze/e2e/<branch-slug>/media/          # one GIF per browser step
    <git-common-dir>/unmaze/e2e/<branch-slug>/before.json     # which base commit each scenario's "before" GIFs show
    <git-common-dir>/unmaze/e2e/<branch-slug>/rerun.json      # the last rerun's run/keep decision and why

Commands:
    dir          print (and create) the branch's folder
    status       JSON: the folder, the results file if any, the commit it tested, and whether it's stale
    check        validate results.json, including "a passing browser step has its GIF"
    take-gif     move a GIF the browser just downloaded into media/
    affected     which saved scenarios exercise files changed since a commit (the rest can be carried over)
    blocks       print saved scenarios from scenarios.md word for word (for a rerun brief)
    triage       combine `affected` with the planner's "run again or keep" answer into rerun.json
    preflight    before any runner starts: the app answers from the right worktree, project checks pass,
                 and every browser step has its GIF name and its "before" plan (record, or reuse)
    gifs         which planned GIFs of some scenarios are not in media/ yet
    before-done  record that a scenario's "before" GIFs show a given base commit, so reruns reuse them
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import time
from typing import Any
from urllib.parse import urlparse
import urllib.error
import urllib.request

UNMAZE_SCRIPTS = Path(__file__).resolve().parents[2] / "unmaze" / "scripts"
sys.path.insert(0, str(UNMAZE_SCRIPTS))

from board_registry import _git, current_branch, git_state_dir, slugify  # noqa: E402
import e2e_results  # noqa: E402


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
    target = _git(["rev-parse", sha or "HEAD"], repo)
    out: dict[str, Any] = {
        "dir": str(folder),
        "scenarios": str(folder / "scenarios.md") if (folder / "scenarios.md").is_file() else None,
        "results": None,
        "tested_sha": None,
        "compared_with": target,
        "stale": False,
        "stale_reason": None,
        "uncommitted_changes": False,
        "counts": None,
    }
    if not results_path.is_file():
        return out
    out["results"] = str(results_path)
    try:
        raw = json.loads(results_path.read_text(encoding="utf-8"))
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
    return out


_PLAN_SCENARIO_RE = re.compile(r"^###\s+(S\d+)\b", re.M)
_PLAN_KIND_RE = re.compile(r"^-\s*Kind:\s*(browser|api|job)\b", re.M)


def planned_scenarios(text: str) -> dict[str, str | None]:
    """Scenario id -> kind, read from the QA plan's `### S<n> — title` blocks and `- Kind:` lines."""
    heads = list(_PLAN_SCENARIO_RE.finditer(text))
    plan: dict[str, str | None] = {}
    for i, m in enumerate(heads):
        block = text[m.end() : heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        block = block.split("\n## ", 1)[0]
        kind = _PLAN_KIND_RE.search(block)
        plan[m.group(1)] = kind.group(1) if kind else None
    return plan


def check(repo: str, branch: str | None) -> list[str]:
    folder = run_dir(repo, branch)
    try:
        model = e2e_results.load_results(folder / "results.json")
    except e2e_results.E2EResultsError as exc:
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
    head = _git(["rev-parse", "HEAD"], repo)
    if on_current_branch and head and not head.lower().startswith(model["tested_sha"]):
        problems.append(f"- `tested_sha` is {model['tested_sha']}, but HEAD is {head}; record the commit you tested.")
    for sc in model["scenarios"]:
        if sc["status"] == "pass" and any(st["status"] != "pass" for st in sc["steps"]):
            problems.append(f"- {sc['id']} is marked pass, but not every step passed.")
        for n, st in enumerate(sc["steps"], 1):
            if st["status"] != "pass":
                continue
            if sc["kind"] == "browser" and not st["gif"]:
                problems.append(f"- {sc['id']} step {n}: a passing browser step needs its GIF in media/.")
            if sc["kind"] in ("api", "job") and not st.get("response"):
                problems.append(f"- {sc['id']} step {n}: a passing {sc['kind']} step needs the `response` it got.")
    return problems


_TEST_OR_DOC_RE = re.compile(
    r"(^|/)(tests?|__tests__|e2e|cypress|docs?)/|\.(test|spec)\.[a-z]+$|_test\.(py|go)$|(^|/)test_[^/]+\.py$|\.(md|mdx|rst|txt)$",
    re.I,
)


def affected(repo: str, branch: str | None, since: str) -> dict[str, Any]:
    """Split the saved scenarios into the ones to run again and the ones whose files didn't change.

    A scenario is affected when any changed file (committed since `since`, or uncommitted now) is one
    of its `files` or sits inside a folder it lists. A scenario with no `files` is always affected.
    Changes that only touch tests or docs affect nothing.
    """
    folder = run_dir(repo, branch)
    committed = _git(["diff", "--name-only", f"{since}..HEAD"], repo) or ""
    dirty = _git(["diff", "--name-only", "HEAD"], repo) or ""
    changed = sorted({ln.strip() for ln in (committed + "\n" + dirty).splitlines() if ln.strip()})
    code_changed = [p for p in changed if not _TEST_OR_DOC_RE.search(p)]
    try:
        raw = json.loads((folder / "results.json").read_text(encoding="utf-8"))
        scenarios = [s for s in raw.get("scenarios", []) if isinstance(s, dict)]
    except (OSError, json.JSONDecodeError, AttributeError):
        scenarios = []
    rerun, keep = [], []
    for sc in scenarios:
        files = [str(f) for f in sc.get("files") or []]
        hit = not files or any(e2e_results._path_covers(p, f) for p in code_changed for f in files)
        (rerun if hit and code_changed else keep).append(sc.get("id"))
    return {
        "since": since,
        "changed_files": changed,
        "only_tests_or_docs": bool(changed) and not code_changed,
        "rerun": rerun,
        "keep": keep,
    }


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
        kind = _PLAN_KIND_RE.search(block)
        compare = re.search(r"^-\s*Compare:\s*yes\b", block, re.M | re.I)
        plan[sid] = {
            "kind": kind.group(1) if kind else None,
            "compare": bool(compare),
            "steps": scenario_steps(block),
            # Whitespace-insensitive, so re-wrapping a line keeps the reused "before" GIFs.
            "hash": hashlib.sha256(" ".join(block.split()).encode("utf-8")).hexdigest()[:12],
        }
    return plan


def _saved_results(folder: Path) -> dict[str, dict[str, Any]]:
    try:
        raw = json.loads((folder / "results.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    scenarios = raw.get("scenarios") if isinstance(raw, dict) else None
    return {s["id"]: s for s in scenarios or [] if isinstance(s, dict) and s.get("id")}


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
    """Narrow `affected` by behavior: of the saved scenarios whose files changed, the planner may keep one when it
    says why the change can't alter anything its steps do or show; a kept scenario carries over its last result,
    pass, fail or skipped. A scenario it doesn't decide, or keeps without a reason, runs again."""
    folder = run_dir(repo, branch)
    aff = affected(repo, branch, since)
    decisions = parse_decisions(answer)
    saved = _saved_results(folder)
    plan = load_plan(folder)
    file_reason = "only tests or docs changed" if aff["only_tests_or_docs"] else "no file it exercises changed"
    keep = [{"id": sid, "by": "files", "why": file_reason} for sid in aff["keep"]]
    run, undecided = [], []
    for sid in aff["rerun"]:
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
        "head": _git(["rev-parse", "HEAD"], repo),
        "changed_files": aff["changed_files"],
        "only_tests_or_docs": aff["only_tests_or_docs"],
        "files_would_rerun": aff["rerun"],
        "run": run,
        "new": new,
        "keep": keep,
        "undecided": undecided,
        "carried_note": f"Carried over from {short} without running again: {carried}." if keep else "",
    }
    (folder / "rerun.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def _probe(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "unmaze-e2e-preflight"})
    attempts = [(ssl.create_default_context(), "")]
    if url.startswith("https:"):
        attempts.append((ssl._create_unverified_context(), "certificate not trusted by Python (the browser may trust it)"))
    for ctx, note in attempts:
        try:
            with urllib.request.urlopen(req, timeout=10, context=ctx) as res:
                return {"status": res.status, "note": note}
        except urllib.error.HTTPError as exc:
            return {"status": exc.code, "note": note}
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLError) and not note and len(attempts) > 1:
                continue
            return {"status": None, "error": str(exc.reason)}
        except (OSError, ValueError) as exc:
            return {"status": None, "error": str(exc)}
    return {"status": None, "error": "no answer"}


def _listener(port: int) -> dict[str, Any]:
    """The process listening on a local port and the folder it runs from (needs lsof)."""
    def lsof(*args: str) -> str:
        try:
            return subprocess.run(["lsof", *args], capture_output=True, text=True, timeout=5, check=False).stdout
        except (OSError, subprocess.SubprocessError):
            return ""
    out = lsof("-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fp")
    pid = next((ln[1:] for ln in out.splitlines() if ln.startswith("p")), None)
    if not pid:
        return {}
    cwd = next((ln[1:] for ln in lsof("-a", "-p", pid, "-d", "cwd", "-Fn").splitlines() if ln.startswith("n")), None)
    return {"pid": int(pid), "cwd": cwd}


def _serving(url: str, repo_top: str | None, want_same: bool) -> tuple[dict[str, Any], list[str]]:
    """Does `url` answer, and from which worktree? want_same: the app under test must be this worktree; the
    base version must be another one."""
    info: dict[str, Any] = {"url": url, **_probe(url)}
    problems = []
    if info.get("status") is None:
        problems.append(f"- {url} does not answer: {info.get('error')}. Start it the way the project notes say.")
    elif info["status"] >= 500:
        problems.append(f"- {url} answers HTTP {info['status']}.")
    parsed = urlparse(url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    owner = _listener(port)
    cwd = owner.get("cwd")
    top = _git(["rev-parse", "--show-toplevel"], cwd) if cwd and os.path.isdir(cwd) else None
    info.update(port=port, served_from=cwd, worktree=top, head=_git(["rev-parse", "HEAD"], top) if top else None)
    if top and repo_top:
        same = os.path.realpath(top) == os.path.realpath(repo_top)
        if want_same and not same:
            problems.append(f"- Port {port} is served from {top}, not from this worktree ({repo_top}). Use a free port.")
        if not want_same and same:
            problems.append(f"- The base version's port {port} is served from this worktree, so it shows the new code.")
    return info, problems


def _check_commands(checks: list[str], cwd: str) -> tuple[list[dict[str, Any]], list[str]]:
    results, problems = [], []
    for spec in checks:
        name, _, cmd = spec.partition("=")
        if not cmd:
            name, cmd = spec, spec
        try:
            res = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=120, check=False)
            ok, text = res.returncode == 0, (res.stdout + res.stderr).strip()
        except subprocess.TimeoutExpired:
            ok, text = False, "timed out after 120 seconds"
        tail = "\n".join(text.splitlines()[-8:])[-600:]
        results.append({"name": name.strip(), "ok": ok, "output": tail})
        if not ok:
            problems.append(f"- Check `{name.strip()}` failed:\n{tail}")
    return results, problems


def _gif_names(sid: str, entry: dict[str, Any]) -> tuple[list[str], list[str]]:
    n = len(entry["steps"])
    after = [f"{sid}-step{i}.gif" for i in range(1, n + 1)]
    before = [f"{sid}-step{i}-before.gif" for i in range(1, n + 1)] if entry["compare"] else []
    return after, before


def _before_ledger(folder: Path) -> dict[str, Any]:
    try:
        data = json.loads((folder / "before.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def preflight(repo: str, branch: str | None, url: str, base_url: str | None, base_sha: str | None,
              checks: list[str], ids: list[str], downloads: Path) -> dict[str, Any]:
    folder = run_dir(repo, branch)
    repo_top = _git(["rev-parse", "--show-toplevel"], repo)
    problems: list[str] = []
    warnings: list[str] = []
    app, found = _serving(url, repo_top, want_same=True)
    problems += found
    base = None
    if base_url:
        base, found = _serving(base_url, repo_top, want_same=False)
        problems += found
        base_sha = base_sha or base.get("head")
    check_results, found = _check_commands(checks, repo_top or repo)
    problems += found
    if not downloads.is_dir() or not os.access(downloads, os.W_OK):
        problems.append(f"- {downloads} is not a writable folder; GIF exports land there before take-gif moves them.")
    plan = load_plan(folder)
    if not plan:
        problems.append("- scenarios.md has no scenarios; plan first.")
    unknown = [i for i in ids if i not in plan]
    if unknown:
        problems.append(f"- Not in scenarios.md: {', '.join(unknown)}.")
    ledger = _before_ledger(folder)
    saved = _saved_results(folder)
    browser, other = [], []
    for sid, entry in plan.items():
        if ids and sid not in ids:
            continue
        if entry["kind"] != "browser":
            other.append(sid)
            continue
        if not entry["steps"]:
            problems.append(f"- {sid} is a browser scenario with no numbered steps, so no step can get its GIF.")
        after, before = _gif_names(sid, entry)
        for n, text in enumerate(entry["steps"], 1):
            if "look at" not in text.lower():
                warnings.append(f"- {sid} step {n} names no 'Look at'; mark the spot its Expected names.")
        row: dict[str, Any] = {"id": sid, "gifs": after}
        if before:
            rec = ledger.get(sid) or {}
            kept = [g for g in rec.get("gifs") or [] if (folder / "media" / g).is_file()]
            if base_sha and rec.get("base_sha") == base_sha and rec.get("plan_hash") == entry["hash"] and kept == rec.get("gifs"):
                row["before"] = "reuse"
                row["before_gifs"] = kept
                notes = {
                    n: st.get("before_note")
                    for n, st in enumerate((saved.get(sid) or {}).get("steps") or [], 1)
                    if isinstance(st, dict) and st.get("before_note")
                }
                if notes:
                    row["before_notes"] = notes
            else:
                row["before"] = "record"
                row["before_gifs"] = before
        browser.append(row)
    out = {
        "ok": not problems,
        "started_at": time.time(),
        "app": app,
        "base": base,
        "base_sha": base_sha,
        "checks": check_results,
        "browser": browser,
        "other": other,
        "problems": problems,
        "warnings": warnings,
    }
    (folder / "preflight.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out


def missing_gifs(repo: str, branch: str | None, ids: list[str]) -> dict[str, dict[str, list[str]]]:
    """Planned GIFs of these scenarios that are not in media/, or are older than the last preflight (a GIF left
    from an earlier run doesn't count for a scenario being run again). Reused "before" GIFs count as they are."""
    folder = run_dir(repo, branch)
    plan = load_plan(folder)
    try:
        pre = json.loads((folder / "preflight.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pre = {}
    since = float(pre.get("started_at") or 0)
    reused = {r["id"]: set(r.get("before_gifs") or []) for r in pre.get("browser") or [] if r.get("before") == "reuse"}
    out = {}
    for sid in ids:
        entry = plan.get(sid)
        if not entry or entry["kind"] != "browser":
            continue
        after, before = _gif_names(sid, entry)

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
    _, before = _gif_names(sid, entry)
    have = [g for g in before if (folder / "media" / g).is_file()]
    if not have:
        return [f"{sid} has no before GIFs in media/"]
    ledger = _before_ledger(folder)
    ledger[sid] = {"base_sha": base_sha, "plan_hash": entry["hash"], "gifs": have,
                   "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (folder / "before.json").write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=os.getcwd(), help="Any path inside the repository (default: cwd)")
    common.add_argument("--branch", default=None, help="Branch name (default: the checked-out branch)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dir", parents=[common], help="Print (and create) the branch's folder")
    p_status = sub.add_parser("status", parents=[common], help="Show the branch's saved checks as JSON")
    p_status.add_argument("--sha", default=None, help="Commit to compare with (default: HEAD), e.g. the PR's head")
    sub.add_parser("check", parents=[common], help="Validate results.json")
    p_gif = sub.add_parser("take-gif", parents=[common], help="Move a just-downloaded GIF into media/")
    p_gif.add_argument("name", help="File name the GIF was exported as, e.g. S1-step2.gif")
    p_gif.add_argument("--downloads", default=str(Path.home() / "Downloads"))
    p_gif.add_argument("--max-age", type=float, default=300, help="Ignore files older than this many seconds")
    p_aff = sub.add_parser("affected", parents=[common], help="Which saved scenarios to run again after new commits")
    p_aff.add_argument("--since", required=True, help="The commit the saved run tested (tested_sha)")
    p_blocks = sub.add_parser("blocks", parents=[common], help="Print saved scenarios word for word")
    p_blocks.add_argument("ids", nargs="+", help="Scenario ids, e.g. S1 S3")
    p_tri = sub.add_parser("triage", parents=[common], help="Decide which saved scenarios to run again")
    p_tri.add_argument("--since", required=True, help="The commit the saved run tested (tested_sha)")
    p_tri.add_argument("--answer", required=True, help="File with the planner's answer (its `## Run again or keep`)")
    p_pre = sub.add_parser("preflight", parents=[common], help="Check everything a run needs before it starts")
    p_pre.add_argument("--url", required=True, help="The app with this change, as the browser opens it")
    p_pre.add_argument("--base-url", default=None, help="The version before the change, for before/after GIFs")
    p_pre.add_argument("--base-sha", default=None, help="The commit the base version runs (default: read from its worktree)")
    p_pre.add_argument("--check", action="append", default=[], metavar="NAME=COMMAND",
                       help="A project check that must exit 0 (seed loaded, test user exists); repeatable")
    p_pre.add_argument("--ids", nargs="*", default=[], help="Only these scenarios (default: all)")
    p_pre.add_argument("--downloads", default=str(Path.home() / "Downloads"))
    p_gifs = sub.add_parser("gifs", parents=[common], help="Planned GIFs of some scenarios that are missing")
    p_gifs.add_argument("ids", nargs="+")
    p_bd = sub.add_parser("before-done", parents=[common], help="Record the base commit a scenario's before GIFs show")
    p_bd.add_argument("id")
    p_bd.add_argument("--base-sha", required=True)
    args = parser.parse_args(argv)

    if args.cmd == "dir":
        folder = run_dir(args.repo, args.branch)
        (folder / "media").mkdir(parents=True, exist_ok=True)
        print(folder)
        return 0
    if args.cmd == "status":
        print(json.dumps(status(args.repo, args.branch, args.sha), indent=2))
        return 0
    if args.cmd == "check":
        problems = check(args.repo, args.branch)
        if problems:
            print("results.json needs fixing:\n" + "\n".join(problems), file=sys.stderr)
            return 2
        counts = status(args.repo, args.branch)["counts"] or {}
        print(
            f"✓ results.json is valid: {counts.get('pass', 0)} passed, {counts.get('fail', 0)} failed, "
            f"{counts.get('skipped', 0)} skipped."
        )
        return 0
    if args.cmd == "affected":
        print(json.dumps(affected(args.repo, args.branch, args.since), indent=2))
        return 0
    if args.cmd == "take-gif":
        print(take_gif(args.repo, args.branch, args.name, Path(args.downloads), args.max_age))
        return 0
    if args.cmd == "blocks":
        blocks = scenario_blocks((run_dir(args.repo, args.branch) / "scenarios.md").read_text(encoding="utf-8"))
        missing = [i for i in args.ids if i not in blocks]
        if missing:
            print(f"Not in scenarios.md: {', '.join(missing)}", file=sys.stderr)
            return 2
        print("\n".join(blocks[i] for i in args.ids), end="")
        return 0
    if args.cmd == "triage":
        print(json.dumps(triage(args.repo, args.branch, args.since, Path(args.answer).read_text(encoding="utf-8")), indent=2))
        return 0
    if args.cmd == "preflight":
        out = preflight(args.repo, args.branch, args.url, args.base_url, args.base_sha, args.check, args.ids,
                        Path(args.downloads))
        print(json.dumps(out, indent=2))
        if not out["ok"]:
            print("Fix these before any runner starts:\n" + "\n".join(out["problems"]), file=sys.stderr)
            return 2
        return 0
    if args.cmd == "gifs":
        out = missing_gifs(args.repo, args.branch, args.ids)
        print(json.dumps(out, indent=2))
        return 2 if any(v["missing"] for v in out.values()) else 0
    if args.cmd == "before-done":
        problems = before_done(args.repo, args.branch, args.id, args.base_sha)
        if problems:
            print(f"{args.id}: " + "; ".join(problems), file=sys.stderr)
            return 2
        print(f"✓ {args.cmd} {args.id}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
