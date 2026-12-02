"""Fetch pull request activity, CODEOWNERS and team membership with gh."""

from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from typing import Any, Callable

from unmaze.github.activity import normalize_graphql, parse_pr_url
from unmaze.owners import rules as codeowners


GRAPHQL_QUERY = Path(__file__).with_name("activity.graphql").read_text(encoding="utf-8")


def fetch_pr_activity(
    pr_url: str | None,
    *,
    cwd: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    owners: bool = True,
) -> dict[str, Any] | None:
    """Ask `gh` for the PR's reviews, checks and comments. Returns None on any failure.

    `owners=False` skips the CODEOWNERS and team lookups (a snapshot-only refresh doesn't need them).
    """
    parts = parse_pr_url(pr_url)
    if not parts:
        return None
    cmd = ["gh", "api", "graphql"]
    if parts["host"] != "github.com":
        cmd += ["--hostname", parts["host"]]
    cmd += [
        "-f", f"query={GRAPHQL_QUERY}",
        "-F", f"owner={parts['owner']}",
        "-F", f"name={parts['repo']}",
        "-F", f"number={parts['number']}",
    ]
    run = runner or subprocess.run
    try:
        res = run(cmd, cwd=cwd, text=True, capture_output=True, check=False, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0 or not res.stdout.strip():
        return None
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return None
    activity = normalize_graphql(data)
    if activity is not None and owners:
        activity["owners"] = fetch_owners(parts, activity.get("base_sha"), activity.get("author"), cwd=cwd, runner=run)
    return activity


def _gh_lines(
    args: list[str], parts: dict[str, Any], cwd: str | None, run: Callable[..., subprocess.CompletedProcess[str]]
) -> list[str] | None:
    cmd = ["gh", "api"]
    if parts["host"] != "github.com":
        cmd += ["--hostname", parts["host"]]
    try:
        res = run(cmd + args, cwd=cwd, text=True, capture_output=True, check=False, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()]


def fetch_owners(
    parts: dict[str, Any],
    base_sha: str | None,
    author: str | None,
    *,
    cwd: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any] | None:
    """CODEOWNERS at the PR's base, plus who is in each team owning a changed file.

    Returns None when the repo has no CODEOWNERS or `gh` can't read it. A team whose members
    can't be read (it needs `read:org`) maps to None, so the board can say "maybe approved".
    """
    run = runner or subprocess.run
    repo = f"repos/{parts['owner']}/{parts['repo']}"
    files = _gh_lines([f"{repo}/pulls/{parts['number']}/files", "--paginate", "--jq", ".[].filename"], parts, cwd, run)
    if files is None:
        return None
    ref = f"?ref={base_sha}" if base_sha else ""
    text, found = None, None
    for path in codeowners.CODEOWNERS_PATHS:
        lines = _gh_lines([f"{repo}/contents/{path}{ref}", "--jq", ".content"], parts, cwd, run)
        if not lines:
            continue
        try:
            text = base64.b64decode("".join(lines)).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        found = path
        break
    if not text or not found:
        return None
    rules = codeowners.parse_codeowners(text)
    members: dict[str, list[str] | None] = {}
    for team in codeowners.teams_in(rules, files)[: codeowners.MAX_TEAMS_TO_RESOLVE]:
        org, _, slug = team.partition("/")
        logins = _gh_lines([f"orgs/{org}/teams/{slug}/members", "--paginate", "--jq", ".[].login"], parts, cwd, run)
        members[team] = logins
    return {"codeowners_path": found, "codeowners_text": text, "author": author or "", "team_members": members}
