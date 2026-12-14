"""Build the companion Markdown guide."""

from __future__ import annotations

from typing import Any

from unmaze import UNMAZE_MD_URL, UNMAZE_PITCH, UNMAZE_PR_BLURB_URL
from unmaze.board.e2e import panel as e2e_panel
from unmaze.board.github import panel as github_panel
from unmaze.markup import safe_http_url
from unmaze.board.approvals import panel as owners_panel
from unmaze.plan.concepts import strip_concept_markup
from unmaze.plan.overview import VALID_LINK_KINDS, build_change_footprint, collect_overview_links
from unmaze.plan.schema import VALID_CALLOUT_KINDS, VALID_LAYERS
from unmaze.board.diagram.panel import DIAGRAM_STATUS_LABELS, render_diagram_mermaid


def build_markdown_summary(
    manifest: dict[str, Any],
    plan: dict[str, Any],
    github_cfg: dict[str, Any] | None = None,
    e2e: dict[str, Any] | None = None,
    approvals: dict[str, Any] | None = None,
) -> str:
    meta = manifest["meta"]
    stats = manifest["stats"]
    hunk_map: dict[str, dict[str, Any]] = {h["id"]: h for h in manifest["hunks"]}
    title = str(plan.get("title") or meta.get("title") or "PR Code Review Guide")
    ov = plan["overview"]

    lines: list[str] = [
        f"# {title}",
        "",
    ]
    links = collect_overview_links(plan)
    if links:
        lines.append(
            " · ".join(f"[{VALID_LINK_KINDS.get(lk['kind'], 'Link')}: {lk['label']}]({lk['url']})" for lk in links)
        )
        lines.append("")
    lines.extend([f"{ov.get('whole_task') or ov['tldr']}", ""])
    if ov.get("this_pr_part"):
        lines.append(f"- **What we built in this PR:** {ov['this_pr_part']}")
    for vis in ov.get("visuals") or []:
        if isinstance(vis, dict) and (vis.get("src") or vis.get("figma_url")):
            v_cap = str(vis.get("caption") or vis.get("source_label") or "Big-picture screenshot").strip()
            v_marks = [str(a.get("label")).strip() for a in (vis.get("annotations") or []) if isinstance(a, dict) and a.get("label")]
            mark_note = f" (red marks: {', '.join(v_marks)})" if v_marks else ""
            lines.append(f"- **Visual:** {v_cap}{mark_note}")
    lines.extend(
        [
            f"- **Before:** {ov['before_state']}",
            f"- **After:** {ov['after_state']}",
            "",
        ]
    )

    footprint_rows = build_change_footprint(manifest, plan)
    if footprint_rows:
        lines.extend(["## What this PR touches", "", "| Part | What changed | Size |", "| :--- | :--- | :--- |"])
        for row in footprint_rows:
            part = f"{row['label']} (`{row['path']}`)" if row["label"] else f"`{row['path']}`"
            change = row["change"] or ", ".join(p.rsplit("/", 1)[-1] for p in row["files"][:3])
            if row["entry_points"]:
                change += " — " + ", ".join(f"`{e}`" for e in row["entry_points"])
            n_files = len(row["files"])
            size = f"{n_files} file{'s' if n_files != 1 else ''}, +{row['additions']:,} / −{row['deletions']:,}"
            safe_change = change.replace("|", r"\|")
            lines.append(f"| {part} | {safe_change} | {size} |")
        lines.append("")

    diagram = ov.get("_diagram")
    if diagram and diagram.get("nodes"):
        lines.extend(["## How the parts connect", ""])
        lines.extend(render_diagram_mermaid(diagram))
        lines.append("")
        by_id = {n["id"]: n["label"] for n in diagram["nodes"]}
        for e in diagram["edges"]:
            ev = e.get("evidence")
            ev_txt = f" (`{ev['path']}{':' + str(ev['line']) if ev.get('line') else ''}`)" if ev else ""
            status = "" if diagram["mode"] == "plain" else f"**{DIAGRAM_STATUS_LABELS[e['status']]}** "
            lines.append(f"- {status}{by_id[e['from']]} → {by_id[e['to']]}: `{e['label']}`{ev_txt}")
        lines.append("")

    facts = ov.get("_ship_facts") or []
    if facts:
        lines.extend(["## Ship facts", ""])
        for fact in facts:
            if fact["status"] == "present":
                lines.append(f"- **{fact['label']}:** {fact['value']}")
            elif fact["status"] == "unknown":
                lines.append(f"- **{fact['label']}:** not checked yet")
        none_labels = [f["label"] for f in facts if f["status"] == "none"]
        if none_labels:
            lines.append(f"- **None:** {', '.join(none_labels)}")
        lines.append("")

    for idx, st in enumerate(plan["steps"], start=1):
        lyr = VALID_LAYERS[st["layer"]]
        lines.append(f"## {idx}. {st['title']} ({lyr['short']})")
        lead = str(st.get("explanation") or st.get("why_now") or "").strip()
        if lead:
            lines.append(lead)
        for vis in st.get("visuals") or []:
            if isinstance(vis, dict) and (vis.get("src") or vis.get("figma_url")):
                v_cap = str(vis.get("caption") or vis.get("source_label") or "UI screenshot").strip()
                v_marks = [str(a.get("label")).strip() for a in (vis.get("annotations") or []) if isinstance(a, dict) and a.get("label")]
                mark_note = f" (red marks: {', '.join(v_marks)})" if v_marks else ""
                lines.append(f"- **Visual:** {v_cap}{mark_note}")
        for pt in st.get("points") or []:
            if isinstance(pt, dict) and pt.get("text"):
                anc = f"**{pt['anchor']}:** " if pt.get("anchor") else ""
                lines.append(f"- {anc}{pt['text']}")
        for co in st.get("callouts") or []:
            if isinstance(co, dict) and co.get("text"):
                ckind = VALID_CALLOUT_KINDS.get(str(co.get("kind", "")).lower(), VALID_CALLOUT_KINDS["decision"])
                lines.append(f"- **{ckind['label']}:** {co['text']}")
        for gap in st.get("untested_gaps") or []:
            lines.append(f"- **Missing test coverage:** {gap}")
        for hl in st.get("diff_highlights") or []:
            if isinstance(hl, dict) and hl.get("title") and hl.get("explanation"):
                lines.append(f"- **Note on L{hl.get('lines')} — {hl['title']}:** {hl['explanation']}")
        for sl in st["_slices"]:
            h = hunk_map[sl["hunk_id"]]
            loc = f"L{sl['ranges'][0][0]}" if sl.get("ranges") else (f"L{h['new_start']}" if not h["is_synthetic"] else "file")
            link = safe_http_url(h.get("deep_link"))
            ref = f"[`{h['file_path']}:{loc}`]({link})" if link else f"`{h['file_path']}:{loc}`"
            lines.append(f"- {ref}")
        lines.append("")

    if e2e:
        lines.extend(e2e_panel.render_markdown(e2e))
    if approvals:
        lines.extend(owners_panel.render_markdown(approvals))

    mech_groups = (plan.get("mechanical") or {}).get("groups") or []
    if mech_groups:
        lines.append(f"## Appendix: docs, records & boilerplate ({stats['total_hunks']}/{stats['total_hunks']} hunks accounted)")
        for grp in mech_groups:
            lines.append(f"- **{grp['title']}:** {grp.get('reason') or 'Mechanical changes'}")
        lines.append("")

    lines.extend(github_panel.render_github_markdown(github_cfg))

    lines.extend(["", "---", "", f"<sub>Made with [unmaze]({UNMAZE_MD_URL}), {UNMAZE_PITCH}.</sub>"])

    return "\n".join(strip_concept_markup(line) for line in lines) + "\n"


def build_pr_share_blurb(
    manifest: dict[str, Any],
    plan: dict[str, Any],
    board_url: str,
    e2e: dict[str, Any] | None = None,
) -> str:
    """Build a short, ready-to-paste GitHub PR description or comment linking to the guide."""
    safe_url = safe_http_url(board_url) or board_url.strip()
    ov = plan.get("overview") or {}
    lead = str(ov.get("this_pr_part") or ov.get("whole_task") or ov.get("tldr") or "").strip()
    hunk_map: dict[str, dict[str, Any]] = {h["id"]: h for h in manifest.get("hunks") or []}

    lines: list[str] = [
        "### Guided code review",
        "",
        f"**[Open the interactive review guide →]({safe_url})**",
    ]
    if lead:
        lines.extend(["", lead])

    steps = plan.get("steps") or []
    if steps:
        lines.extend(["", "**Reading order:**"])
        for idx, st in enumerate(steps, start=1):
            seen_files: list[str] = []
            for sl in st.get("_slices") or []:
                h = hunk_map.get(sl["hunk_id"])
                if h and h["file_path"] not in seen_files:
                    seen_files.append(h["file_path"])
            if not seen_files:
                for raw_id in st.get("hunk_ids") or []:
                    hid = str(raw_id).split(":", 1)[0]
                    h = hunk_map.get(hid)
                    if h and h["file_path"] not in seen_files:
                        seen_files.append(h["file_path"])
            shown = seen_files[:2]
            extra = len(seen_files) - len(shown)
            files_txt = ", ".join(f"`{p}`" for p in shown)
            if extra > 0:
                files_txt += f" (+{extra} more)"
            suffix = f" — {files_txt}" if files_txt else ""
            lines.append(f"{idx}. **{st['title']}**{suffix}")

    if e2e and e2e.get("counts"):
        counts = e2e["counts"]
        passed = counts.get("pass", counts.get("passed", 0))
        total = e2e.get("total", counts.get("total", 0))
        if total:
            lines.extend(["", f"**Tested end to end:** {passed}/{total} checks passed (with browser GIFs in the guide)."])

    lines.extend([
        "",
        f"<sub>Made with [unmaze]({UNMAZE_PR_BLURB_URL}) — interactive code review guides for Claude Code.</sub>",
    ])
    return "\n".join(strip_concept_markup(line) for line in lines) + "\n"
