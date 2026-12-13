"""Render source links, the footprint and ship facts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from unmaze.board.assets import render_template
from unmaze.board.concepts.prose import fmt_prose
from unmaze.board.diagram.panel import render_diagram_html
from unmaze.board.visuals.panel import render_overview_visuals_html
from unmaze.markup import esc
from unmaze.plan.concepts import strip_concept_markup
from unmaze.plan.overview import MAX_FOOTPRINT_ROWS, VALID_LINK_KINDS, build_change_footprint
from unmaze.plan.schema import VALID_LAYERS

_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")


def _fmt_plain_inline_code(text: str) -> str:
    """Escape text and render `code` spans without interactive links (safe inside buttons)."""
    clean = strip_concept_markup(text)
    out: list[str] = []
    pos = 0
    for m in _INLINE_CODE_RE.finditer(clean):
        out.append(esc(clean[pos : m.start()]))
        out.append(f'<code class="ov-chip-code">{esc(m.group(1))}</code>')
        pos = m.end()
    out.append(esc(clean[pos:]))
    return "".join(out)


def render_source_links_html(links: list[dict[str, str]]) -> str:
    if not links:
        return ""
    pills = "".join(
        f'<a class="source-link" href="{esc(lk["url"])}" target="_blank" rel="noopener noreferrer">'
        f'<span class="source-kind">{esc(VALID_LINK_KINDS.get(lk["kind"], "Link"))}</span>'
        f'<span class="source-label">{esc(lk["label"])}</span>'
        f'<span class="source-arrow" aria-hidden="true">↗</span></a>'
        for lk in links
    )
    return f'<nav class="source-links" aria-label="Ticket, design and spec links">{pills}</nav>'


def _fmt_count(n: int) -> str:
    return f"{n:,}"


def _render_footprint_rows(rows: list[dict[str, Any]], concept_lookup: dict[str, str]) -> str:
    body: list[str] = []
    for row in rows:
        n_files = len(row["files"])
        label_html = f'<span class="fp-label">{esc(row["label"])}</span>' if row["label"] else ""
        if row["change"]:
            change_html = f"<span>{fmt_prose(row['change'], concept_lookup)}</span>"
        else:
            names = [p.rsplit("/", 1)[-1] for p in row["files"]]
            if len(names) > 3:
                all_names = ", ".join(names)
                change_html = (
                    f'<span class="fp-files" title="{esc(all_names)}">'
                    f'{esc(", ".join(names[:3]))} +{len(names) - 3} more</span>'
                )
            else:
                change_html = f'<span class="fp-files">{esc(", ".join(names))}</span>'
        entry_html = (
            '<span class="fp-entries">'
            + "".join(f'<code class="inline-code">{esc(e)}</code>' for e in row["entry_points"])
            + "</span>"
            if row["entry_points"]
            else ""
        )
        body.append(
            f"<tr>"
            f'<td class="fp-part">{label_html}<code class="fp-path">{esc(row["path"])}</code></td>'
            f'<td class="fp-change">{change_html}{entry_html}</td>'
            f'<td class="fp-size"><span>{n_files} file{"s" if n_files != 1 else ""}</span>'
            f'<span><span class="stat-add">+{_fmt_count(row["additions"])}</span> '
            f'<span class="stat-del">−{_fmt_count(row["deletions"])}</span></span></td>'
            f"</tr>"
        )
    return "".join(body)


def render_footprint_html(rows: list[dict[str, Any]], concept_lookup: dict[str, str]) -> str:
    if not rows:
        return ""
    shown = rows[:MAX_FOOTPRINT_ROWS]
    hidden = rows[MAX_FOOTPRINT_ROWS:]
    table_head = '<thead><tr><th scope="col">Part</th><th scope="col">What changed</th><th scope="col">Size</th></tr></thead>'
    more_html = ""
    if hidden:
        hidden_files = sum(len(r["files"]) for r in hidden)
        part_word = "part" if len(hidden) == 1 else "parts"
        file_word = "file" if hidden_files == 1 else "files"
        more_html = (
            f'<details class="fp-more-details">'
            f'<summary class="fp-more-summary">Show {len(hidden)} more {part_word} ({hidden_files} {file_word})</summary>'
            f'<div class="table-wrap fp-more-wrap"><table class="mod-table footprint-table">'
            f'{table_head}<tbody>{_render_footprint_rows(hidden, concept_lookup)}</tbody></table></div>'
            f"</details>"
        )
    return (
        f'<div class="this-pr-section">'
        f'<h3 class="block-heading">What this PR touches</h3>'
        f'<div class="table-wrap"><table class="mod-table footprint-table">'
        f'{table_head}<tbody>{_render_footprint_rows(shown, concept_lookup)}</tbody></table></div>'
        f"{more_html}</div>"
    )


def render_ship_facts_html(facts: list[dict[str, str]], concept_lookup: dict[str, str]) -> str:
    if not facts:
        return ""
    present = [f for f in facts if f["status"] == "present"]
    unknown = [f for f in facts if f["status"] == "unknown"]
    none_facts = [f for f in facts if f["status"] == "none"]
    items: list[str] = []
    for fact in present:
        items.append(
            f'<li class="ship-item is-present"><span class="ship-badge">Yes</span>'
            f'<span class="ship-body"><span class="ship-label">{esc(fact["label"])}</span>'
            f'<span class="ship-text">{fmt_prose(fact["value"], concept_lookup)}</span></span></li>'
        )
    for fact in unknown:
        items.append(
            f'<li class="ship-item is-unknown"><span class="ship-badge">Not checked</span>'
            f'<span class="ship-body"><span class="ship-label">{esc(fact["label"])}</span>'
            f'<span class="ship-text">Nobody verified this yet, so check it before merging.</span></span></li>'
        )
    list_html = f'<ul class="ship-list">{"".join(items)}</ul>' if items else ""
    none_html = (
        f'<p class="ship-none"><span class="ship-badge">None</span>'
        f'<span>{esc(" · ".join(f["label"] for f in none_facts))}</span></p>'
        if none_facts
        else ""
    )
    return (
        f'<div class="this-pr-section">'
        f'<h3 class="block-heading">Ship facts</h3>'
        f"{list_html}{none_html}</div>"
    )


def render_this_pr_block_html(
    overview: dict[str, Any], footprint_rows: list[dict[str, Any]], concept_lookup: dict[str, str]
) -> str:
    this_pr_part = str(overview.get("this_pr_part") or "").strip()
    badge = "What we built in this PR" if this_pr_part else "What this PR changes"
    lead_html = f'<p class="this-pr-lead">{fmt_prose(this_pr_part, concept_lookup)}</p>' if this_pr_part else ""
    return (
        f'<div class="this-pr-block" role="region" aria-label="{esc(badge)}">'
        f'<span class="pr-part-badge">{esc(badge)}</span>'
        f"{lead_html}"
        f"{render_footprint_html(footprint_rows, concept_lookup)}"
        f"{overview.get('_diagram_html') or ''}"
        f"{render_ship_facts_html(overview.get('_ship_facts') or [], concept_lookup)}"
        f"</div>"
    )


def _render_overview_outline_html(
    plan: dict[str, Any],
    concept_lookup: dict[str, str],
    step_index_by_id: dict[str, int],
    mech_idx: int | None,
) -> str:
    steps = plan.get("steps") or []
    chapters = plan.get("chapters") or []
    mech_groups = (plan.get("mechanical") or {}).get("groups") or []
    if not steps:
        return ""
    step_by_id = {st["id"]: st for st in steps}
    rows: list[str] = []

    if chapters:
        col1_head, col2_head = "Chapter", "What's inside"
        for c_idx, ch in enumerate(chapters, start=1):
            first_p = step_index_by_id[ch["step_ids"][0]]
            ch_sum = str(ch.get("summary") or "").strip()
            sum_html = f'<p class="ov-ch-summary">{fmt_prose(ch_sum, concept_lookup)}</p>' if ch_sum else ""
            chips: list[str] = []
            for sid in ch["step_ids"]:
                p_idx = step_index_by_id[sid]
                st = step_by_id[sid]
                st_tip = strip_concept_markup(str(st.get("explanation") or st.get("why_now") or "").strip())
                tip_attr = f' title="{esc(st_tip)}"' if st_tip else ""
                chips.append(
                    f'<button type="button" class="ov-step-chip" data-overview-step="{p_idx}" '
                    f'data-goto-index="{p_idx}"{tip_attr}>'
                    f'<span class="ov-step-num">{p_idx}</span>'
                    f'<span>{_fmt_plain_inline_code(st["title"])}</span></button>'
                )
            chips_html = f'<div class="ov-step-chips">{"".join(chips)}</div>' if chips else ""
            rows.append(
                f'<tr data-overview-chapter="{esc(ch["id"])}">'
                f'<td class="ov-outline-lead"><button type="button" class="inline-jump" '
                f'data-goto-chapter="{esc(ch["id"])}" data-goto-index="{first_p}">'
                f'Chapter {c_idx} · {esc(strip_concept_markup(ch["title"]))} →</button></td>'
                f'<td class="ov-outline-detail">{sum_html}{chips_html}</td>'
                f"</tr>"
            )
    else:
        col1_head, col2_head = "Step", "What changed"
        for idx, st in enumerate(steps, start=1):
            lead = str(st.get("explanation") or st.get("why_now") or VALID_LAYERS[st["layer"]]["label"]).strip()
            rows.append(
                f'<tr data-overview-step-row="{idx}">'
                f'<td class="ov-outline-lead"><button type="button" class="inline-jump" '
                f'data-overview-step="{idx}" data-goto-index="{idx}">'
                f'Step {idx} · {_fmt_plain_inline_code(st["title"])} →</button></td>'
                f'<td class="ov-outline-detail">{fmt_prose(lead, concept_lookup)}</td>'
                f"</tr>"
            )

    if mech_groups and mech_idx is not None:
        mech_slice_count = sum(len(g.get("_slices") or []) for g in mech_groups)
        titles = " · ".join(esc(str(g.get("title") or "Boilerplate")) for g in mech_groups)
        rows.append(
            f'<tr class="ov-appendix-row" data-overview-step-row="{mech_idx}">'
            f'<td class="ov-outline-lead"><button type="button" class="inline-jump ov-appendix-jump" '
            f'data-overview-step="{mech_idx}" data-goto-index="{mech_idx}">'
            f'Appendix ({mech_slice_count}) →</button></td>'
            f'<td class="ov-outline-detail"><span class="ov-appendix-list">{titles}</span></td>'
            f"</tr>"
        )

    return (
        f'<div class="ov-outline-section">'
        f'<h3 class="block-heading ov-outline-heading">What\'s in this review</h3>'
        f'<div class="table-wrap"><table class="mod-table ov-outline-table">'
        f'<thead><tr><th scope="col">{col1_head}</th><th scope="col">{col2_head}</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></div>'
    )


def render_overview_panel(
    manifest: dict, plan: dict, asset_dirs: list[Path], concept_lookup: dict[str, str],
    step_index_by_id: dict[str, int], e2e_pill_html: str, all_links: list[dict],
    step_title_by_id: dict[str, str] | None = None, mech_idx: int | None = None,
) -> str:
    overview = plan["overview"]
    stats = manifest["stats"]
    steps = plan["steps"]
    total_main_steps = len(steps)
    chapters = plan.get("chapters") or []
    concepts = plan.get("concepts") or []
    step_titles = step_title_by_id or {
        st["id"]: f"Step {idx}: {strip_concept_markup(st['title'])}"
        for idx, st in enumerate(steps, start=1)
    }
    global_ctx = str(overview.get("global_context") or "").strip()
    global_ctx_p = f'<p class="lead-subtle">{fmt_prose(global_ctx, concept_lookup)}</p>' if global_ctx else ""
    overview_visuals_html = render_overview_visuals_html(
        plan,
        search_dirs=asset_dirs,
        concept_lookup=concept_lookup,
        step_titles=step_titles,
    )
    source_links_html = render_source_links_html([lk for lk in all_links if lk["kind"] != "ticket"])
    overview["_diagram_html"] = render_diagram_html(overview.get("_diagram"), manifest)
    this_pr_block_html = render_this_pr_block_html(
        overview, build_change_footprint(manifest, plan), concept_lookup
    )

    concepts_bar_html = ""
    if concepts:
        new_tag_html = ' <span class="concept-new-tag">new</span>'
        c_btns = "".join(
            f'<button type="button" class="concept-chip" data-concept="{esc(c["id"])}">'
            f'{esc(c["term"])}'
            f'{new_tag_html if c.get("origin") == "introduced" else ""}'
            f' <span class="concept-dot" aria-hidden="true">?</span></button>'
            for c in concepts
        )
        concepts_bar_html = (
            f'<div class="concepts-Primer-box">'
            f'<span class="ba-label">Terms &amp; pieces in this review — click any chip (or dotted link in text) for a quick rundown:</span>'
            f'<div class="concept-chip-row">{c_btns}</div></div>'
        )

    chapters_preview_html = _render_overview_outline_html(
        plan, concept_lookup, step_index_by_id, mech_idx
    )

    first_btn_label = (
        f"Start Chapter 1: {esc(strip_concept_markup(chapters[0]['title']))} →"
        if chapters
        else f"Start Step 1: {esc(VALID_LAYERS[steps[0]['layer']]['short'])} →"
    )

    return render_template(
        "overview/panel.html",
        files=stats['total_files'],
        additions=stats['total_additions'],
        deletions=stats['total_deletions'],
        links=source_links_html,
        task=fmt_prose(overview['whole_task'], concept_lookup),
        context=global_ctx_p,
        e2e=e2e_pill_html,
        pr=this_pr_block_html,
        visuals=overview_visuals_html,
        before=fmt_prose(overview['before_state'], concept_lookup),
        after=fmt_prose(overview['after_state'], concept_lookup),
        concepts=concepts_bar_html,
        chapters=chapters_preview_html,
        step_count=total_main_steps,
        start_label=first_btn_label,
    )
