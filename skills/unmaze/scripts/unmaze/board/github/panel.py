"""Render GitHub status and include its client scripts when requested."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from unmaze.board.assets import asset_bundle, read_asset
from unmaze.markup import json_script


def render_github_data_script(cfg: dict[str, Any] | None) -> str:
    if not cfg:
        return ""
    return json_script("gh-data", cfg)


def render_github_header_html(cfg: dict[str, Any] | None) -> str:
    if not cfg:
        return ""
    return '<div id="gh-status" class="gh-status" role="group" aria-label="GitHub review status"></div>'


def render_github_dialog_html(cfg: dict[str, Any] | None) -> str:
    if not cfg:
        return ""
    return asset_bundle(
        "github/header/pill.html",
        "github/dialog/dialog.html",
        "github/connection/connection.html",
        "github/threads/threads.html",
        "github/composer/composer.html",
    )


def _fmt_time(iso: str | None) -> str:
    if not iso:
        return "unknown time"
    try:
        dt = datetime.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return iso
    return dt.strftime("%Y-%m-%d %H:%M UTC")


DECISION_LABELS = {
    "APPROVED": "Approved",
    "CHANGES_REQUESTED": "Changes requested",
    "REVIEW_REQUIRED": "Review required",
}


def render_github_markdown(cfg: dict[str, Any] | None) -> list[str]:
    """A short "Review status" section for the Markdown copy of the board."""
    if not cfg:
        return []
    snap = cfg.get("snapshot")
    lines = ["## Review status", ""]
    if not snap:
        lines += [f"No GitHub snapshot was saved when this guide was built. See {cfg['pr']['url']}.", ""]
        return lines
    if snap["state"] == "MERGED":
        status = "Merged"
    elif snap["state"] == "CLOSED":
        status = "Closed"
    elif snap["is_draft"]:
        status = "Draft"
    else:
        status = DECISION_LABELS.get(snap["review_decision"] or "", "No review decision yet")
    lines.append(f"_Snapshot from {_fmt_time(snap['fetched_at'])}._")
    lines.append("")
    lines.append(f"- **Status:** {status}")
    if snap["reviews"]:
        who = ", ".join(f"{r['author']} ({r['state'].replace('_', ' ').lower()})" for r in snap["reviews"])
        lines.append(f"- **Reviews:** {who}")
    if snap["requested_reviewers"]:
        lines.append(f"- **Waiting on:** {', '.join(snap['requested_reviewers'])}")
    s = snap["checks"]["summary"]
    if s["total"]:
        lines.append(
            f"- **Checks:** {s['passed']} passed, {s['failed']} failed, {s['pending']} running, {s['skipped']} skipped"
        )
        for c in snap["checks"]["items"]:
            if c["state"] == "failed":
                lines.append(f"  - Failed: {c['name']}" + (f" ({c['url']})" if c["url"] else ""))
    open_threads = [t for t in snap["threads"] if not t["is_resolved"]]
    lines.append(f"- **Open comment threads:** {len(open_threads)} (resolved: {len(snap['threads']) - len(open_threads)})")
    for t in open_threads[:20]:
        first = t["comments"][0]
        where = f"{t['path']}:{t['line'] or t['original_line'] or '?'}"
        text = " ".join(first["body"].split())
        if len(text) > 140:
            text = text[:139] + "…"
        lines.append(f"  - `{where}` — {first['author']}: {text}")
    lines.append("")
    return lines


GH_CSS = asset_bundle(
    "github/github.css", "github/header/header.css", "github/dialog/dialog.css",
    "github/connection/connection.css", "github/threads/threads.css", "github/composer/composer.css",
)


REVIEW_PILL_JS = read_asset("github/header/review-pill.js")
# The inline files share one PR model and one connector session inside this closure.
GH_JS = REVIEW_PILL_JS + "\n(() => {\n" + asset_bundle(
    "github/setup.js",
    "github/format.js",
    "github/header/header.js",
    "github/threads/threads.js",
    "github/connection/status.js",
    "github/dialog/dialog.js",
    "github/composer/composer.js",
    "github/connection/connector.js",
    "github/connection/snapshot.js",
    "github/composer/post.js",
    "github/events.js",
) + "})();\n"
