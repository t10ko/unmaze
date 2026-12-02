"""Format a diff manifest for reading during review planning."""

from __future__ import annotations

from typing import Any


def format_readable_digest(manifest: dict[str, Any], max_inline_lines: int = 250) -> str:
    """Create a clean, token-efficient text view of all hunks for the reviewing agent."""
    meta = manifest["meta"]
    stats = manifest["stats"]
    out: list[str] = []
    out.append(f"# unmaze Diff Inventory: {meta.get('title') or 'Untitled Diff'}")
    out.append(
        f"Total: {stats['total_files']} files, {stats['total_hunks']} hunks "
        f"(+{stats['total_additions']} / -{stats['total_deletions']})"
    )
    if meta.get("pr_url"):
        out.append(f"PR URL: {meta['pr_url']}")
    tickets = meta.get("detected_tickets") or []
    if tickets:
        out.append("")
        out.append("## Detected Ticket Links in PR (put the main one in `overview.links`)")
        for url in tickets:
            out.append(f"- Ticket: {url}")
    vis = meta.get("detected_visuals") or {}
    if vis.get("figma_urls") or vis.get("image_urls"):
        out.append("")
        out.append("## Detected Visual & Figma References in PR")
        for fg in vis.get("figma_urls") or []:
            out.append(f"- Figma: {fg['url']}")
        for im in vis.get("image_urls") or []:
            lbl = f" ({im['alt']})" if im.get("alt") else ""
            out.append(f"- Screenshot{lbl}: {im['url']}")
    out.append("")
    out.append("## File & Hunk Index (Every Hunk ID MUST be accounted for in plan.json)")
    for f in manifest["files"]:
        hids = ", ".join(f["hunk_ids"])
        out.append(
            f"- [{f['category_hint']}] `{f['path']}` ({f['status']}, +{f['additions']}/-{f['deletions']}) -> {hids}"
        )

    out.append("")
    out.append("## Hunk Contents")
    for h in manifest["hunks"]:
        loc = (
            f"new L{h['new_start']}..{h['new_start'] + max(h['new_count'], 1) - 1}"
            if not h["is_synthetic"] and h["file_status"] != "deleted"
            else (f"old L{h['old_start']}" if not h["is_synthetic"] else "file-level")
        )
        ctx = f" | {h['section_context']}" if h["section_context"] else ""
        out.append(
            f"\n=== [{h['id']}] {h['file_path']} ({h['file_status']}, {loc}, "
            f"+{h['additions']}/-{h['deletions']}, hint={h['category_hint']}){ctx} ==="
        )
        if h["category_hint"] == "generated_or_lockfile" and len(h["lines"]) > 20:
            out.append(
                f"  [Omitted {len(h['lines'])} lockfile/generated diff lines to save context; "
                f"full lines are preserved in diff-manifest.json and will render in the HTML artifact.]"
            )
            continue

        shown = h["lines"][:max_inline_lines]
        for ln in shown:
            kind = ln["kind"]
            if kind == "add":
                prefix = f"+{ln['new_line'] or '':>4} | +"
            elif kind == "del":
                prefix = f"-{ln['old_line'] or '':>4} | -"
            elif kind == "ctx":
                prefix = f" {ln['new_line'] or '':>4} |  "
            else:
                prefix = "      |  "
            out.append(f"{prefix}{ln['content']}")
        if len(h["lines"]) > max_inline_lines:
            omitted = len(h["lines"]) - max_inline_lines
            out.append(
                f"  ... [{omitted} additional lines in {h['id']} stored in diff-manifest.json; "
                f"inspect `{h['file_path']}` directly if deeper context is needed]"
            )

    return "\n".join(out) + "\n"
