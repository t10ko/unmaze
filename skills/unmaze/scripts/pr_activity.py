#!/usr/bin/env python3
"""Snapshot a GitHub pull request's review state, checks and comments for the board.

The board shows this snapshot when a viewer has no live GitHub connection, and as the
starting point before live data arrives. Everything here is best-effort: any failure
returns ``None`` and the board simply says it has no GitHub snapshot.

Usage:
    python3 pr_activity.py --pr https://github.com/acme/payments/pull/142 --out pr-activity.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Keep the original Python imports available alongside this command.
from unmaze.github.activity import (
    ACTIVITY_SCHEMA_VERSION,
    CHECK_RUN_DONE_FAIL,
    CHECK_RUN_DONE_OK,
    CHECK_RUN_DONE_SKIP,
    MAX_BODY_CHARS,
    MAX_CHECKS,
    MAX_CONVERSATION,
    MAX_THREADS,
    PR_URL_RE,
    STATUS_CONTEXT_MAP,
    VALID_PR_STATES,
    VALID_REVIEW_DECISIONS,
    VALID_REVIEW_STATES,
    classify_check,
    normalize_graphql,
    parse_pr_url,
    summarize_checks,
)
from unmaze.github.fetch import GRAPHQL_QUERY, fetch_owners, fetch_pr_activity


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Snapshot a GitHub PR's reviews, checks and comments.")
    parser.add_argument("--pr", required=True, help="GitHub pull request URL")
    parser.add_argument("--out", required=True, help="Where to write the JSON snapshot")
    args = parser.parse_args(argv)

    activity = fetch_pr_activity(args.pr)
    if activity is None:
        print("Could not read reviews, checks or comments from GitHub (is `gh` signed in?).", file=sys.stderr)
        return 1
    Path(args.out).write_text(json.dumps(activity, indent=2), encoding="utf-8")
    s = activity["checks"]["summary"]
    print(
        f"GitHub snapshot: review={activity['review_decision'] or 'none'}, "
        f"checks {s['passed']} passed / {s['failed']} failed / {s['pending']} running, "
        f"{len(activity['threads'])} threads, {len(activity['conversation'])} conversation items."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
