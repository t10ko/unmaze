"""Prepare the shared snapshot and its Artifact capabilities."""

from __future__ import annotations

import json
from typing import Any

from unmaze.github.activity import (
    VALID_PR_STATES,
    VALID_REVIEW_DECISIONS,
    VALID_REVIEW_STATES,
    parse_pr_url,
)
from unmaze.markup import https_url


DEFAULT_CONNECTOR_NAME = "GitHub"
# Tool names of GitHub's MCP server (https://github.com/github/github-mcp-server). The page reads
# each tool's schema at view time and treats anything it can't use as "not connected".
GITHUB_CONNECTOR_TOOLS = [
    "pull_request_read",
    "pull_request_review_write",
    "add_comment_to_pending_review",
    "add_issue_comment",
]

_CHECK_STATES = {"passed", "failed", "pending", "skipped"}


def _s(value: Any, limit: int = 4000) -> str:
    text = str(value if value is not None else "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def sanitize_activity(raw: Any) -> dict[str, Any] | None:
    """Keep only well-formed fields of a `pr-activity.json` snapshot (it is shown to every viewer)."""
    if not isinstance(raw, dict):
        return None
    reviews = [
        {
            "author": _s(r.get("author"), 80) or "ghost",
            "state": str(r.get("state")).upper(),
            "submitted_at": _s(r.get("submitted_at"), 40) or None,
            "url": https_url(r.get("url")),
        }
        for r in (raw.get("reviews") or [])
        if isinstance(r, dict) and str(r.get("state") or "").upper() in VALID_REVIEW_STATES
    ][:60]
    requested = [_s(x, 80) for x in (raw.get("requested_reviewers") or []) if isinstance(x, str) and x][:30]

    checks_raw = raw.get("checks") if isinstance(raw.get("checks"), dict) else {}
    check_items = [
        {
            "name": _s(c.get("name"), 160) or "check",
            "state": c.get("state"),
            "url": https_url(c.get("url")),
            "group": _s(c.get("group"), 120),
        }
        for c in (checks_raw.get("items") or [])
        if isinstance(c, dict) and c.get("state") in _CHECK_STATES
    ][:150]
    summary = {k: sum(1 for c in check_items if c["state"] == k) for k in ("passed", "failed", "pending", "skipped")}
    summary["total"] = len(check_items)

    def _comments(items: Any) -> list[dict[str, Any]]:
        return [
            {
                "author": _s(c.get("author"), 80) or "ghost",
                "body": _s(c.get("body")),
                "created_at": _s(c.get("created_at"), 40) or None,
                "url": https_url(c.get("url")),
            }
            for c in (items or [])
            if isinstance(c, dict)
        ][:60]

    threads = []
    for t in (raw.get("threads") or [])[:200]:
        if not isinstance(t, dict) or not t.get("path"):
            continue
        comments = _comments(t.get("comments"))
        if not comments:
            continue
        threads.append(
            {
                "id": _s(t.get("id"), 120),
                "path": _s(t.get("path"), 400),
                "line": _int(t.get("line")),
                "start_line": _int(t.get("start_line")),
                "original_line": _int(t.get("original_line")),
                "side": "LEFT" if str(t.get("side") or "").upper() == "LEFT" else "RIGHT",
                "is_resolved": bool(t.get("is_resolved")),
                "is_outdated": bool(t.get("is_outdated")),
                "is_file": bool(t.get("is_file")),
                "comments": comments,
            }
        )

    conversation = [
        {
            "kind": "review" if c.get("kind") == "review" else "comment",
            "author": _s(c.get("author"), 80) or "ghost",
            "state": str(c.get("state")).upper() if str(c.get("state") or "").upper() in VALID_REVIEW_STATES else None,
            "body": _s(c.get("body")),
            "created_at": _s(c.get("created_at"), 40) or None,
            "url": https_url(c.get("url")),
        }
        for c in (raw.get("conversation") or [])
        if isinstance(c, dict)
    ][-150:]

    state = str(raw.get("state") or "").upper()
    decision = str(raw.get("review_decision") or "").upper()
    return {
        "fetched_at": _s(raw.get("fetched_at"), 40) or None,
        "state": state if state in VALID_PR_STATES else "OPEN",
        "is_draft": bool(raw.get("is_draft")),
        "review_decision": decision if decision in VALID_REVIEW_DECISIONS else None,
        "head_sha": _s(raw.get("head_sha"), 64) or None,
        "reviews": reviews,
        "requested_reviewers": requested,
        "checks": {"summary": summary, "items": check_items, "truncated": bool(checks_raw.get("truncated"))},
        "threads": threads,
        "threads_truncated": bool(raw.get("threads_truncated")),
        "conversation": conversation,
    }


def build_github_config(
    meta: dict[str, Any],
    activity: dict[str, Any] | None,
    connector_name: str = DEFAULT_CONNECTOR_NAME,
) -> dict[str, Any] | None:
    """Everything the page needs about the PR, or None when the board isn't about a GitHub PR."""
    parts = parse_pr_url(meta.get("pr_url"))
    if not parts:
        return None
    snapshot = sanitize_activity(activity) if activity is not None else None
    head_sha = (snapshot or {}).get("head_sha") or meta.get("head_sha")
    return {
        "pr": {
            "owner": parts["owner"],
            "repo": parts["repo"],
            "number": parts["number"],
            "url": parts["url"],
            "host": parts["host"],
            "head_sha": head_sha if isinstance(head_sha, str) and len(head_sha) == 40 else None,
        },
        "connector": connector_name or DEFAULT_CONNECTOR_NAME,
        "live_supported": parts["host"] == "github.com",
        "snapshot": snapshot,
    }


# Where the board's shared database keeps the fresher snapshot. Everyone who can open the board
# reads it; only editors (and the owner) write it, so viewers can't fake review state.
SNAPSHOT_COLLECTION = "github"
SNAPSHOT_DOC_ID = "snapshot"
DB_CAPABILITY = {"rules": [{"path": "", "read": "view", "write": "admin"}]}
# The store refuses a document over 256 KiB; leave room for the JSON envelope.
SNAPSHOT_DOC_MAX_BYTES = 200_000
_TRIM_BODY_STEPS = (1500, 600, 200)


def github_capabilities(connector_name: str = DEFAULT_CONNECTOR_NAME) -> dict[str, Any]:
    """The `capabilities` value to pass to the Artifact tool when publishing a board with a GitHub PR."""
    return {
        "mcp": {"servers": [{"server": connector_name, "tools": list(GITHUB_CONNECTOR_TOOLS)}]},
        "db": json.loads(json.dumps(DB_CAPABILITY)),
    }


def _doc_bytes(doc: dict[str, Any]) -> int:
    return len(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def snapshot_doc(activity: Any, pr_url: str | None) -> dict[str, Any] | None:
    """The sanitized snapshot as the board's `github/snapshot` document, cut to fit the store's size cap.

    `pr` names the PR so a board ignores a document written for another PR. Long comment bodies
    are shortened first, then the oldest conversation items and resolved threads are dropped;
    `trimmed` says whether anything was cut.
    """
    snap = sanitize_activity(activity)
    parts = parse_pr_url(pr_url)
    if snap is None or not parts:
        return None
    doc: dict[str, Any] = {**snap, "pr": f"{parts['owner']}/{parts['repo']}#{parts['number']}", "trimmed": False}
    comment_lists = lambda: [t["comments"] for t in doc["threads"]] + [doc["conversation"]]  # noqa: E731
    for limit in _TRIM_BODY_STEPS:
        if _doc_bytes(doc) <= SNAPSHOT_DOC_MAX_BYTES:
            return doc
        doc["trimmed"] = True
        for items in comment_lists():
            for c in items:
                c["body"] = _s(c["body"], limit)
    while _doc_bytes(doc) > SNAPSHOT_DOC_MAX_BYTES and doc["conversation"]:
        doc["conversation"] = doc["conversation"][len(doc["conversation"]) // 2 + 1 :]
    while _doc_bytes(doc) > SNAPSHOT_DOC_MAX_BYTES and doc["threads"]:
        resolved = [t for t in doc["threads"] if t["is_resolved"]]
        doc["threads"] = [t for t in doc["threads"] if not t["is_resolved"]] if resolved else doc["threads"][: len(doc["threads"]) // 2]
        doc["threads_truncated"] = True
    return doc
