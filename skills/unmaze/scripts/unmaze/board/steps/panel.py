"""Render guided review steps and their shared navigation buttons."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from unmaze.board.assets import render_template
from unmaze.board.concepts.prose import fmt_prose
from unmaze.board.diff.cards import SliceCards
from unmaze.board.visuals.panel import render_visuals_block_html
from unmaze.markup import esc
from unmaze.plan.schema import VALID_CALLOUT_KINDS, VALID_LAYERS


def next_button(index: int, label: str, *, primary: bool = True) -> str:
    css_class = "nav-btn nav-btn-primary" if primary else "nav-btn"
    return (
        f'<button type="button" class="{css_class}" data-nav-dir="next" '
        f'data-default-label="{label}" data-goto-index="{index}">{label}</button>'
    )


def render_rotated_structured_blocks_html(
    step: dict[str, Any], concept_lookup: dict[str, str]
) -> str:
    """Render Dynamic Visual Modulation blocks (anchored bullets and/or compact decision tables)."""
    blocks: list[str] = []

    # 1. Compact structured table (`headers` + `rows`, capped at 5 rows for low cognitive load)
    tbl = step.get("table")
    if isinstance(tbl, dict) and tbl.get("headers") and tbl.get("rows"):
        headers = [str(h) for h in tbl["headers"]]
        rows = tbl["rows"][:5]
        th_html = "".join(f'<th scope="col">{fmt_prose(h, concept_lookup)}</th>' for h in headers)
        tr_list: list[str] = []
        for r in rows:
            if isinstance(r, list):
                tds = "".join(f"<td>{fmt_prose(cell, concept_lookup)}</td>" for cell in r)
                tr_list.append(f"<tr>{tds}</tr>")
        blocks.append(
            f'<div class="table-wrap"><table class="mod-table">'
            f"<thead><tr>{th_html}</tr></thead><tbody>{''.join(tr_list)}</tbody></table></div>"
        )

    # 2. Bold-anchored 1-sentence bullet points (`points`, capped at 5 items)
    pts = step.get("points")
    if isinstance(pts, list) and pts:
        li_items: list[str] = []
        for pt in pts[:5]:
            if isinstance(pt, dict) and pt.get("text"):
                anchor = str(pt.get("anchor") or "").strip()
                lead = f"<strong>{fmt_prose(anchor, concept_lookup)}:</strong> " if anchor else ""
                li_items.append(f"<li>{lead}{fmt_prose(pt['text'], concept_lookup)}</li>")
            elif isinstance(pt, str) and pt.strip():
                li_items.append(f"<li>{fmt_prose(pt.strip(), concept_lookup)}</li>")
        if li_items:
            blocks.append(f'<ul class="anchored-list">{"".join(li_items)}</ul>')

    return "".join(blocks)


def render_step_panels(
    steps: list[dict], step_to_chapter: dict[str, tuple[int, dict]], file_cards: SliceCards,
    concept_lookup: dict[str, str], asset_dirs: list[Path], after_steps_button: str,
) -> list[str]:
    panels_html = []
    total_main_steps = len(steps)
    for idx, st in enumerate(steps, start=1):
        sid = st["id"]
        lyr = st["layer"]
        lyr_info = VALID_LAYERS[lyr]
        ch_entry = step_to_chapter.get(sid)
        ch_id = ch_entry[1]["id"] if ch_entry else ""
        if ch_entry:
            c_idx, ch_obj = ch_entry
            pos_in_ch = ch_obj["step_ids"].index(sid) + 1
            eyebrow_txt = (
                f"Chapter {c_idx}: {esc(ch_obj['title'])} · Step {pos_in_ch} of {len(ch_obj['step_ids'])} · "
                f"{esc(lyr_info['label'])}"
            )
        else:
            slice_prefix = f"{esc(st['slice'])} · " if st.get("slice") else ""
            eyebrow_txt = f"Step {idx} of {total_main_steps} · {slice_prefix}{esc(lyr_info['label'])}"

        lead = str(st.get("explanation") or st.get("why_now") or "").strip()
        lead_html = f'<p class="lead-text">{fmt_prose(lead, concept_lookup)}</p>' if lead else ""
        rotated_blocks_html = render_rotated_structured_blocks_html(st, concept_lookup)
        step_visuals_html = render_visuals_block_html(
            st.get("visuals"),
            search_dirs=asset_dirs,
            concept_lookup=concept_lookup,
            eager=False,
            block_id=sid,
        )

        callouts_html: list[str] = []
        for co in st.get("callouts") or []:
            if not isinstance(co, dict) or not co.get("text"):
                continue
            ckind = str(co.get("kind") or "decision").lower()
            cinfo = VALID_CALLOUT_KINDS.get(ckind, VALID_CALLOUT_KINDS["decision"])
            callouts_html.append(
                f'<div class="callout callout-{esc(ckind)}">'
                f'<strong>{esc(cinfo["symbol"])} {esc(cinfo["label"])}:</strong> '
                f'{fmt_prose(co["text"], concept_lookup)}</div>'
            )

        gaps = [str(g).strip() for g in (st.get("untested_gaps") or []) if str(g).strip()][:5]
        if gaps:
            gap_items = "".join(f"<li>{fmt_prose(g, concept_lookup)}</li>" for g in gaps)
            callouts_html.append(
                f'<div class="callout callout-risk">'
                f"<strong>! Missing test coverage:</strong>"
                f'<ul class="compact-list">{gap_items}</ul></div>'
            )

        collapse_hunks = lyr == "verification"
        hunk_notes = st.get("hunk_notes") or {}
        only_multiple = len(st["_slices"]) > 1

        cards_rendered: list[str] = []
        for sl in st["_slices"]:
            note_val = None
            if isinstance(hunk_notes, dict) and only_multiple:
                note_val = hunk_notes.get(sl["raw"]) or hunk_notes.get(sl["hunk_id"])
            cards_rendered.append(file_cards.render(
                sl, st["_timeline_order"], collapsed=collapse_hunks, note=note_val,
            ))

        prev_btn = (
            f'<button type="button" class="nav-btn" data-nav-dir="prev" data-goto-index="{idx - 1}">'
            f'← {"Overview" if idx == 1 else "Previous"}</button>'
        )
        if idx < total_main_steps:
            nxt_st = steps[idx]
            nxt_ch = step_to_chapter.get(nxt_st["id"])
            if nxt_ch and (not ch_entry or nxt_ch[1]["id"] != ch_entry[1]["id"]):
                next_label = f"Next Chapter: {esc(nxt_ch[1]['title'])} →"
            else:
                next_label = f"Next: {esc(VALID_LAYERS[nxt_st['layer']]['short'])} →"
            next_btn = next_button(idx + 1, next_label)
        else:
            next_btn = after_steps_button

        step_areas_csv = ",".join(st.get("_area_ids") or [])
        panels_html.append(
            render_template(
                "steps/step.html",
                id=esc(sid),
                index=idx,
                chapter=esc(ch_id),
                areas=esc(step_areas_csv),
                eyebrow=eyebrow_txt,
                title=fmt_prose(st['title'], concept_lookup),
                lead=lead_html,
                blocks=rotated_blocks_html,
                visuals=step_visuals_html,
                callouts=''.join(callouts_html),
                cards=''.join(cards_rendered),
                previous=prev_btn,
                next_button=next_btn,
            )
        )

    return panels_html
