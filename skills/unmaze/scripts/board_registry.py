#!/usr/bin/env python3
"""Remember published unmaze boards per branch and nudge Claude to refresh them after new pushes.

State lives inside the repository's git directory (`<git-common-dir>/unmaze/`), so it is never
committed, survives across sessions, and is shared by every worktree of the same clone:

    <git-common-dir>/unmaze/boards.json          # {branch: {url, work_dir, built_sha, ...}}
    <git-common-dir>/unmaze/boards/<slug>/       # durable WORK_DIR: plan.json, visuals/, manifests

Commands:
    work-dir  --key <name>                     print (and create) a durable work dir for a review
    record    --work-dir <dir> --url <artifact> record a published board for its branch
    share-blurb --work-dir <dir> --url <url>   print a ready-to-paste PR description snippet
    status                                     show the board for the current branch as JSON
    pause | resume                             turn automatic refresh nudges off / on for this branch
    hook                                       Claude Code hook entry point (reads hook JSON on stdin)
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

from unmaze.json_files import read_json
from unmaze.git import current_branch, git_output, git_state_dir, pushed_sha, slugify
from unmaze.markdown import build_pr_share_blurb

# A shell word, including quoted parts with spaces: `"credential.helper=!f() { ...; }; f"`.
_SHELL_WORD = r"""(?:[^\s"'\\]|\\.|"(?:[^"\\]|\\.)*"|'[^']*')+"""
# `git push`, `git push -u origin x`, `git -C repo push`, `cd a && git push --force-with-lease`,
# `git -c "credential.helper=!f() { ...; }; f" push https://... HEAD:x`
PUSH_CMD_RE = re.compile(rf"\bgit\b(?:\s+-{{1,2}}[\w-]+(?:[= ]{_SHELL_WORD})?)*\s+push\b")
_GIT_C_RE = re.compile(rf"\bgit\s+-C\s+({_SHELL_WORD})")
_CD_RE = re.compile(rf"(?:^|[;&|(]\s*)cd\s+({_SHELL_WORD})")
# What `git push` prints when it reached a remote (on stderr), so a command that only mentions
# "git push" (a grep pattern, an echo) never counts as a push.
_PUSH_OUTPUT_RE = re.compile(r"(?:^|[\n\"'])To \S+|Everything up-to-date")
SCRIPT_PATH = Path(__file__).resolve()



def load_registry(state_dir: Path) -> dict[str, Any]:
    path = state_dir / "boards.json"
    if not path.is_file():
        return {"boards": {}}
    try:
        data = read_json(path)
    except (OSError, json.JSONDecodeError):
        return {"boards": {}}
    if not isinstance(data, dict) or not isinstance(data.get("boards"), dict):
        return {"boards": {}}
    return data


def save_registry(state_dir: Path, data: dict[str, Any]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "boards.json.tmp"
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(state_dir / "boards.json")


def board_status(cwd: str, *, just_pushed: bool = False) -> dict[str, Any] | None:
    state_dir = git_state_dir(cwd)
    branch = current_branch(cwd)
    if not state_dir or not branch:
        return None
    entry = load_registry(state_dir)["boards"].get(branch)
    if not isinstance(entry, dict):
        return None
    built = str(entry.get("built_sha") or "")
    if just_pushed:
        # A push to a URL (`git push https://... HEAD:x`) leaves the remote-tracking ref behind.
        now_sha = git_output(["rev-parse", "HEAD"], cwd)
    else:
        now_sha = pushed_sha(cwd)
        if now_sha and now_sha == entry.get("seen_sha"):
            # The tracking ref hasn't moved since the board was recorded, so the last pushed
            # commit the hook reported (cleared on every rebuild) is the better guess.
            now_sha = entry.get("notified_sha") or built
    new_commits = None
    if built and now_sha and built != now_sha:
        count = git_output(["rev-list", "--count", f"{built}..{now_sha}"], cwd)
        new_commits = int(count) if count and count.isdigit() else None
    return {
        "branch": branch,
        **entry,
        "current_sha": now_sha,
        "stale": bool(built and now_sha and built != now_sha),
        "new_commits": new_commits,
    }


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

def cmd_work_dir(args: argparse.Namespace) -> int:
    state_dir = git_state_dir(args.repo)
    if not state_dir:
        print("Error: not inside a git repository; use a temporary WORK_DIR instead.", file=sys.stderr)
        return 1
    key = args.key or current_branch(args.repo) or "detached"
    work_dir = state_dir / "boards" / slugify(key)
    work_dir.mkdir(parents=True, exist_ok=True)
    print(work_dir)
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).resolve()
    manifest_path = work_dir / "diff-manifest.json"
    meta: dict[str, Any] = {}
    if manifest_path.is_file():
        meta = read_json(manifest_path).get("meta") or {}
    state_dir = git_state_dir(args.repo)
    if not state_dir:
        print("Error: not inside a git repository, so the board can't be tracked.", file=sys.stderr)
        return 1
    branch = args.branch or meta.get("head_branch") or current_branch(args.repo)
    if not branch:
        print("Error: couldn't tell which branch this board reviews; pass --branch.", file=sys.stderr)
        return 1
    refresh_args = meta.get("refresh_args")
    if not refresh_args:
        print(
            "Note: this review came from staged/working-tree changes or a patch file, so it can't be "
            "refreshed automatically; recording it anyway.",
            file=sys.stderr,
        )
    data = load_registry(state_dir)
    previous = data["boards"].get(branch) or {}
    data["boards"][branch] = {
        "url": args.url,
        "work_dir": str(work_dir),
        "built_sha": args.head_sha or meta.get("head_sha") or pushed_sha(args.repo),
        "seen_sha": pushed_sha(args.repo),
        "pr_url": meta.get("pr_url"),
        "refresh_args": refresh_args,
        "auto_refresh": previous.get("auto_refresh", True),
        "notified_sha": None,
        "updated_at": int(time.time()),
    }
    save_registry(state_dir, data)
    print(json.dumps({"branch": branch, **data["boards"][branch]}, indent=2))
    return 0


def cmd_share_blurb(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir).resolve()
    manifest_path = work_dir / "diff-manifest.json"
    plan_path = work_dir / "plan.json"
    if not manifest_path.is_file() or not plan_path.is_file():
        print(f"Error: expected diff-manifest.json and plan.json in `{work_dir}`.", file=sys.stderr)
        return 1
    manifest = read_json(manifest_path)
    plan = read_json(plan_path)
    e2e = None
    if args.e2e_results:
        from unmaze.e2e import results as e2e_results
        try:
            e2e = e2e_results.prepare(e2e_results.load_results(Path(args.e2e_results)), {}, None)
        except e2e_results.E2EResultsError as exc:
            print(f"E2E results error in `{args.e2e_results}`:\n{exc}", file=sys.stderr)
            return 2
    print(build_pr_share_blurb(manifest, plan, args.url, e2e=e2e), end="")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    status = board_status(args.repo)
    if status is None:
        print(json.dumps({"board": None}))
        return 0
    print(json.dumps(status, indent=2))
    return 0


def _set_auto_refresh(args: argparse.Namespace, enabled: bool) -> int:
    state_dir = git_state_dir(args.repo)
    branch = current_branch(args.repo)
    if not state_dir or not branch:
        print("Error: not on a branch inside a git repository.", file=sys.stderr)
        return 1
    data = load_registry(state_dir)
    entry = data["boards"].get(branch)
    if not entry:
        print(f"No published board is recorded for `{branch}`.", file=sys.stderr)
        return 1
    entry["auto_refresh"] = enabled
    save_registry(state_dir, data)
    print(f"Automatic board refresh for `{branch}` is now {'on' if enabled else 'off'}.")
    return 0


# ---------------------------------------------------------------------------
# Claude Code hook (PostToolUse on Bash `git push`, and SessionStart)
# ---------------------------------------------------------------------------

def refresh_instructions(status: dict[str, Any], *, reason: str) -> str:
    short = lambda sha: str(sha or "")[:7]  # noqa: E731
    commits = status.get("new_commits")
    commit_txt = f"{commits} new commit{'s' if commits != 1 else ''}" if commits else "new commits"
    return (
        f"unmaze: {reason} The published review board for branch `{status['branch']}` "
        f"({status['url']}) was built at {short(status.get('built_sha'))}, and the branch is now at "
        f"{short(status.get('current_sha'))} ({commit_txt}). Refresh the board now, without waiting for "
        f"the user to ask: run the unmaze skill with `--refresh` (follow its published-board refresh instructions). "
        f"Reuse work dir `{status['work_dir']}`, and republish to the same URL (read it with the Artifact "
        f"tool first, then publish with that `url`) so every link to it keeps working. If the user says "
        f"they don't want automatic refreshes, run `python3 \"{SCRIPT_PATH}\" pause`."
    )


def _unquote(word: str) -> str:
    word = word.strip()
    if len(word) >= 2 and word[0] == word[-1] and word[0] in "\"'":
        word = word[1:-1]
    return os.path.expanduser(word.replace("\\ ", " "))


def push_dir(command: str, cwd: str) -> str:
    """The folder the push ran in: `git -C <dir> push`, else the last `cd <dir>` before it, else cwd."""
    m = PUSH_CMD_RE.search(command)
    if not m:
        return cwd
    gc = _GIT_C_RE.search(command[m.start() : m.end()])
    target = _unquote(gc.group(1)) if gc else None
    if target is None:
        cds = _CD_RE.findall(command[: m.start()])
        target = _unquote(cds[-1]) if cds else None
    if not target:
        return cwd
    return target if os.path.isabs(target) else os.path.normpath(os.path.join(cwd, target))


def push_happened(payload: dict[str, Any]) -> bool:
    """True when the tool's output shows git talked to a remote; harnesses that send no output count."""
    resp = payload.get("tool_response")
    if resp is None:
        return True
    text = resp if isinstance(resp, str) else json.dumps(resp, ensure_ascii=False)
    return bool(_PUSH_OUTPUT_RE.search(text.replace("\\n", "\n")))


def cmd_hook(_: argparse.Namespace) -> int:
    """Never fails loudly: any problem means 'say nothing'."""
    if os.environ.get("UNMAZE_AUTO_REFRESH", "1").strip().lower() in {"0", "false", "off", "no"}:
        return 0
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        return 0
    event = str(payload.get("hook_event_name") or "")
    cwd = str(payload.get("cwd") or os.getcwd())

    if event == "PostToolUse":
        if payload.get("tool_name") != "Bash":
            return 0
        command = str((payload.get("tool_input") or {}).get("command") or "")
        if not PUSH_CMD_RE.search(command) or not push_happened(payload):
            return 0
        # The board that matters is the pushed repo's, not the session's folder's.
        cwd = push_dir(command, cwd)
        reason = "You just pushed new commits."
    elif event == "SessionStart":
        reason = "New commits were pushed since the board was last built."
    else:
        return 0

    try:
        status = board_status(cwd, just_pushed=event == "PostToolUse")
    except Exception:  # noqa: BLE001 - a hook must never break the session
        return 0
    if (
        not status
        or not status.get("stale")
        or not status.get("auto_refresh", True)
        or not status.get("refresh_args")
    ):
        return 0
    # Re-pushing the same commit doesn't repeat the nudge; a new or compacted session, which may
    # have lost it, gets it again until the board is rebuilt.
    if event == "PostToolUse" and status.get("notified_sha") == status.get("current_sha"):
        return 0

    state_dir = git_state_dir(cwd)
    if state_dir:
        data = load_registry(state_dir)
        entry = data["boards"].get(status["branch"])
        if isinstance(entry, dict):
            entry["notified_sha"] = status.get("current_sha")
            try:
                save_registry(state_dir, data)
            except OSError:
                pass

    context = refresh_instructions(status, reason=reason)
    if event == "SessionStart":
        # A new session may be about something else entirely; a refresh is real work, so it only
        # happens when this session's task is this branch's PR.
        context = context.replace(
            "Refresh the board now, without waiting for the user to ask:",
            "If this session's task is about this branch's PR, refresh the board before you finish; "
            "otherwise leave it and mention it to the user in one line. To refresh,",
        )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}))
    return 0


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=".", help="Path inside the git repository (default: current directory)")
    parser = argparse.ArgumentParser(description="Track published unmaze boards and keep them fresh.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_wd = sub.add_parser("work-dir", parents=[common], help="Print (and create) a durable work dir for a review")
    p_wd.add_argument("--key", help="Review key, e.g. `pr-142` or a branch name (default: current branch)")

    p_rec = sub.add_parser("record", parents=[common], help="Record a published board for its branch")
    p_rec.add_argument("--work-dir", required=True)
    p_rec.add_argument("--url", required=True, help="The board's claude.ai artifact URL")
    p_rec.add_argument("--branch", help="Branch the board reviews (default: from the manifest, else current)")
    p_rec.add_argument("--head-sha", help="Commit the board was built from (default: from the manifest)")

    p_blurb = sub.add_parser("share-blurb", parents=[common], help="Print a ready-to-paste PR description block")
    p_blurb.add_argument("--work-dir", required=True)
    p_blurb.add_argument("--url", required=True, help="The board's published URL")
    p_blurb.add_argument("--e2e-results", help="Optional path to e2e results.json to include pass counts")

    sub.add_parser("status", parents=[common], help="Show the board recorded for the current branch")
    sub.add_parser("pause", parents=[common], help="Stop automatic refresh nudges for the current branch")
    sub.add_parser("resume", parents=[common], help="Turn automatic refresh nudges back on for the current branch")
    sub.add_parser("hook", parents=[common], help="Claude Code hook entry point (reads hook JSON on stdin)")

    args = parser.parse_args(argv)
    if args.command == "work-dir":
        return cmd_work_dir(args)
    if args.command == "record":
        return cmd_record(args)
    if args.command == "share-blurb":
        return cmd_share_blurb(args)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "pause":
        return _set_auto_refresh(args, False)
    if args.command == "resume":
        return _set_auto_refresh(args, True)
    if args.command == "hook":
        return cmd_hook(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
