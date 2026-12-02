"""Check the app, worktrees and project prerequisites and plan recording work."""

from __future__ import annotations

import os
from pathlib import Path
import ssl
import subprocess
import time
from typing import Any
import urllib.error
from urllib.parse import urlparse
import urllib.request

from unmaze.e2e.recordings import before_ledger, gif_names
from unmaze.e2e.runs import run_dir, saved_by_id
from unmaze.e2e.scenarios import load_plan
from unmaze.git import git_output
from unmaze.json_files import write_json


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
    top = git_output(["rev-parse", "--show-toplevel"], cwd) if cwd and os.path.isdir(cwd) else None
    info.update(port=port, served_from=cwd, worktree=top, head=git_output(["rev-parse", "HEAD"], top) if top else None)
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


def preflight(repo: str, branch: str | None, url: str, base_url: str | None, base_sha: str | None,
              checks: list[str], ids: list[str], downloads: Path) -> dict[str, Any]:
    folder = run_dir(repo, branch)
    repo_top = git_output(["rev-parse", "--show-toplevel"], repo)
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
    ledger = before_ledger(folder)
    saved = saved_by_id(folder)
    browser, other = [], []
    for sid, entry in plan.items():
        if ids and sid not in ids:
            continue
        if entry["kind"] != "browser":
            other.append(sid)
            continue
        if not entry["steps"]:
            problems.append(f"- {sid} is a browser scenario with no numbered steps, so no step can get its GIF.")
        after, before = gif_names(sid, entry)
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
    write_json(folder / "preflight.json", out)
    return out
