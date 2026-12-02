"""Attach surrounding post-change file contents."""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path
from typing import Any

from unmaze.git import run_cmd


MAX_EXPAND_LINES = 60


def load_post_image_lines(
    file_path: str,
    *,
    meta: dict[str, Any],
    repo_dir: str,
    context_dir: str | None = None,
) -> list[str] | None:
    """Load the post-change lines of `file_path` so hunks can offer 'Show more above/below'."""
    if not file_path or file_path == "/dev/null":
        return None

    # 1. Explicit context directory override (useful for offline patch demos & tests)
    if context_dir:
        candidate = Path(context_dir) / file_path
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8", errors="replace").splitlines()

    source_type = meta.get("source_type")
    head_sha = meta.get("head_sha") or meta.get("head_ref")

    # 2. Staged index (`:path`)
    if source_type == "staged":
        res = run_cmd(["git", "show", f":{file_path}"], cwd=repo_dir, check=False)
        if res.returncode == 0:
            return res.stdout.splitlines()

    # 3. Working tree on disk
    if source_type == "working_tree":
        wt_file = Path(repo_dir) / file_path
        if wt_file.is_file():
            return wt_file.read_text(encoding="utf-8", errors="replace").splitlines()

    # 4. Git commit / ref (`<head_sha>:<path>`)
    if head_sha and source_type in {"git_range", "github_pr"}:
        res = run_cmd(["git", "show", f"{head_sha}:{file_path}"], cwd=repo_dir, check=False)
        if res.returncode == 0:
            return res.stdout.splitlines()

    # 5. Remote GitHub API fallback for unfetched PR branches (skip lockfiles/generated)
    if (
        source_type == "github_pr"
        and meta.get("host_kind") == "github"
        and meta.get("repo_web_url")
        and head_sha
    ):
        m = re.match(r"^https?://[^/]+/([^/]+/[^/]+)$", str(meta["repo_web_url"]))
        if m:
            owner_repo = m.group(1)
            api_res = run_cmd(
                [
                    "gh",
                    "api",
                    f"repos/{owner_repo}/contents/{file_path}?ref={head_sha}",
                    "--jq",
                    ".content",
                ],
                cwd=repo_dir if os.path.isdir(repo_dir) else None,
                check=False,
            )
            if api_res.returncode == 0 and api_res.stdout.strip():
                try:
                    decoded = base64.b64decode(api_res.stdout).decode("utf-8", errors="replace")
                    return decoded.splitlines()
                except Exception:
                    return None

    return None


def attach_surrounding_context(
    files: list[dict[str, Any]],
    hunks: list[dict[str, Any]],
    *,
    file_lines_lookup: dict[str, list[str]],
    max_expand: int = MAX_EXPAND_LINES,
) -> None:
    """Populate `context_before` and `context_after` on each hunk without overlapping neighbors."""
    hunk_by_id = {h["id"]: h for h in hunks}

    for f in files:
        if f["status"] == "deleted" or f["is_binary"] or f["category_hint"] == "generated_or_lockfile":
            continue
        full_lines = file_lines_lookup.get(f["path"])
        if not full_lines:
            continue

        file_hunks = [
            hunk_by_id[hid]
            for hid in f["hunk_ids"]
            if not hunk_by_id[hid]["is_synthetic"]
        ]
        if not file_hunks:
            continue

        total_len = len(full_lines)

        for idx, h in enumerate(file_hunks):
            new_start = h["new_start"]
            new_count = h["new_count"]
            old_start = h["old_start"]
            old_count = h["old_count"]

            h_new_first = max(1, new_start)
            h_new_last = new_start + new_count - 1 if new_count > 0 else max(0, new_start)

            # Determine non-overlapping boundary with previous hunk
            if idx == 0:
                before_floor = 1
            else:
                prev = file_hunks[idx - 1]
                prev_last = (
                    prev["new_start"] + prev["new_count"] - 1
                    if prev["new_count"] > 0
                    else max(0, prev["new_start"])
                )
                # Split the gap between prev.context_after and h.context_before cleanly at midpoint
                gap_start = prev_last + 1
                gap_end = h_new_first - 1
                if gap_end < gap_start:
                    before_floor = h_new_first
                else:
                    mid = (gap_start + gap_end) // 2
                    before_floor = mid + 1

            before_ceil = h_new_first - 1
            if before_ceil >= before_floor and before_ceil <= total_len:
                start_ln = max(before_floor, before_ceil - max_expand + 1)
                delta_before = old_start - new_start
                h["context_before"] = [
                    {
                        "old_line": max(1, nl + delta_before),
                        "new_line": nl,
                        "content": full_lines[nl - 1],
                    }
                    for nl in range(start_ln, before_ceil + 1)
                ]

            # Determine non-overlapping boundary with next hunk
            if idx == len(file_hunks) - 1:
                after_ceil = total_len
            else:
                nxt = file_hunks[idx + 1]
                nxt_first = max(1, nxt["new_start"])
                gap_start = h_new_last + 1
                gap_end = nxt_first - 1
                if gap_end < gap_start:
                    after_ceil = h_new_last
                else:
                    after_ceil = (gap_start + gap_end) // 2

            after_floor = h_new_last + 1
            if after_ceil >= after_floor and after_floor <= total_len:
                end_ln = min(total_len, after_ceil, after_floor + max_expand - 1)
                old_end = old_start + old_count - 1 if old_count > 0 else old_start
                delta_after = old_end - h_new_last
                h["context_after"] = [
                    {
                        "old_line": max(1, nl + delta_after),
                        "new_line": nl,
                        "content": full_lines[nl - 1],
                    }
                    for nl in range(after_floor, end_ln + 1)
                ]
