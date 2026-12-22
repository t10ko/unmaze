"""Render recorded checks and before/after comparisons."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from unmaze.board.assets import read_asset, render_template
from unmaze.board.visuals.panel import compare_captions_html
from unmaze.e2e.results import KIND_LABELS, STATUS_LABELS, path_covers
from unmaze.markup import esc
from unmaze.marks import mark_key_html


_CODE_SPAN_RE = re.compile(r"`([^`\n]+)`")

SECTION_TITLE = "Tested end to end"


def _prose(value: Any) -> str:
    """Escape text, turning `code` spans into inline code."""
    text = str(value or "")
    out: list[str] = []
    pos = 0
    for m in _CODE_SPAN_RE.finditer(text):
        out.append(esc(text[pos : m.start()]))
        out.append(f'<code class="inline-code">{esc(m.group(1))}</code>')
        pos = m.end()
    out.append(esc(text[pos:]))
    return "".join(out)


def format_tested_at(raw: str) -> str:
    if not raw:
        return ""
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    day = f"{dt:%b} {dt.day}, {dt.year}"
    if "T" not in raw and " " not in raw:
        return day
    if dt.tzinfo:
        return f"{day} {dt.astimezone(timezone.utc):%H:%M} UTC"
    return f"{day} {dt:%H:%M}"


def _tone(model: dict[str, Any]) -> str:
    return "skipped" if model["counts"]["skipped"] else "pass"


def _passed_phrase(model: dict[str, Any]) -> str:
    passed, total = model["counts"]["pass"], model["total"]
    return f"all {total} passed" if passed == total and total > 1 else f"{passed} of {total} passed"


def stale_sentence(model: dict[str, Any]) -> str:
    return (
        f"These checks ran on an older commit ({model['tested_sha'][:7]}), "
        f"not the latest one ({(model['head_sha'] or '')[:7]})."
    )


def render_sidebar_tab_html(model: dict[str, Any], panel_index: int) -> str:
    passed, total = model["counts"]["pass"], model["total"]
    return (
        f'<button type="button" class="arc-tab arc-tab-e2e" data-panel-index="{panel_index}">'
        f'<span class="arc-ch-num" aria-hidden="true">▶</span>'
        f'<span class="arc-tab-label">{SECTION_TITLE}</span>'
        f'<span class="e2e-count is-{_tone(model)}" aria-label="{passed} of {total} passed">{passed}/{total}</span>'
        f"</button>"
    )


def render_overview_pill_html(model: dict[str, Any], panel_index: int) -> str:
    extras: list[str] = []
    if model["counts"]["skipped"]:
        extras.append(f'<span class="e2e-pill-skip">{model["counts"]["skipped"]} skipped</span>')
    if model["stale"]:
        extras.append('<span class="e2e-pill-stale">ran on an older commit</span>')
    sep = '<span class="e2e-pill-sep" aria-hidden="true">·</span>'
    return (
        f'<div class="e2e-pill-row">'
        f'<button type="button" class="e2e-pill is-{_tone(model)}" data-goto-index="{panel_index}">'
        f'<span class="e2e-dot" aria-hidden="true"></span>'
        f"<span>{SECTION_TITLE}: <strong>{_passed_phrase(model)}</strong></span>"
        + "".join(sep + e for e in extras)
        + '<span class="e2e-pill-arrow" aria-hidden="true">→</span></button></div>'
    )


COMPARE_TITLE = "Before vs after"


def _gif_figure(gif: dict[str, Any] | None, alt: str, label: str = "", extra_class: str = "") -> str:
    """One recording: a zoomable GIF, or a placeholder until it's uploaded."""
    if not gif:
        return ""
    if not gif.get("url"):
        return (
            f'<div class="e2e-gif-wait" role="note">GIF appears after upload'
            f' <code>{esc(gif["name"])}</code></div>'
        )
    size = gif.get("size")
    dims = f' width="{size[0]}" height="{size[1]}"' if size else ""
    aspect = f"{size[0] / size[1]:.4f}" if size else "1.6000"
    tag = f'<span class="e2e-gif-label">{esc(label)}</span>' if label else ""
    cls_suffix = f" {extra_class.strip()}" if extra_class.strip() else ""
    return (
        f'<figure class="visual-card e2e-gif{cls_suffix}">{tag}'
        f'<button type="button" class="vis-zoom-btn e2e-gif-open" aria-label="Watch large: {esc(alt)}">'
        f'<span class="visual-stage" style="--vis-ar: {aspect}">'
        f'<img src="{esc(gif["url"])}" loading="lazy" alt="{esc(alt)}"{dims}>'
        f"</span></button>"
        f'{mark_key_html(gif.get("key") or [])}'
        f'<figcaption class="visual-caption">{esc(alt)}</figcaption>'
        f"</figure>"
    )


def _keys_html(before: list[str], after: list[str]) -> str:
    """The words for numbered marks on two recordings, said once when both sides carry the same ones."""
    if before == after or not before:
        return mark_key_html(after)
    return compare_captions_html(mark_key_html(before), mark_key_html(after))


def _compare_gif_figure(gif: dict[str, Any] | None, alt: str) -> str:
    """One frame-synced side-by-side Before | After GIF with corner badges."""
    if not gif:
        return ""
    if not gif.get("url"):
        return (
            f'<div class="e2e-gif-wait" role="note">Synced comparison GIF appears after upload'
            f' <code>{esc(gif["name"])}</code></div>'
        )
    size = gif.get("size")
    dims = f' width="{size[0]}" height="{size[1]}"' if size else ""
    aspect = f"{size[0] / size[1]:.4f}" if size else "3.2000"
    return (
        f'<figure class="visual-card e2e-gif e2e-gif-compare" data-composite-compare="true">'
        f'<span class="e2e-gif-label" data-composite-tag="true">Before</span>'
        f'<span class="e2e-gif-label is-after" data-composite-tag="true">After</span>'
        f'<button type="button" class="vis-zoom-btn e2e-gif-open" aria-label="Watch large: {esc(alt)}">'
        f'<span class="visual-stage" style="--vis-ar: {aspect}">'
        f'<img src="{esc(gif["url"])}" loading="lazy" alt="{esc(alt)}"{dims}>'
        f"</span></button>"
        f'{_keys_html(gif.get("before_key") or [], gif.get("key") or [])}'
        f'<figcaption class="visual-caption">{esc(alt)}</figcaption>'
        f"</figure>"
    )


def _render_fallback_gif_compare(before_gif: dict[str, Any], after_gif: dict[str, Any], step_num: int, action: str) -> str:
    """When no ffmpeg composite exists, pair separate before/after GIFs inside a unified Slider/Split + Zoom card."""
    b_fig = _gif_figure(before_gif, f"Before, step {step_num}: {action}", "Before", extra_class="vis-cmp-pane is-before")
    a_fig = _gif_figure(after_gif, f"After, step {step_num}: {action}", "After", extra_class="vis-cmp-pane is-after")
    if not (before_gif.get("url") and after_gif.get("url")):
        return f'<div class="cmp-pair">{b_fig}{a_fig}</div>'
    size = after_gif.get("size") or before_gif.get("size")
    aspect = f"{size[0] / size[1]:.4f}" if size else "1.6000"
    head = (
        f'<div class="visual-head vis-compare-head">'
        f'<span class="vis-head-left"><span class="vis-role-badge vis-role-compare">Before vs after</span>'
        f'<span class="vis-badge">Step {step_num}</span></span>'
        f'<div class="visual-actions">'
        f'<div class="vis-cmp-modes" role="group" aria-label="Comparison layout">'
        f'<button type="button" class="vis-cmp-mode" data-set-mode="slider" aria-pressed="false">Slider</button>'
        f'<button type="button" class="vis-cmp-mode" data-set-mode="split" aria-pressed="true">Side by side</button>'
        f'</div>'
        f'<button type="button" class="vis-cmp-zoom" aria-label="Zoom before and after comparison">Zoom ⤢</button>'
        f'</div></div>'
    )
    controls = (
        '<span class="vis-cmp-tag is-before" aria-hidden="true">Before</span>'
        '<span class="vis-cmp-tag is-after" aria-hidden="true">After</span>'
        '<div class="vis-cmp-divider" aria-hidden="true"><span class="vis-cmp-knob">⇆</span></div>'
        '<input type="range" class="vis-cmp-range" min="0" max="100" value="50" step="1" '
        'aria-label="Compare before and after recordings" aria-valuetext="50% Before, 50% After">'
    )
    return (
        f'<div class="visual-card vis-compare-card e2e-cmp-card" data-compare-mode="split" '
        f'style="--cmp-pos: 50%; --vis-ar: {aspect}">'
        f'{head}<div class="vis-cmp-body"><div class="vis-compare">{b_fig}{a_fig}{controls}</div></div>'
        f'{compare_captions_html(mark_key_html(before_gif.get("key") or []), mark_key_html(after_gif.get("key") or []))}'
        f'</div>'
    )


def _io_html(st: dict[str, Any]) -> str:
    if not (st["request"] or st["response"]):
        return ""
    label = "Request and response" if st["request"] and st["response"] else ("Request" if st["request"] else "Response")
    body = "".join(
        f'<p class="e2e-io-label">{name}</p><pre class="e2e-pre"><code>{esc(text)}</code></pre>'
        for name, text in (("Request", st["request"]), ("Response", st["response"]))
        if text
    )
    return f'<details class="e2e-io"><summary>{label}</summary><div class="e2e-io-body">{body}</div></details>'


def _step_lines(st: dict[str, Any]) -> str:
    """Do / Where to look / Should see / Don't miss, in the reviewer's words."""
    lines = [f'<p class="e2e-action"><span class="e2e-k">Do</span>{_prose(st["action"])}</p>']
    if st.get("look_at"):
        lines.append(f'<p class="e2e-line"><span class="e2e-k">Where to look</span>{_prose(st["look_at"])}</p>')
    lines.append(f'<p class="e2e-line"><span class="e2e-k">Should see</span>{_prose(st["expected"])}</p>')
    if st.get("dont_miss"):
        lines.append(f'<p class="e2e-line e2e-miss"><span class="e2e-k">Don\'t miss</span>{_prose(st["dont_miss"])}</p>')
    return "".join(lines)


def _code_links(sc: dict[str, Any], step_files: list[tuple[str, str, set[str]]]) -> str:
    hits = [
        (sid, label)
        for sid, label, paths in step_files
        if any(path_covers(p, f) for f in sc["files"] for p in paths)
    ]
    if not hits:
        return ""
    links = "".join(
        f'<button type="button" class="inline-jump" data-goto-step="{esc(sid)}">{esc(label)}</button>'
        for sid, label in hits
    )
    return f'<p class="e2e-proves"><span class="e2e-k">Code</span>{links}</p>'


def _row_summary(sc: dict[str, Any], extra: str = "") -> str:
    n = len(sc["steps"])
    status = sc["status"]
    return (
        f'<summary class="e2e-row">'
        f'<span class="e2e-dot is-{status}" aria-hidden="true"></span>'
        f'<span class="e2e-row-title">{_prose(sc["title"])}</span>'
        f'<span class="e2e-row-meta">{KIND_LABELS[sc["kind"]]} · {n} step{"s" if n != 1 else ""}{extra}</span>'
        f'<span class="e2e-status is-{status}">{STATUS_LABELS[status]}</span>'
        f"</summary>"
    )


def _render_card(
    sc: dict[str, Any], html_id: str, step_files: list[tuple[str, str, set[str]]], is_open: bool
) -> str:
    """One check as an accordion row; inside, the steps on the left and one recording player."""
    status = sc["status"]
    note_html = ""
    if sc["note"]:
        note_label = "Why it was skipped" if status == "skipped" else "Note"
        note_html = f'<p class="e2e-note is-{status}"><strong>{note_label}:</strong> {_prose(sc["note"])}</p>'

    has_player = any(st["compare_gif"] or st["gif"] for st in sc["steps"])
    steps_html: list[str] = []
    figures: list[str] = []
    first_media = next((i for i, st in enumerate(sc["steps"], start=1) if (st["compare_gif"] or st["gif"])), 0)
    open_step = first_media or 1
    for n, st in enumerate(sc["steps"], start=1):
        # One step open at a time: the others shrink to their "Do" line.
        step_gif = st["compare_gif"] or st["gif"]
        pick = f' data-e2e-pick="{n}" role="button" tabindex="0" aria-expanded="{"true" if n == open_step else "false"}"'
        cam = '<span class="e2e-cam" aria-hidden="true">▶</span>' if step_gif else ""
        steps_html.append(
            f'<li class="e2e-step is-{st["status"]}{" has-gif" if step_gif else ""}"{pick}>'
            f'<span class="e2e-step-num" aria-hidden="true">{n}</span>'
            f'<div class="e2e-step-text">{_step_lines(st)}{_io_html(st)}</div>'
            f'<span class="e2e-step-side">{cam}<span class="e2e-status is-{st["status"]}">{STATUS_LABELS[st["status"]]}</span></span>'
            f"</li>"
        )
        if step_gif:
            alt = f"Step {n}: {st['action']}"
            fig = _compare_gif_figure(st["compare_gif"], f"Before vs after, {alt}") if st["compare_gif"] else _gif_figure(st["gif"], alt)
            cap = f'Step {n} of {len(sc["steps"])}' + (" · Before vs after (synced)" if st["compare_gif"] else "")
            figures.append(
                f'<div class="e2e-frame" data-e2e-frame="{n}"{"" if n == first_media else " hidden"}>'
                f'<p class="e2e-frame-cap">{cap}</p>'
                f"{fig}"
                f"</div>"
            )
    player = f'<div class="e2e-player">{"".join(figures)}</div>' if has_player else ""
    return render_template(
        "e2e/check.html",
        status=status,
        id=html_id,
        open=' open' if is_open else '',
        summary=_row_summary(sc),
        why=_prose(sc['why']),
        note=note_html,
        layout=' has-player' if has_player else '',
        steps=''.join(steps_html),
        player=player,
        links=_code_links(sc, step_files),
    )


def _unique_ids(model: dict[str, Any], prefix: str) -> list[str]:
    used: set[str] = set()
    out: list[str] = []
    for idx, sc in enumerate(model["scenarios"], start=1):
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", sc["id"]).strip("-") or str(idx)
        html_id = f"{prefix}-{slug}"
        while html_id in used:
            html_id = f"{html_id}-{idx}"
        used.add(html_id)
        out.append(html_id)
    return out


def render_section_body_html(model: dict[str, Any], step_files: list[tuple[str, str, set[str]]]) -> str:
    """Everything inside the section's card, between its eyebrow and its footer.

    `step_files` lists `(step_id, "Step N: title", {changed file paths})` for the board's steps,
    so each scenario can link the steps whose diff covers its `files`.
    """
    when = format_tested_at(model["tested_at"])
    meta = []
    if model["environment"]:
        meta.append(f'<span><span class="e2e-k">Where</span>{_prose(model["environment"])}</span>')
    meta.append(
        f'<span>Tested on commit <code>{esc(model["tested_sha"][:7])}</code>'
        f'{" plus uncommitted changes" if model.get("uncommitted_changes") else ""}'
        f'{" · " + esc(when) if when else ""}</span>'
    )
    stale_html = (
        f'<div class="callout e2e-stale" role="note"><strong>Heads up:</strong> {esc(stale_sentence(model))}</div>'
        if model["stale"]
        else ""
    )
    ids = _unique_ids(model, "e2e")
    cards = [_render_card(sc, html_id, step_files, i == 0) for i, (sc, html_id) in enumerate(zip(model["scenarios"], ids))]
    return render_template(
        "e2e/panel.html",
        title=SECTION_TITLE,
        summary=_prose(model['summary']),
        meta=''.join(meta),
        stale=stale_html,
        cards=''.join(cards),
    )


def render_compare_tab_html(model: dict[str, Any], panel_index: int) -> str:
    return (
        f'<button type="button" class="arc-tab arc-tab-e2e" data-panel-index="{panel_index}">'
        f'<span class="arc-ch-num" aria-hidden="true">⇆</span>'
        f'<span class="arc-tab-label">{COMPARE_TITLE}</span>'
        f'<span class="e2e-count is-skipped">{model["compare_pairs"]}</span>'
        f"</button>"
    )


def render_compare_body_html(model: dict[str, Any]) -> str:
    """Every compared step: the same recording on the base version and on this PR, side by side."""
    ids = _unique_ids(model, "cmp")
    cards: list[str] = []
    first = True
    for sc, html_id in zip(model["scenarios"], ids):
        if not sc["compare"]:
            continue
        rows: list[str] = []
        for n, st in enumerate(sc["steps"], start=1):
            if not (st["compare_gif"] or st["before_gif"] or st["before_note"]):
                continue
            if st["compare_gif"]:
                alt = f"Before vs after, step {n}: {st['action']}"
                media_html = '<div class="cmp-single">' + _compare_gif_figure(st["compare_gif"], alt) + "</div>"
            elif st["before_gif"] and st["gif"]:
                media_html = _render_fallback_gif_compare(st["before_gif"], st["gif"], n, st["action"])
            else:
                before = _gif_figure(st["before_gif"], f"Before, step {n}: {st['action']}", "Before") if st["before_gif"] else (
                    f'<div class="e2e-gif-wait is-note"><span class="e2e-gif-label">Before</span> {_prose(st["before_note"])}</div>'
                )
                after = _gif_figure(st["gif"], f"After, step {n}: {st['action']}", "After") or (
                    '<div class="e2e-gif-wait is-note"><span class="e2e-gif-label">After</span> No recording for this step.</div>'
                )
                media_html = f'<div class="cmp-pair">{before}{after}</div>'
            rows.append(
                f'<li class="cmp-step">'
                f'<div class="cmp-text"><span class="e2e-step-num" aria-hidden="true">{n}</span>'
                f'<div class="e2e-step-text">{_step_lines(st)}</div></div>'
                f'{media_html}'
                f"</li>"
            )
        if not rows:
            continue
        cards.append(
            f'<details class="e2e-card is-{sc["status"]}" id="{html_id}" name="cmp-checks"{" open" if first else ""}>'
            f"{_row_summary(sc, f' · {len(rows)} compared')}"
            f'<div class="e2e-body"><p class="e2e-why"><span class="e2e-k">Why it matters</span>{_prose(sc["why"])}</p>'
            f'<ol class="cmp-steps">{"".join(rows)}</ol></div>'
            f"</details>"
        )
        first = False
    return render_template(
        "e2e/compare.html",
        title=COMPARE_TITLE,
        cards=''.join(cards),
    )


def render_compare_eyebrow_text(model: dict[str, Any]) -> str:
    n = model["compare_pairs"]
    return f"Visible changes · {n} step{'s' if n != 1 else ''} compared"


def render_eyebrow_text(model: dict[str, Any]) -> str:
    return f"End-to-end checks · {_passed_phrase(model).capitalize()}"


def render_script(panel_index: int, title: str = SECTION_TITLE) -> str:
    """Keep "next" buttons that lead here named after the section; the board's filter relabels them as steps."""
    return (
        f'<script data-panel-index="{int(panel_index)}" data-next-label="{esc(title)} →">'
        + read_asset("navigation/next-label.js") + "</script>"
    )


def _md(value: Any) -> str:
    """One line of untrusted text, safe inside a Markdown table cell."""
    text = " ".join(str(value or "").split())
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", r"\|")


def render_markdown(model: dict[str, Any]) -> list[str]:
    when = format_tested_at(model["tested_at"])
    commit = f"Tested on commit `{model['tested_sha'][:7]}`"
    if model.get("uncommitted_changes"):
        commit += " plus uncommitted changes"
    commit += f" · {_md(when)}" if when else ""
    if model["environment"]:
        commit += f" · {_md(model['environment'])}"
    counts = model["counts"]
    tally = [_passed_phrase(model).capitalize()]
    if counts["skipped"]:
        tally.append(f"{counts['skipped']} skipped")
    lines = [f"## {SECTION_TITLE}", "", _md(model["summary"]), "", f"{commit}. **{', '.join(tally)}.**", ""]
    if model["stale"]:
        lines += [f"> **Heads up:** {stale_sentence(model)}", ""]
    lines += ["| Scenario | How | Result |", "| :--- | :--- | :--- |"]
    for sc in model["scenarios"]:
        result = STATUS_LABELS[sc["status"]] + (f": {_md(sc['note'])}" if sc["note"] else "")
        gifs = []
        for n, st in enumerate(sc["steps"], start=1):
            active = st["compare_gif"] or st["gif"]
            if active and str(active.get("url") or "").startswith("https://"):
                gifs.append(f"[step {n}]({active['url']})")
        if gifs:
            result += f" (GIFs: {', '.join(gifs)})"
        lines.append(f"| {_md(sc['title'])} | {KIND_LABELS[sc['kind']]} | {result} |")
    lines.append("")
    if model.get("compare_pairs"):
        lines += [f"{COMPARE_TITLE}: {model['compare_pairs']} step(s) recorded before and after this PR (see the board).", ""]
    return lines


E2E_CSS = read_asset("e2e/e2e.css")


def render_player_script() -> str:
    """Open one step at a time (the others shrink to one line) and show its recording; one open check at a time."""
    return "<script>" + read_asset("e2e/player.js") + "</script>"
