"""Render the file timeline card for a hunk slice."""

from __future__ import annotations

import re
from typing import Any

from unmaze.board.assets import render_template
from unmaze.board.concepts.prose import fmt_prose
from unmaze.board.diff.highlight import detect_lang_family
from unmaze.board.diff.rows import render_code_row_html, render_inline_note_html
from unmaze.diff.links import compute_row_pr_url
from unmaze.diff.timeline import build_file_timeline_tokens, evaluate_file_at_step
from unmaze.markup import esc, safe_http_url


EXPAND_CHUNK = 15


def render_timeline_slice_card_html(
    *,
    card_uid: str,
    file_obj: dict[str, Any],
    hunk: dict[str, Any],
    slice_item: dict[str, Any],
    file_tokens: list[dict[str, Any]],
    step_order: int,
    total_step_order: int,
    note: str | None,
    concept_lookup: dict[str, str],
    collapsed: bool,
    area_id: str = "",
    area_label: str = "",
) -> str:
    fpath = file_obj["path"]
    lang = detect_lang_family(fpath)
    has_full_file = bool(file_obj.get("post_lines")) and not hunk["is_synthetic"]

    active_keys = {(hunk["id"], r_idx) for r_idx in slice_item["row_indices"]}
    eval_rows = evaluate_file_at_step(
        file_tokens,
        has_full_file=has_full_file,
        step_order=step_order,
        active_keys=active_keys,
    )

    active_indices = [i for i, r in enumerate(eval_rows) if r.get("active")]
    if not active_indices:
        active_indices = [0] if eval_rows else []

    first_act = active_indices[0] if active_indices else 0
    last_act = active_indices[-1] if active_indices else 0
    win_start = max(0, first_act - 3)
    win_end = min(len(eval_rows) - 1, last_act + 3) if eval_rows else -1

    # Compute effective 1-based step line for each row (attaching `del` rows to the replacement `new_line` below)
    eff_lines: list[int] = [1] * len(eval_rows)
    next_known_nl: int | None = None
    for r_i in range(len(eval_rows) - 1, -1, -1):
        r_nl = eval_rows[r_i].get("new_line")
        if r_nl is not None:
            next_known_nl = int(r_nl)
            eff_lines[r_i] = next_known_nl
        elif next_known_nl is not None:
            eff_lines[r_i] = next_known_nl
        else:
            eff_lines[r_i] = int(eval_rows[r_i].get("old_line") or 1)

    slice_highlights: list[dict[str, Any]] = slice_item.get("_highlights") or []
    if slice_highlights and eval_rows:
        for hl in slice_highlights:
            matched_eval_idxs = [
                i for i, eln in enumerate(eff_lines)
                if any(lo <= eln <= hi for lo, hi in hl["ranges"])
            ]
            if matched_eval_idxs:
                win_start = min(win_start, matched_eval_idxs[0])
                win_end = max(win_end, matched_eval_idxs[-1])

    ctx_before = eval_rows[max(0, win_start - 60) : win_start]
    main_window = eval_rows[win_start : win_end + 1] if win_end >= win_start else []
    main_eff_lines = eff_lines[win_start : win_end + 1] if win_end >= win_start else []
    ctx_after = eval_rows[win_end + 1 : min(len(eval_rows), win_end + 1 + 60)]

    # File-at-this-step view (`F^(t)`: every non-deleted line currently in the file at Step `t`)
    step_file_rows = [r for r in eval_rows if r["kind"] != "del"]
    can_show_step_file = has_full_file and len(step_file_rows) > 0

    # Check if future steps add/delete more lines in this file later in the timeline
    has_future_changes = any(tok["step_order"] > step_order for tok in file_tokens if tok["step_order"] > 0)
    has_past_changes = any(tok["step_order"] < step_order for tok in file_tokens if tok["step_order"] > 0)

    timeline_tag = ""
    if has_future_changes or has_past_changes:
        if has_future_changes and not has_past_changes:
            t_lbl = "Step 1 state of file"
        elif has_future_changes and has_past_changes:
            t_lbl = "Intermediate file state"
        else:
            t_lbl = "Final PR state of file"
        timeline_tag = f'<span class="timeline-badge">{esc(t_lbl)}</span>'

    add_cnt = sum(1 for r in main_window if r.get("active") and r["kind"] == "add")
    del_cnt = sum(1 for r in main_window if r.get("active") and r["kind"] == "del")
    stat_parts: list[str] = []
    if add_cnt:
        stat_parts.append(f'<span class="stat-add">+{add_cnt}</span>')
    if del_cnt:
        stat_parts.append(f'<span class="stat-del">−{del_cnt}</span>')
    if not stat_parts:
        stat_parts.append(f'<span class="stat-neutral">{esc(hunk["file_status"])}</span>')
    stats_html = " ".join(stat_parts)

    if hunk["file_status"] == "renamed" and hunk["old_path"] != hunk["new_path"]:
        path_display = f"{esc(hunk['old_path'])} → {esc(hunk['new_path'])}"
    else:
        path_display = esc(fpath)

    # Compute deep link (if sliced, adjust GitHub `#diff-...R<line>` to slice's starting new_line)
    deep_url = safe_http_url(hunk.get("deep_link"))
    if deep_url and slice_item.get("ranges") and "#diff-" in deep_url:
        base_anchor = deep_url.split("#diff-", 1)[0]
        digest_part = re.match(r"^([0-9a-f]{64})", deep_url.split("#diff-", 1)[1])
        if digest_part:
            slice_first_ln = slice_item["ranges"][0][0]
            deep_url = f"{base_anchor}#diff-{digest_part.group(1)}R{slice_first_ln}"

    link_html = (
        f'<a class="hunk-pr-btn" href="{esc(deep_url)}" target="_blank" rel="noopener noreferrer" '
        f'aria-label="Open in PR: {esc(fpath)}">'
        f'Open in PR <span aria-hidden="true">↗</span></a>'
        if deep_url
        else ""
    )

    area_tag_html = (
        f'<span class="area-badge">{esc(area_label)}</span>'
        if area_label
        else ""
    )

    step_file_btn_html = (
        f'<button type="button" class="snapshot-toggle-btn" aria-pressed="false">'
        f"File at this step ({len(step_file_rows)})</button>"
        if can_show_step_file and step_order <= total_step_order
        else ""
    )

    before_bar_html = ""
    before_rows_html = ""
    if ctx_before:
        initial_chunk = min(EXPAND_CHUNK, len(ctx_before))
        before_bar_html = (
            f'<div class="ctx-bar ctx-bar-before" data-total="{len(ctx_before)}" data-shown="0">'
            f'<button type="button" class="ctx-btn ctx-more-btn" data-dir="before">'
            f"↑ Show {initial_chunk} lines above</button>"
            f'<button type="button" class="ctx-btn ctx-less-btn" data-dir="before" hidden>'
            f"Show less</button></div>"
        )
        before_rows_html = "".join(
            render_code_row_html(
                cls="dl-exp",
                old_line=row.get("old_line"),
                new_line=row.get("new_line"),
                pr_old_line=row.get("pr_old_line"),
                pr_new_line=row.get("pr_new_line"),
                raw_deep_url=deep_url,
                sig=" ",
                content=row.get("content", ""),
                lang=lang,
                extra_attrs=f' data-before-idx="{idx}" hidden',
            )
            for idx, row in enumerate(ctx_before)
        )

    after_bar_html = ""
    after_rows_html = ""
    if ctx_after:
        initial_chunk = min(EXPAND_CHUNK, len(ctx_after))
        after_rows_html = "".join(
            render_code_row_html(
                cls="dl-exp",
                old_line=row.get("old_line"),
                new_line=row.get("new_line"),
                pr_old_line=row.get("pr_old_line"),
                pr_new_line=row.get("pr_new_line"),
                raw_deep_url=deep_url,
                sig=" ",
                content=row.get("content", ""),
                lang=lang,
                extra_attrs=f' data-after-idx="{idx}" hidden',
            )
            for idx, row in enumerate(ctx_after)
        )
        after_bar_html = (
            f'<div class="ctx-bar ctx-bar-after" data-total="{len(ctx_after)}" data-shown="0">'
            f'<button type="button" class="ctx-btn ctx-more-btn" data-dir="after">'
            f"↓ Show {initial_chunk} lines below</button>"
            f'<button type="button" class="ctx-btn ctx-less-btn" data-dir="after" hidden>'
            f"Show less</button></div>"
        )

    # Map interactive diff_highlights onto `main_window` rows
    row_hl_map: dict[int, dict[str, Any]] = {}
    resolved_highlights: list[dict[str, Any]] = []
    for raw_hl in slice_highlights:
        matched_m_idxs = [
            m_i for m_i, eln in enumerate(main_eff_lines)
            if any(lo <= eln <= hi for lo, hi in raw_hl["ranges"])
        ]
        if not matched_m_idxs:
            continue
        seq_idx = len(resolved_highlights)
        num_sym = str(seq_idx + 1)
        hl_uid = f"{card_uid}-hl{seq_idx + 1}"
        start_row = main_window[matched_m_idxs[0]]
        hl_pr_url = compute_row_pr_url(
            deep_url,
            pr_old_line=start_row.get("pr_old_line"),
            pr_new_line=start_row.get("pr_new_line"),
        )
        hl_entry = {
            "uid": hl_uid,
            "num": num_sym,
            "title": raw_hl["title"],
            "explanation": raw_hl["explanation"],
            "lines_raw": raw_hl["lines_raw"],
            "pr_url": hl_pr_url,
            "start_m_idx": matched_m_idxs[0],
            "end_m_idx": matched_m_idxs[-1],
        }
        resolved_highlights.append(hl_entry)
        for m_i in range(matched_m_idxs[0], matched_m_idxs[-1] + 1):
            row_hl_map[m_i] = hl_entry

    main_rows_html: list[str] = []
    for m_idx, ln in enumerate(main_window):
        kind = ln["kind"]
        if kind == "add":
            sig, cls = "+", "dl-add"
        elif kind == "del":
            sig, cls = "-", "dl-del"
        elif kind == "ctx":
            sig = " "
            cls = "dl-ctx dl-past" if ln.get("from_earlier_step") else "dl-ctx"
        else:
            sig, cls = " ", "dl-meta"

        extra_attrs = ""
        hl_hit = row_hl_map.get(m_idx)
        if hl_hit:
            cls += " dl-has-hl"
            if m_idx == hl_hit["start_m_idx"]:
                cls += " dl-hl-start"
                main_rows_html.append(render_inline_note_html(hl_hit, concept_lookup))
            if m_idx == hl_hit["end_m_idx"]:
                cls += " dl-hl-end"
            extra_attrs = f' data-hl-id="{esc(hl_hit["uid"])}"'

        main_rows_html.append(
            render_code_row_html(
                cls=cls,
                old_line=ln.get("old_line"),
                new_line=ln.get("new_line"),
                pr_old_line=ln.get("pr_old_line"),
                pr_new_line=ln.get("pr_new_line"),
                raw_deep_url=deep_url if kind != "meta" else None,
                sig=sig,
                content=ln.get("content", ""),
                lang=lang if kind != "meta" else "plain",
                extra_attrs=extra_attrs,
            )
        )

    snapshot_block_html = ""
    if can_show_step_file:
        snap_rows = "".join(
            render_code_row_html(
                cls="dl-add" if r.get("active") and r["kind"] == "add" else "dl-ctx",
                old_line=None,
                new_line=r.get("new_line"),
                pr_old_line=r.get("pr_old_line"),
                pr_new_line=r.get("pr_new_line"),
                raw_deep_url=deep_url if r["kind"] != "meta" else None,
                sig="+" if (r.get("active") and r["kind"] == "add") else " ",
                content=r.get("content", ""),
                lang=lang if r["kind"] != "meta" else "plain",
            )
            for r in step_file_rows
        )
        snapshot_block_html = (
            f'<div class="snapshot-view" hidden>'
            f'<div class="snapshot-banner">Showing exact file state after this step '
            f'({len(step_file_rows)} lines; later steps are not added yet).</div>'
            f'<pre class="diff-pre" role="region" aria-label="File state at this step" tabindex="0">'
            f'<code class="diff-code">{snap_rows}</code></pre>'
            f"</div>"
        )

    hl_hint_html = ""
    if resolved_highlights:
        n_notes = len(resolved_highlights)
        note_word = "note" if n_notes == 1 else "notes"
        hl_hint_html = (
            f'<button type="button" class="notes-toggle-btn" data-notes-toggle aria-pressed="false" '
            f'data-hide-label="Hide {n_notes} {note_word}" data-show-label="Show {n_notes} {note_word}">'
            f"Hide {n_notes} {note_word}</button>"
        )

    caption_id = f"cap-{esc(card_uid)}"
    note_html = f'<p class="hunk-note">{fmt_prose(note, concept_lookup)}</p>' if note else ""
    diff_view_html = render_template(
        "diff/view.html",
        notes_class=" has-notes" if resolved_highlights else "",
        caption_id=caption_id,
        before_bar=before_bar_html,
        rows=before_rows_html + "".join(main_rows_html) + after_rows_html,
        after_bar=after_bar_html,
        snapshot=snapshot_block_html,
    )

    area_attr = f' data-area-id="{esc(area_id)}"' if area_id else ""
    area_attr += f' data-path="{esc(hunk.get("new_path") or fpath)}"'
    if hunk.get("old_path") and hunk.get("old_path") != (hunk.get("new_path") or fpath):
        area_attr += f' data-old-path="{esc(hunk["old_path"])}"'
    if collapsed:
        diff_view_html = render_template("diff/disclosure.html", diff=diff_view_html)

    return render_template(
        "diff/card.html",
        id=esc(card_uid),
        attributes=area_attr,
        caption_id=caption_id,
        path=path_display,
        area=area_tag_html,
        timeline=timeline_tag,
        notes_toggle=hl_hint_html,
        snapshot_toggle=step_file_btn_html,
        stats=stats_html,
        link=link_html,
        note=note_html,
        diff=diff_view_html,
    )


class SliceCards:
    """Reuse one token stream per file and number cards across steps and the appendix."""

    def __init__(self, manifest: dict, plan: dict, concept_lookup: dict[str, str]):
        self.hunks = {h["id"]: h for h in manifest["hunks"]}
        self.files = {f["path"]: f for f in manifest["files"]}
        self.total_steps = len(plan["steps"])
        self.concept_lookup = concept_lookup
        self.tokens = {}
        self.card_number = 0
        for file in manifest["files"]:
            hunks = [self.hunks[hid] for hid in file["hunk_ids"]]
            self.tokens[file["path"]] = build_file_timeline_tokens(file, hunks, plan["_row_step_order"])

    def render(self, item: dict, step_order: int, *, collapsed: bool, note: Any = None) -> str:
        self.card_number += 1
        hunk = self.hunks[item["hunk_id"]]
        path = hunk["file_path"]
        return render_timeline_slice_card_html(
            card_uid=f"s{self.card_number}",
            file_obj=self.files[path],
            hunk=hunk,
            slice_item=item,
            file_tokens=self.tokens[path],
            step_order=step_order,
            total_step_order=self.total_steps,
            note=note,
            concept_lookup=self.concept_lookup,
            collapsed=collapsed,
            area_id=item.get("_area_id", ""),
            area_label=item.get("_area_label", ""),
        )
