"""Render chapter and step navigation for the sidebar."""

from __future__ import annotations

from unmaze.board.assets import render_template
from unmaze.markup import esc
from unmaze.plan.concepts import strip_concept_markup
from unmaze.plan.schema import VALID_LAYERS


def render_chapter_tabs(chapters: list[dict], steps: list[dict], step_index_by_id: dict[str, int]) -> str:
    arc_nav_items: list[str] = []
    if chapters:
        for c_idx, ch in enumerate(chapters, start=1):
            cid = ch["id"]
            first_sid = ch["step_ids"][0]
            first_panel_idx = step_index_by_id[first_sid]
            sub_btns: list[str] = []
            for s_pos, sid in enumerate(ch["step_ids"], start=1):
                p_idx = step_index_by_id[sid]
                st_obj = steps[p_idx - 1]
                lyr_short = VALID_LAYERS[st_obj["layer"]]["short"]
                sub_btns.append(
                    f'<button type="button" class="arc-subtab" data-panel-index="{p_idx}" data-chapter-id="{esc(cid)}">'
                    f'<span class="arc-sub-dot" aria-hidden="true"></span>'
                    f'<span class="arc-sub-txt">{s_pos}. {esc(strip_concept_markup(st_obj["title"]))}</span>'
                    f'<span class="arc-sub-tag">{esc(lyr_short)}</span>'
                    f"</button>"
                )
            arc_nav_items.append(
                render_template(
                    "navigation/chapter.html",
                    id=esc(cid),
                    first_step=first_panel_idx,
                    number=c_idx,
                    title=esc(strip_concept_markup(ch['title'])),
                    subtabs=''.join(sub_btns),
                )
            )
    else:
        for idx, st in enumerate(steps, start=1):
            lyr_short = VALID_LAYERS[st["layer"]]["short"]
            arc_nav_items.append(
                f'<button type="button" class="arc-tab" data-panel-index="{idx}">'
                f'<span class="arc-ch-num">{idx}</span>'
                f'<span class="arc-tab-label">{esc(strip_concept_markup(st["title"]))}</span>'
                f'<span class="arc-sub-tag">{esc(lyr_short)}</span>'
                f"</button>"
            )

    return "".join(arc_nav_items)
