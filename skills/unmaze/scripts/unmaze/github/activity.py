"""Normalize GitHub reviews, conversations and check runs."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from unmaze.markup import https_url


ACTIVITY_SCHEMA_VERSION = 1
MAX_BODY_CHARS = 4000
MAX_THREADS = 200
MAX_CONVERSATION = 150
MAX_CHECKS = 150

PR_URL_RE = re.compile(r"^https?://(?P<host>[^/]+)/(?P<owner>[^/]+)/(?P<repo>[^/]+)/pull/(?P<number>\d+)")


CHECK_RUN_DONE_OK = {"SUCCESS"}
CHECK_RUN_DONE_SKIP = {"SKIPPED", "NEUTRAL", "STALE"}
CHECK_RUN_DONE_FAIL = {"FAILURE", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE", "ERROR"}
STATUS_CONTEXT_MAP = {"SUCCESS": "passed", "FAILURE": "failed", "ERROR": "failed", "PENDING": "pending", "EXPECTED": "pending"}

VALID_REVIEW_DECISIONS = {"APPROVED", "CHANGES_REQUESTED", "REVIEW_REQUIRED"}
VALID_PR_STATES = {"OPEN", "CLOSED", "MERGED"}
VALID_REVIEW_STATES = {"APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED", "PENDING"}


def parse_pr_url(url: str | None) -> dict[str, Any] | None:
    """Split a GitHub pull request URL into host, owner, repo and number."""
    m = PR_URL_RE.match(str(url or "").strip())
    if not m:
        return None
    return {
        "host": m.group("host"),
        "owner": m.group("owner"),
        "repo": m.group("repo"),
        "number": int(m.group("number")),
        "url": f"https://{m.group('host')}/{m.group('owner')}/{m.group('repo')}/pull/{m.group('number')}",
    }


def _login(node: Any) -> str:
    author = (node or {}).get("author") if isinstance(node, dict) else None
    login = (author or {}).get("login") if isinstance(author, dict) else None
    return str(login) if login else "ghost"


def _clip(text: Any, limit: int = MAX_BODY_CHARS) -> str:
    s = str(text or "")
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def classify_check(node: dict[str, Any]) -> dict[str, Any] | None:
    """Turn one GraphQL check-run or commit-status node into {name, state, url, group}."""
    kind = node.get("__typename")
    if kind == "CheckRun":
        status = str(node.get("status") or "").upper()
        conclusion = str(node.get("conclusion") or "").upper()
        if status != "COMPLETED":
            state = "pending"
        elif conclusion in CHECK_RUN_DONE_OK:
            state = "passed"
        elif conclusion in CHECK_RUN_DONE_SKIP:
            state = "skipped"
        elif conclusion in CHECK_RUN_DONE_FAIL:
            state = "failed"
        else:
            state = "pending"
        suite = node.get("checkSuite") or {}
        run = suite.get("workflowRun") or {}
        workflow = (run.get("workflow") or {}).get("name") or ""
        return {
            "name": str(node.get("name") or "check"),
            "state": state,
            "url": https_url(node.get("detailsUrl")),
            "group": str(workflow),
        }
    if kind == "StatusContext":
        state = STATUS_CONTEXT_MAP.get(str(node.get("state") or "").upper(), "pending")
        return {
            "name": str(node.get("context") or "status"),
            "state": state,
            "url": https_url(node.get("targetUrl")),
            "group": "",
        }
    return None


def latest_check_runs(nodes: list[Any]) -> list[dict[str, Any]]:
    """Keep only the newest run of each check, so a run that a re-run or a re-triggered workflow replaced is not counted."""
    newest: dict[tuple[str, str, str], dict[str, Any]] = {}
    others: list[dict[str, Any]] = []
    for node in nodes:
        node = node or {}
        if node.get("__typename") != "CheckRun":
            others.append(node)
            continue
        run = (node.get("checkSuite") or {}).get("workflowRun") or {}
        key = (str((run.get("workflow") or {}).get("name") or ""), str(run.get("event") or ""), str(node.get("name") or ""))
        held = newest.get(key)
        # A run that has not started yet is newer than any run that has.
        if held is None or str(node.get("startedAt") or "~") >= str(held.get("startedAt") or "~"):
            newest[key] = node
    return list(newest.values()) + others


def summarize_checks(items: list[dict[str, Any]]) -> dict[str, int]:
    summary = {"passed": 0, "failed": 0, "pending": 0, "skipped": 0}
    for item in items:
        summary[item["state"]] = summary.get(item["state"], 0) + 1
    summary["total"] = len(items)
    return summary


def normalize_graphql(data: dict[str, Any], *, fetched_at: str | None = None) -> dict[str, Any] | None:
    """Reshape the GraphQL answer into the small, stable snapshot the board reads."""
    pr = (((data or {}).get("data") or {}).get("repository") or {}).get("pullRequest")
    if not isinstance(pr, dict):
        return None

    reviews: list[dict[str, Any]] = []
    for node in ((pr.get("latestReviews") or {}).get("nodes") or []):
        state = str((node or {}).get("state") or "").upper()
        if state not in VALID_REVIEW_STATES or state == "PENDING":
            continue
        reviews.append(
            {
                "author": _login(node),
                "state": state,
                "submitted_at": node.get("submittedAt"),
                "url": https_url(node.get("url")),
            }
        )

    requested: list[str] = []
    for node in ((pr.get("reviewRequests") or {}).get("nodes") or []):
        reviewer = (node or {}).get("requestedReviewer") or {}
        if reviewer.get("__typename") == "Team":
            name = reviewer.get("slug") or reviewer.get("name")
            if name:
                requested.append(f"team:{name}")
        elif reviewer.get("login"):
            requested.append(str(reviewer["login"]))

    threads: list[dict[str, Any]] = []
    for node in ((pr.get("reviewThreads") or {}).get("nodes") or [])[:MAX_THREADS]:
        comments = [
            {
                "author": _login(c),
                "body": _clip(c.get("body")),
                "created_at": c.get("createdAt"),
                "url": https_url(c.get("url")),
            }
            for c in (((node or {}).get("comments") or {}).get("nodes") or [])
            if isinstance(c, dict)
        ]
        if not comments:
            continue
        side = str(node.get("diffSide") or "RIGHT").upper()
        threads.append(
            {
                "id": str(node.get("id") or ""),
                "path": str(node.get("path") or ""),
                "line": node.get("line") if isinstance(node.get("line"), int) else None,
                "start_line": node.get("startLine") if isinstance(node.get("startLine"), int) else None,
                "original_line": node.get("originalLine") if isinstance(node.get("originalLine"), int) else None,
                "side": "LEFT" if side == "LEFT" else "RIGHT",
                "is_resolved": bool(node.get("isResolved")),
                "is_outdated": bool(node.get("isOutdated")),
                "is_file": str(node.get("subjectType") or "").upper() == "FILE",
                "comments": comments,
            }
        )

    conversation: list[dict[str, Any]] = []
    for node in ((pr.get("comments") or {}).get("nodes") or []):
        if not isinstance(node, dict):
            continue
        conversation.append(
            {
                "kind": "comment",
                "author": _login(node),
                "state": None,
                "body": _clip(node.get("body")),
                "created_at": node.get("createdAt"),
                "url": https_url(node.get("url")),
            }
        )
    for node in ((pr.get("reviews") or {}).get("nodes") or []):
        if not isinstance(node, dict):
            continue
        state = str(node.get("state") or "").upper()
        body = str(node.get("body") or "").strip()
        # A plain "commented" review with no summary text is just the wrapper of line comments.
        if state == "PENDING" or (state == "COMMENTED" and not body):
            continue
        conversation.append(
            {
                "kind": "review",
                "author": _login(node),
                "state": state if state in VALID_REVIEW_STATES else None,
                "body": _clip(body),
                "created_at": node.get("submittedAt"),
                "url": https_url(node.get("url")),
            }
        )
    conversation.sort(key=lambda c: str(c.get("created_at") or ""))
    conversation = conversation[-MAX_CONVERSATION:]

    check_items: list[dict[str, Any]] = []
    checks_truncated = False
    head_sha = pr.get("headRefOid")
    commit_nodes = ((pr.get("commits") or {}).get("nodes") or [])
    if commit_nodes:
        commit = (commit_nodes[-1] or {}).get("commit") or {}
        head_sha = commit.get("oid") or head_sha
        rollup = commit.get("statusCheckRollup") or {}
        contexts = rollup.get("contexts") or {}
        checks_truncated = bool((contexts.get("pageInfo") or {}).get("hasNextPage"))
        for node in latest_check_runs(contexts.get("nodes") or [])[:MAX_CHECKS]:
            item = classify_check(node)
            if item:
                check_items.append(item)
    order = {"failed": 0, "pending": 1, "passed": 2, "skipped": 3}
    check_items.sort(key=lambda c: (order.get(c["state"], 9), c["group"], c["name"]))

    decision = str(pr.get("reviewDecision") or "").upper()
    pr_state = str(pr.get("state") or "").upper()
    return {
        "schema_version": ACTIVITY_SCHEMA_VERSION,
        "fetched_at": fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "state": pr_state if pr_state in VALID_PR_STATES else "OPEN",
        "is_draft": bool(pr.get("isDraft")),
        "review_decision": decision if decision in VALID_REVIEW_DECISIONS else None,
        "mergeable": str(pr.get("mergeable") or "UNKNOWN").upper(),
        "head_sha": str(head_sha) if head_sha else None,
        "base_sha": str(pr.get("baseRefOid") or "") or None,
        "author": _login(pr),
        "reviews": reviews,
        "requested_reviewers": requested,
        "checks": {
            "summary": summarize_checks(check_items),
            "items": check_items,
            "truncated": checks_truncated,
        },
        "threads": threads,
        "threads_truncated": bool((((pr.get("reviewThreads") or {}).get("pageInfo")) or {}).get("hasNextPage")),
        "conversation": conversation,
    }
