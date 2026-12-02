#!/usr/bin/env python3
"""Deterministic Git/PR diff parser, context expander, and deep-link builder for unmaze.

Parses unified diffs from GitHub PRs (`gh pr diff`), git revision ranges, staged/working
changes, or `.patch` files into a structured `diff-manifest.json` with stable Hunk IDs
(`H001`, `H002`, ...), expandable before/after surrounding file lines, and exact PR/blob
deep links, plus a token-efficient `hunks-readable.txt` digest for the reviewing agent.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

# Also support callers loading this script directly by its file path.
script_dir = str(Path(__file__).resolve().parent)
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)

# Keep the original Python imports available alongside this command.
from unmaze.diff.context import (
    MAX_EXPAND_LINES,
    attach_surrounding_context,
    load_post_image_lines,
)
from unmaze.diff.digest import format_readable_digest
from unmaze.diff.links import compute_deep_link, normalize_repo_web_url
from unmaze.diff.parser import DIFF_GIT_RE, HUNK_HEADER_RE, parse_unified_diff
from unmaze.diff.paths import (
    GENERATED_SUFFIXES,
    LOCKFILE_NAMES,
    classify_file_hint,
    parse_diff_git_paths,
    strip_ab_prefix,
    unquote_git_path,
)
from unmaze.diff.source import (
    FIGMA_URL_RE,
    HTML_IMG_RE,
    MD_IMAGE_RE,
    TICKET_URL_RE,
    collect_diff_source,
    detect_default_branch,
    extract_ticket_links_from_text,
    extract_visual_refs_from_text,
)
from unmaze.git import run_cmd
from unmaze.github.activity import parse_pr_url
from unmaze.github.fetch import fetch_pr_activity


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Parse a git/PR diff into a deterministic hunk manifest for unmaze."
    )
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument("--pr", help="GitHub PR number, branch, or URL (uses `gh pr diff`)")
    source_group.add_argument("--range", help="Git diff range, e.g. `main...HEAD` or `HEAD~2..HEAD`")
    source_group.add_argument("--staged", action="store_true", help="Review staged changes (`git diff --cached`)")
    source_group.add_argument("--working", action="store_true", help="Review working tree changes (`git diff HEAD`)")
    source_group.add_argument("--patch", help="Path to a unified `.patch`/`.diff` file (or `-` for stdin)")

    parser.add_argument("--repo", default=".", help="Path to git repository (default: current directory)")
    parser.add_argument(
        "--context-dir",
        help="Optional directory of post-change files to enable expandable before/after context on `.patch` inputs",
    )
    parser.add_argument("--title", help="Override review title")
    parser.add_argument("--pr-url", help="Explicit PR web URL for deep links (optional)")
    parser.add_argument("--repo-url", help="Explicit repository web URL for deep links (optional)")
    parser.add_argument(
        "--out-dir",
        default=".unmaze",
        help="Directory to write `diff-manifest.json` and `hunks-readable.txt` (default: .unmaze)",
    )
    parser.add_argument(
        "--no-github-activity",
        action="store_true",
        help="Skip the snapshot of PR reviews, checks and comments (`pr-activity.json`)",
    )
    args = parser.parse_args(argv)

    try:
        collected = collect_diff_source(args)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    meta = collected["meta"]
    diff_text = collected["diff_text"]
    if not diff_text.strip():
        print("Error: The selected diff is empty (no changes found).", file=sys.stderr)
        return 2

    files, hunks = parse_unified_diff(
        diff_text,
        repo_web_url=meta.get("repo_web_url"),
        host_kind=meta.get("host_kind"),
        pr_url=meta.get("pr_url"),
        head_ref=meta.get("head_ref"),
    )

    repo_abs = os.path.abspath(args.repo)
    hunk_by_id = {h["id"]: h for h in hunks}
    file_lines_lookup: dict[str, list[str]] = {}
    for f in files:
        if f["status"] == "deleted" or f["is_binary"] or f["category_hint"] == "generated_or_lockfile":
            continue
        loaded = load_post_image_lines(
            f["path"],
            meta=meta,
            repo_dir=repo_abs,
            context_dir=args.context_dir,
        )
        if loaded is None and f["status"] == "added":
            synth_lines = [
                ln["content"]
                for hid in f["hunk_ids"]
                if not hunk_by_id[hid]["is_synthetic"]
                for ln in hunk_by_id[hid]["lines"]
                if ln["kind"] in {"add", "ctx"}
            ]
            if synth_lines:
                loaded = synth_lines
        if loaded is not None:
            file_lines_lookup[f["path"]] = loaded
            if len(loaded) <= 5000:
                f["post_lines"] = loaded

    if file_lines_lookup:
        attach_surrounding_context(files, hunks, file_lines_lookup=file_lines_lookup)

    total_add = sum(f["additions"] for f in files)
    total_del = sum(f["deletions"] for f in files)
    by_hint: dict[str, int] = {}
    for h in hunks:
        hint = h["category_hint"]
        by_hint[hint] = by_hint.get(hint, 0) + 1

    manifest = {
        "schema_version": "1.1",
        "meta": meta,
        "stats": {
            "total_files": len(files),
            "total_hunks": len(hunks),
            "total_additions": total_add,
            "total_deletions": total_del,
            "hunks_by_hint": by_hint,
        },
        "files": files,
        "hunks": hunks,
    }

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "diff-manifest.json"
    readable_path = out_dir / "hunks-readable.txt"
    activity_path = out_dir / "pr-activity.json"

    # Review state, checks and comments: a snapshot the board shows when a viewer has no
    # live GitHub connection. Best-effort; a stale file from an earlier run is removed.
    activity_note = None
    if parse_pr_url(meta.get("pr_url")) and not args.no_github_activity:
        activity = fetch_pr_activity(meta.get("pr_url"), cwd=repo_abs if os.path.isdir(repo_abs) else None)
        if activity is not None:
            activity_path.write_text(json.dumps(activity, indent=2), encoding="utf-8")
            meta["activity_file"] = activity_path.name
            summary = activity["checks"]["summary"]
            activity_note = (
                f"GitHub snapshot written to: {activity_path} "
                f"(review: {activity['review_decision'] or 'none'}, checks: {summary['passed']} passed, "
                f"{summary['failed']} failed, {summary['pending']} running; {len(activity['threads'])} comment threads)"
            )
        else:
            activity_note = "GitHub snapshot skipped: could not read reviews, checks or comments via `gh`."
    if "activity_file" not in meta and activity_path.exists():
        activity_path.unlink()

    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    readable_path.write_text(format_readable_digest(manifest), encoding="utf-8")

    print(f"Parsed {len(files)} files and {len(hunks)} hunks (+{total_add} / -{total_del}).")
    print(f"Manifest written to: {manifest_path}")
    print(f"Readable digest written to: {readable_path}")
    if activity_note:
        print(activity_note)
    print("\nFile summary:")
    for f in files:
        print(
            f"  [{f['category_hint']:<21}] {f['path']} "
            f"({f['status']}, +{f['additions']}/-{f['deletions']}) -> {', '.join(f['hunk_ids'])}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
