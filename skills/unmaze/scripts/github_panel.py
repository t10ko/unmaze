#!/usr/bin/env python3
"""GitHub review status on the board: approvals, checks, comment threads and a comment box.

Two layers share one renderer in the page:

* **Snapshot** — `pr_activity.py` saves the PR's reviews, checks and comments when the board
  is built. Every viewer sees it, with its age, even with no GitHub connection.
* **Snapshot doc** — the board's shared database holds a fresher copy of the same snapshot at
  `github/snapshot` once someone runs `github_panel.py snapshot-doc` and writes it with the
  `ArtifactData` tool. Open boards pick it up within seconds, with no rebuild or republish.
* **Live** — when a viewer has a claude.ai connector named "GitHub" (GitHub's own MCP server),
  the page reads fresh data through it every minute and can post comments as that viewer.
  Tokens never reach the page; claude.ai makes the calls with the viewer's own login.

Without a connection the header says so, and the comment box copies the text and opens the
exact line on GitHub instead.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Callable

# Keep the original Python imports available alongside this command.
from unmaze.github.fetch import fetch_pr_activity
from unmaze.board.github.panel import (
    DECISION_LABELS,
    GH_CSS,
    GH_JS,
    REVIEW_PILL_JS,
    render_github_data_script,
    render_github_dialog_html,
    render_github_header_html,
    render_github_markdown,
)
from unmaze.github.snapshot import (
    DB_CAPABILITY,
    DEFAULT_CONNECTOR_NAME,
    GITHUB_CONNECTOR_TOOLS,
    SNAPSHOT_COLLECTION,
    SNAPSHOT_DOC_ID,
    SNAPSHOT_DOC_MAX_BYTES,
    _doc_bytes,
    build_github_config,
    github_capabilities,
    sanitize_activity,
    snapshot_doc,
)


def main(argv: list[str] | None = None, runner: Callable[..., subprocess.CompletedProcess[str]] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GitHub review status for an unmaze board.")
    sub = parser.add_subparsers(dest="command", required=True)
    doc = sub.add_parser(
        "snapshot-doc",
        help="Fetch the PR's reviews, checks and comments as the board's github/snapshot db document",
    )
    doc.add_argument("--pr", required=True, help="GitHub pull request URL")
    doc.add_argument("--out", required=True, help="Where to write the document (JSON)")
    args = parser.parse_args(argv)

    activity = fetch_pr_activity(args.pr, runner=runner, owners=False)
    body = snapshot_doc(activity, args.pr) if activity is not None else None
    if body is None:
        print("Could not read reviews, checks or comments from GitHub (is `gh` signed in?).", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    s = body["checks"]["summary"]
    approved = sum(1 for r in body["reviews"] if r["state"] == "APPROVED")
    open_threads = sum(1 for t in body["threads"] if not t["is_resolved"])
    print(
        f"Snapshot doc for {body['pr']} at {body['fetched_at']}: {approved} approved, "
        f"checks {s['passed']} passed / {s['failed']} failed / {s['pending']} running, "
        f"{open_threads} open threads, {_doc_bytes(body) // 1024} KB"
        + (", long comments shortened" if body["trimmed"] else "")
        + f" -> {out} (write it to collection={SNAPSHOT_COLLECTION} doc_id={SNAPSHOT_DOC_ID})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
