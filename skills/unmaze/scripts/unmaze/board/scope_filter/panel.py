"""Render the area filter tree."""

from __future__ import annotations

from typing import Any

from unmaze.board.assets import read_asset, render_template
from unmaze.markup import esc


def render_scope_popover_html(surfaces_tree: list[dict[str, Any]]) -> str:
    """Render the 2-level tree popover (`Role Surface -> App Area`, zero filenames)."""
    cb_box = read_asset("scope_filter/checkbox.html")
    groups_html: list[str] = []
    for surf in surfaces_tree:
        sid = surf["id"]
        slabel = surf["label"]
        s_steps = len(surf["step_indices"])
        s_count_txt = (
            f"{s_steps} step{'s' if s_steps != 1 else ''}"
            if s_steps > 0
            else "Appendix"
        )
        area_rows: list[str] = []
        for area in surf["areas"]:
            aid = area["id"]
            alabel = area["label"]
            a_steps = len(area["step_indices"])
            a_count_txt = (
                f"{a_steps} step{'s' if a_steps != 1 else ''}"
                if a_steps > 0
                else "Appendix"
            )
            area_rows.append(
                f'<div class="scope-row scope-area-row">'
                f'<label class="scope-label">'
                f'<input type="checkbox" class="cb-input scope-area-cb" '
                f'data-surface-id="{esc(sid)}" data-area-id="{esc(aid)}" data-area-label="{esc(alabel)}" checked>'
                f"{cb_box}"
                f'<span class="scope-area-name">{esc(alabel)}</span>'
                f"</label>"
                f'<span class="scope-meta-count">{esc(a_count_txt)}</span>'
                f'<button type="button" class="scope-only-btn" data-only-area="{esc(aid)}" '
                f'aria-label="Only {esc(alabel)}">Only</button>'
                f"</div>"
            )

        groups_html.append(
            f'<div class="scope-surface-group" data-surface-group="{esc(sid)}">'
            f'<div class="scope-row scope-surface-row">'
            f'<button type="button" class="scope-exp-btn" aria-expanded="true" '
            f'aria-label="Toggle {esc(slabel)} areas">▾</button>'
            f'<label class="scope-label">'
            f'<input type="checkbox" class="cb-input scope-surface-cb" '
            f'data-surface-id="{esc(sid)}" data-surface-label="{esc(slabel)}" checked>'
            f"{cb_box}"
            f'<span class="scope-surface-name">{esc(slabel)}</span>'
            f"</label>"
            f'<span class="scope-meta-count">{esc(s_count_txt)}</span>'
            f'<button type="button" class="scope-only-btn" data-only-surface="{esc(sid)}" '
            f'aria-label="Only {esc(slabel)}">Only</button>'
            f"</div>"
            f'<div class="scope-area-list">{"".join(area_rows)}</div>'
            f"</div>"
        )

    return render_template(
        "scope_filter/popover.html",
        groups=''.join(groups_html),
    )
