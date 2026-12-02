"""Render individual code rows and inline review notes."""

from __future__ import annotations

from typing import Any

from unmaze.board.concepts.prose import fmt_prose
from unmaze.board.diff.highlight import highlight_code_line
from unmaze.diff.links import compute_row_pr_url
from unmaze.markup import esc


def render_code_row_html(
    *,
    cls: str,
    old_line: int | None,
    new_line: int | None,
    pr_old_line: int | None = None,
    pr_new_line: int | None = None,
    raw_deep_url: str | None = None,
    sig: str,
    content: str,
    lang: str,
    extra_attrs: str = "",
    trailing_html: str = "",
) -> str:
    old_s = str(old_line) if old_line is not None else ""
    new_s = str(new_line) if new_line is not None else ""
    highlighted = highlight_code_line(content, lang)

    eff_pr_old = pr_old_line if pr_old_line is not None else old_line
    eff_pr_new = pr_new_line if pr_new_line is not None else new_line

    old_url = (
        compute_row_pr_url(raw_deep_url, pr_old_line=eff_pr_old, pr_new_line=None, prefer_side="left")
        if old_line is not None and eff_pr_old is not None
        else None
    )
    new_url = (
        compute_row_pr_url(raw_deep_url, pr_old_line=None, pr_new_line=eff_pr_new, prefer_side="right")
        if new_line is not None and eff_pr_new is not None
        else None
    )
    primary_url = new_url or old_url or compute_row_pr_url(
        raw_deep_url, pr_old_line=eff_pr_old, pr_new_line=eff_pr_new
    )
    target_ln_lbl = (
        f"line {eff_pr_new}"
        if eff_pr_new is not None
        else (f"deleted line {eff_pr_old}" if eff_pr_old is not None else "line")
    )

    old_cell = (
        f'<a class="ln ln-link" href="{esc(old_url)}" target="_blank" rel="noopener noreferrer" '
        f'title="Open base line {eff_pr_old} in PR ↗">{esc(old_s)}</a>'
        if old_url
        else f'<span class="ln" aria-hidden="true">{esc(old_s)}</span>'
    )
    new_cell = (
        f'<a class="ln ln-link" href="{esc(new_url)}" target="_blank" rel="noopener noreferrer" '
        f'title="Open line {eff_pr_new} in PR ↗">{esc(new_s)}</a>'
        if new_url
        else f'<span class="ln" aria-hidden="true">{esc(new_s)}</span>'
    )
    hover_jump_html = (
        f'<a class="row-pr-jump" href="{esc(primary_url)}" target="_blank" rel="noopener noreferrer" '
        f'title="Jump to {esc(target_ln_lbl)} in GitHub PR to comment ↗">PR ↗</a>'
        if primary_url
        else ""
    )

    line_attrs = ""
    if eff_pr_new is not None and new_line is not None:
        line_attrs += f' data-pn="{int(eff_pr_new)}"'
    if eff_pr_old is not None and old_line is not None:
        line_attrs += f' data-po="{int(eff_pr_old)}"'

    return (
        f'<span class="dl {cls}"{line_attrs}{extra_attrs}>'
        f"{old_cell}"
        f"{new_cell}"
        f'<span class="sig" aria-hidden="true">{sig}</span>'
        f'<span class="code-txt">{highlighted}</span>'
        f"{trailing_html}"
        f"{hover_jump_html}"
        f"</span>"
    )


def render_inline_note_html(hl_entry: dict[str, Any], concept_lookup: dict[str, str]) -> str:
    """One code note, rendered as a row inside the diff right above the lines it explains."""
    title = str(hl_entry["title"]).strip()
    sep = "" if title[-1:] in ".:!?" else ":"
    lines_label = f'L{hl_entry["lines_raw"]}'.replace("-", "–")
    lines_html = (
        f'<a class="hl-note-lines" href="{esc(hl_entry["pr_url"])}" target="_blank" rel="noopener noreferrer" '
        f'title="Open these lines in the PR">{esc(lines_label)} ↗</a>'
        if hl_entry.get("pr_url")
        else f'<span class="hl-note-lines">{esc(lines_label)}</span>'
    )
    uid = esc(hl_entry["uid"])
    return (
        f'<span class="hl-note" role="note" id="hl-note-{uid}" data-hl-trigger="{uid}">'
        f'<button type="button" class="hl-note-head" aria-expanded="false" aria-controls="hl-body-{uid}">'
        f'<span class="hl-num" aria-hidden="true">{esc(hl_entry["num"])}</span>'
        f'<strong class="hl-note-title">{fmt_prose(title.rstrip(".:!?"), {})}</strong>'
        f'<span class="hl-chev" aria-hidden="true">▸</span></button>'
        f"{lines_html}"
        f'<span class="hl-note-text" id="hl-body-{uid}">{fmt_prose(hl_entry["explanation"], concept_lookup)}</span>'
        f"</span>"
    )
