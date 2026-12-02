"""Render concept primers and their links."""

from __future__ import annotations

import re
from typing import Any

from unmaze.board.assets import render_template
from unmaze.board.concepts.prose import fmt_prose
from unmaze.markup import esc


def render_concept_templates_html(
    concepts: list[dict[str, Any]],
    *,
    concept_lookup: dict[str, str],
    step_title_by_id: dict[str, str],
) -> str:
    """Emit `<template id="concept-tpl-...">` blocks cloned safely into the Concept Modal."""
    tpls: list[str] = []
    for c in concepts:
        cid = c["id"]
        term = str(c["term"]).strip()
        is_new = c.get("origin") == "introduced"
        file_ref = str(c.get("file") or "").strip()
        what_it_is = str(c["what_it_is"]).strip()
        how_list = [str(x).strip() for x in (c.get("how_it_works") or []) if str(x).strip()][:5]
        pr_impact = str(c.get("pr_impact") or "").strip()
        rel_steps = [str(s) for s in (c.get("related_steps") or []) if str(s) in step_title_by_id]

        # Avoid self-linking the concept's own term inside its own modal
        inner_lookup = {k: v for k, v in concept_lookup.items() if v != cid}

        origin_pill = (
            '<span class="concept-origin-pill is-new">Introduced in this PR</span>'
            if is_new
            else '<span class="concept-origin-pill">Existing in repo</span>'
        )
        file_badge = f'<code class="concept-file-pill">{esc(file_ref)}</code>' if file_ref else ""
        meta_row = f'<div class="concept-meta-row">{origin_pill}{file_badge}</div>'
        how_heading = "How we set it up here" if is_new else "How it works in this repo"
        how_html = ""
        if how_list:
            lis = []
            for item in how_list:
                # Support both `**Anchor:** rest` and `**Anchor**: rest`
                m_bold = re.match(r"^\*\*([^*]+?):?\*\*:?\s*(.+)$", item)
                if m_bold:
                    lis.append(
                        f"<li><strong>{esc(m_bold.group(1))}:</strong> {fmt_prose(m_bold.group(2), inner_lookup)}</li>"
                    )
                else:
                    lis.append(f"<li>{fmt_prose(item, inner_lookup)}</li>")
            how_html = (
                f'<div class="concept-sec"><h3>{how_heading}</h3>'
                f'<ul class="anchored-list">{"".join(lis)}</ul></div>'
            )

        impact_html = (
            f'<div class="callout callout-decision"><strong>In this PR:</strong> {fmt_prose(pr_impact, inner_lookup)}</div>'
            if pr_impact
            else ""
        )

        jumps_html = ""
        if rel_steps:
            btns = "".join(
                f'<button type="button" class="nav-btn concept-jump-btn" data-goto-step="{esc(sid)}">'
                f"{esc(step_title_by_id[sid])} →</button>"
                for sid in rel_steps
            )
            jumps_html = f'<div class="concept-jumps"><span class="ba-label">Where in this review:</span><div class="concept-jump-row">{btns}</div></div>'

        tpls.append(
            render_template(
                "concepts/primer.html",
                id=esc(cid),
                term=esc(term),
                meta=meta_row,
                description=fmt_prose(what_it_is, inner_lookup),
                details=how_html,
                impact=impact_html,
                jumps=jumps_html,
            )
        )
    return "\n".join(tpls)


def build_concept_lookup(concepts: list[dict[str, Any]]) -> dict[str, str]:
    concept_lookup: dict[str, str] = {}
    for c in concepts:
        cid = c["id"]
        concept_lookup[cid.lower()] = cid
        t_low = str(c["term"]).strip().lower()
        concept_lookup[t_low] = cid
        concept_lookup[t_low.removesuffix("()")] = cid
        for alias in c.get("aliases") or []:
            a_low = str(alias).strip().lower()
            if a_low:
                concept_lookup[a_low] = cid
                concept_lookup[a_low.removesuffix("()")] = cid
    return concept_lookup
