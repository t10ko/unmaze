"""Render annotated screenshots, before/after pairs and slider galleries."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from unmaze.board.assets import render_template
from unmaze.board.concepts.prose import fmt_prose
from unmaze.images import resolve_visual_asset
from unmaze.markup import esc, safe_http_url
from unmaze.plan.concepts import strip_concept_markup
from unmaze.plan.schema import VALID_VISUAL_ROLES
from unmaze.plan.visuals import MAX_OVERVIEW_VISUALS


# Inside a step, 3+ standalone screenshots render as a gallery; Overview uses 2+ via gallery_min=2.
GALLERY_MIN_VISUALS = 3
OVERVIEW_GALLERY_MIN_VISUALS = 2


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _render_svg_label_pill(cx: float, cy: float, text: str, vh: float) -> str:
    clean = text.strip()
    if not clean:
        return ""
    est_w = max(48.0, len(clean) * 7.6 + 20.0)
    pill_h = 24.0
    half_w = est_w / 2.0
    clamped_cx = _clamp(cx, half_w + 6.0, 1000.0 - half_w - 6.0)
    clamped_cy = _clamp(cy, pill_h / 2.0 + 6.0, vh - pill_h / 2.0 - 6.0)
    return (
        f'<g class="ann-label">'
        f'<rect x="{clamped_cx - half_w:.1f}" y="{clamped_cy - pill_h / 2.0:.1f}" '
        f'width="{est_w:.1f}" height="{pill_h:.1f}" rx="6" fill="#e11d48" stroke="#ffffff" stroke-width="2"/>'
        f'<text x="{clamped_cx:.1f}" y="{clamped_cy + 4.5:.1f}" text-anchor="middle" '
        f'fill="#ffffff" font-size="13" font-weight="700" '
        f'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Roboto, sans-serif">{esc(clean)}</text>'
        f"</g>"
    )


def render_annotations_svg(annotations: list[dict[str, Any]], width: int, height: int) -> str:
    if not annotations:
        return ""
    vh = max(120.0, round(1000.0 * float(height) / max(1.0, float(width)), 2))
    shapes: list[str] = []
    labels: list[str] = []

    for ann in annotations:
        kind = str(ann.get("kind") or "circle").lower()
        label = str(ann.get("label") or "").strip()

        if kind == "circle":
            cx = float(ann.get("x", 50.0)) * 10.0
            cy = float(ann.get("y", 50.0)) * vh / 100.0
            if "rx" in ann or "ry" in ann:
                rx = max(12.0, float(ann.get("rx", ann.get("r", 7.0))) * 10.0)
                ry = max(12.0, float(ann.get("ry", ann.get("r", 7.0))) * vh / 100.0)
            else:
                r = max(14.0, float(ann.get("r", 6.5)) * 10.0)
                rx, ry = r, r
            shapes.append(
                f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
                f'fill="rgba(225, 29, 72, 0.08)" stroke="#ffffff" stroke-width="7.5"/>'
                f'<ellipse cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
                f'fill="none" stroke="#e11d48" stroke-width="4"/>'
            )
            if label:
                lbl_y = cy - ry - 18.0 if cy - ry > 34.0 else cy + ry + 18.0
                labels.append(_render_svg_label_pill(cx, lbl_y, label, vh))

        elif kind == "box":
            x = float(ann.get("x", 10.0)) * 10.0
            y = float(ann.get("y", 10.0)) * vh / 100.0
            w = max(20.0, float(ann.get("w", 25.0)) * 10.0)
            h = max(18.0, float(ann.get("h", 15.0)) * vh / 100.0)
            shapes.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" '
                f'fill="rgba(225, 29, 72, 0.06)" stroke="#ffffff" stroke-width="7.5"/>'
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" '
                f'fill="none" stroke="#e11d48" stroke-width="4"/>'
            )
            if label:
                lbl_y = y - 16.0 if y > 32.0 else y + h + 18.0
                labels.append(_render_svg_label_pill(x + w / 2.0, lbl_y, label, vh))

        elif kind == "arrow":
            x1 = float(ann.get("from_x", 25.0)) * 10.0
            y1 = float(ann.get("from_y", 25.0)) * vh / 100.0
            x2 = float(ann.get("to_x", 50.0)) * 10.0
            y2 = float(ann.get("to_y", 50.0)) * vh / 100.0
            dx, dy = x2 - x1, y2 - y1
            dist = math.hypot(dx, dy)
            if dist < 4.0:
                continue
            ux, uy = dx / dist, dy / dist
            px, py = -uy, ux
            head_len = min(22.0, max(13.0, dist * 0.28))
            head_w = head_len * 0.54
            bx, by = x2 - ux * head_len, y2 - uy * head_len
            pts = (
                f"{x2:.1f},{y2:.1f} "
                f"{bx + px * head_w:.1f},{by + py * head_w:.1f} "
                f"{bx - px * head_w:.1f},{by - py * head_w:.1f}"
            )
            shapes.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{bx:.1f}" y2="{by:.1f}" '
                f'stroke="#ffffff" stroke-width="8" stroke-linecap="round"/>'
                f'<polygon points="{pts}" fill="#ffffff" stroke="#ffffff" stroke-width="5" stroke-linejoin="round"/>'
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{bx:.1f}" y2="{by:.1f}" '
                f'stroke="#e11d48" stroke-width="4.2" stroke-linecap="round"/>'
                f'<polygon points="{pts}" fill="#e11d48"/>'
            )
            if label:
                labels.append(_render_svg_label_pill(x1 - ux * 14.0, y1 - uy * 16.0, label, vh))

    return (
        f'<svg class="visual-overlay" viewBox="0 0 1000 {vh}" aria-hidden="true">'
        f'{"".join(shapes)}{"".join(labels)}</svg>'
    )


def _visual_src_key(vis: dict[str, Any]) -> str:
    raw = str(vis.get("src") or "").strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://", "data:")):
        return raw
    return Path(raw).name.lower()


def _visual_tab_label(vis: dict[str, Any], position: int) -> str:
    for key in ("label", "title"):
        explicit = str(vis.get(key) or "").strip()
        if explicit:
            return strip_concept_markup(explicit)
    for ann in vis.get("annotations") or []:
        if isinstance(ann, dict) and str(ann.get("label") or "").strip():
            return str(ann["label"]).strip()
    src_lbl = str(vis.get("source_label") or "").strip()
    if src_lbl:
        return src_lbl
    return f"Screen {position}"


def _pair_tab_label(before_vis: dict[str, Any], after_vis: dict[str, Any], title: str = "") -> str:
    after_lbl = str(after_vis.get("label") or "").strip()
    if after_lbl and after_lbl.lower() not in {"after", "before", "after this pr"}:
        return strip_concept_markup(after_lbl)
    if title.strip():
        return strip_concept_markup(title.strip())
    return "Before vs after"


def _render_step_jump_html(step_id: str | None, step_titles: dict[str, str] | None) -> str:
    if not step_id or not step_titles or step_id not in step_titles:
        return ""
    full_label = step_titles[step_id]
    short_match = re.match(r"^(Step\s+\d+)\b", full_label)
    short_label = f"See {short_match.group(1)} →" if short_match else f"{full_label} →"
    return (
        f'<button type="button" class="vis-step-jump" data-goto-step="{esc(step_id)}" '
        f'title="{esc(full_label)}" aria-label="Jump to {esc(full_label)}">{esc(short_label)}</button>'
    )


def _render_visual_card_html(
    vis: dict[str, Any],
    *,
    search_dirs: list[Path],
    concept_lookup: dict[str, str],
    eager: bool,
    extra_attrs: str = "",
    extra_class: str = "",
    step_titles: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Render one screenshot card. Returns `(html, kind)` with kind `figure`, `figma`, or `skip`."""
    title = str(vis.get("title") or "").strip()
    caption = str(vis.get("caption") or "").strip()
    figma_url = safe_http_url(vis.get("figma_url"))
    source_label = str(vis.get("source_label") or ("Figma Reference" if figma_url else "UI Reference")).strip()
    annotations = [a for a in (vis.get("annotations") or []) if isinstance(a, dict)]
    role = str(vis.get("role") or "").strip().lower()
    role_badge = (
        f'<span class="vis-role-badge vis-role-{esc(role)}">{esc(role.capitalize())}</span>'
        if role in VALID_VISUAL_ROLES
        else ""
    )
    step_id = str(vis.get("step_id") or vis.get("_step_id") or "").strip() or None
    step_link_html = _render_step_jump_html(step_id, step_titles)

    resolved_src, w, h = resolve_visual_asset(vis, search_dirs=search_dirs)
    figma_link_html = (
        f'<a class="vis-ext-link" href="{esc(figma_url)}" target="_blank" rel="noopener noreferrer" '
        f'aria-label="Open in Figma: {esc(source_label)}">'
        f'Open in Figma <span aria-hidden="true">↗</span></a>'
        if figma_url
        else ""
    )

    if not resolved_src:
        if figma_url:
            return (
                f'<div class="figma-only-card">'
                f'<div><span class="vis-badge">{esc(source_label)}</span> '
                f'<span>{fmt_prose(caption or "Design specification for this step", concept_lookup)}</span></div>'
                f'<div class="visual-actions">{step_link_html}{figma_link_html}</div></div>',
                "figma",
            )
        return "", "skip"

    ann_labels = [str(a.get("label")).strip() for a in annotations if a.get("label")]
    if ann_labels:
        alt_text = f"{source_label} — red marks on: {', '.join(ann_labels)}"
    elif caption:
        alt_text = source_label
    else:
        alt_text = f"{source_label} screenshot"

    overlay_svg = render_annotations_svg(annotations, w, h)
    is_remote = resolved_src.startswith(("http://", "https://"))
    loading_attr = (
        ' fetchpriority="high"'
        if (is_remote and eager)
        else (' loading="lazy"' if is_remote else "")
    )
    aspect = max(0.1, float(w) / max(1.0, float(h)))

    if title and caption:
        cap_html = (
            f'<figcaption class="visual-caption">'
            f'<strong class="vis-caption-title">{fmt_prose(title, concept_lookup)}</strong> — '
            f'{fmt_prose(caption, concept_lookup)}</figcaption>'
        )
    elif title:
        cap_html = f'<figcaption class="visual-caption"><strong class="vis-caption-title">{fmt_prose(title, concept_lookup)}</strong></figcaption>'
    elif caption:
        cap_html = f'<figcaption class="visual-caption">{fmt_prose(caption, concept_lookup)}</figcaption>'
    else:
        cap_html = ""

    cls_suffix = f" {extra_class.strip()}" if extra_class.strip() else ""
    return (
        render_template(
            "visuals/figure.html",
            extra_class=cls_suffix,
            attributes=extra_attrs,
            role=role_badge,
            source=esc(source_label),
            step_link=step_link_html,
            figma=figma_link_html,
            aspect=f"{aspect:.4f}",
            src=esc(resolved_src),
            alt=esc(alt_text),
            width=w,
            height=h,
            loading=loading_attr,
            annotations=overlay_svg,
            caption=cap_html,
        ),
        "figure",
    )


def _render_gallery_html(
    slides_data: list[dict[str, Any]],
    *,
    safe_block: str,
    gallery_label: str,
) -> str:
    total = len(slides_data)
    tabs: list[str] = []
    slides: list[str] = []
    for idx, item in enumerate(slides_data):
        slide_id = f"gal-{safe_block}-{idx}"
        label = item["label"]
        is_compare = bool(item.get("is_compare"))
        selected = idx == 0
        slides.append(
            f'<div class="vis-gallery-slide" id="{slide_id}" data-slide-index="{idx}"{"" if selected else " hidden"} '
            f'data-slide-label="{esc(label)}" role="group" aria-roledescription="slide" '
            f'aria-label="{idx + 1} of {total}">{item["html"]}</div>'
        )
        pair_badge = '<span class="vis-thumb-pair" aria-hidden="true">⇆</span>' if is_compare else ""
        tabs.append(
            f'<button type="button" class="vis-gallery-tab" id="{slide_id}-tab" '
            f'data-gallery-index="{idx}" aria-current="{"true" if selected else "false"}" '
            f'aria-label="Slide {idx + 1} of {total}: {esc(label)}">'
            f'<span class="vis-thumb-wrap"><img class="vis-thumb" alt="" data-thumb-for="{slide_id}">{pair_badge}</span>'
            f'<span class="vis-tab-label"><span class="vis-tab-num">{idx + 1}</span>'
            f'<span class="vis-tab-text">{esc(label)}</span></span>'
            f"</button>"
        )
    return (
        f'<section class="vis-gallery" id="gal-{safe_block}" data-gallery-id="{safe_block}" '
        f'data-active="0" aria-roledescription="carousel" aria-label="{esc(gallery_label)}">'
        f'<div class="vis-gallery-bar">'
        f'<div class="vis-gallery-nav">'
        f'<button type="button" class="vis-gallery-step" data-gallery-step="-1" aria-label="Previous slide">‹</button>'
        f'<span class="vis-gallery-count">1 / {total}</span>'
        f'<button type="button" class="vis-gallery-step" data-gallery-step="1" aria-label="Next slide">›</button>'
        f"</div>"
        f'<nav class="vis-gallery-tabs" aria-label="Choose a slide">{"".join(tabs)}</nav>'
        f"</div>"
        f'<div class="vis-gallery-track" role="group" aria-label="Slides">{"".join(slides)}</div>'
        f'<p class="visually-hidden vis-gallery-status" role="status" aria-live="polite"></p>'
        f"</section>"
    )


def _render_compare_pair_html(
    before_vis: dict[str, Any],
    after_vis: dict[str, Any],
    *,
    search_dirs: list[Path],
    concept_lookup: dict[str, str],
    eager: bool,
    step_id: str | None = None,
    step_titles: dict[str, str] | None = None,
    default_title: str = "",
    wrap_slide: bool = False,
) -> str:
    """Render a Before + After pair as ONE unified interactive compare card (wipe slider + split toggle + zoom-both)."""
    b_html, b_kind = _render_visual_card_html(
        before_vis,
        search_dirs=search_dirs,
        concept_lookup=concept_lookup,
        eager=eager,
        extra_class="vis-cmp-pane is-before",
    )
    a_html, a_kind = _render_visual_card_html(
        after_vis,
        search_dirs=search_dirs,
        concept_lookup=concept_lookup,
        eager=eager,
        extra_class="vis-cmp-pane is-after",
    )
    if not (b_html or a_html):
        return ""
    # If only one side resolved as a figure, keep simple rendering.
    if b_kind != "figure" or a_kind != "figure":
        body = f'<div class="vis-compare">{b_html}{a_html}</div>'
        return f'<div class="vis-compare-slide">{body}</div>' if wrap_slide else body

    _, bw, bh = resolve_visual_asset(before_vis, search_dirs=search_dirs)
    _, aw, ah = resolve_visual_asset(after_vis, search_dirs=search_dirs)
    b_ar = max(0.1, float(bw) / max(1.0, float(bh)))
    a_ar = max(0.1, float(aw) / max(1.0, float(ah)))
    # Default to the full-width wipe slider when dimensions match closely; split when crops differ heavily.
    mode = "slider" if (max(b_ar, a_ar) / min(b_ar, a_ar)) <= 1.25 else "split"

    sid = str(after_vis.get("step_id") or before_vis.get("step_id") or step_id or "").strip() or None
    step_link = _render_step_jump_html(sid, step_titles)
    slide_title = str(after_vis.get("title") or before_vis.get("title") or default_title or "Before vs after").strip()
    compare_head = (
        f'<div class="visual-head vis-compare-head">'
        f'<span class="vis-head-left"><span class="vis-role-badge vis-role-compare">Before vs after</span>'
        f'<span class="vis-badge">{esc(slide_title)}</span></span>'
        f'<div class="visual-actions">'
        f'<div class="vis-cmp-modes" role="group" aria-label="Comparison layout">'
        f'<button type="button" class="vis-cmp-mode" data-set-mode="slider" aria-pressed="{"true" if mode == "slider" else "false"}">Slider</button>'
        f'<button type="button" class="vis-cmp-mode" data-set-mode="split" aria-pressed="{"true" if mode == "split" else "false"}">Side by side</button>'
        f'</div>'
        f'<button type="button" class="vis-cmp-zoom" aria-label="Zoom before and after comparison">Zoom ⤢</button>'
        f'{step_link}</div></div>'
    )

    b_cap = str(before_vis.get("caption") or "").strip()
    a_cap = str(after_vis.get("caption") or "").strip()
    cap_rows: list[str] = []
    if b_cap:
        cap_rows.append(
            f'<p class="vis-cmp-cap"><span class="vis-role-badge vis-role-before">Before</span>'
            f'<span>{fmt_prose(b_cap, concept_lookup)}</span></p>'
        )
    if a_cap:
        cap_rows.append(
            f'<p class="vis-cmp-cap"><span class="vis-role-badge vis-role-after">After</span>'
            f'<span>{fmt_prose(a_cap, concept_lookup)}</span></p>'
        )
    captions_html = f'<div class="vis-cmp-captions">{"".join(cap_rows)}</div>' if cap_rows else ""

    stage_controls = (
        '<span class="vis-cmp-tag is-before" aria-hidden="true">Before</span>'
        '<span class="vis-cmp-tag is-after" aria-hidden="true">After</span>'
        '<div class="vis-cmp-divider" aria-hidden="true"><span class="vis-cmp-knob">⇆</span></div>'
        '<input type="range" class="vis-cmp-range" min="0" max="100" value="50" step="1" '
        'aria-label="Compare before and after" aria-valuetext="50% Before, 50% After">'
    )
    card_html = (
        f'<div class="visual-card vis-compare-card" data-compare-mode="{mode}" '
        f'style="--cmp-pos: 50%; --vis-ar: {a_ar:.4f}">'
        f'{compare_head}'
        f'<div class="vis-cmp-body"><div class="vis-compare">{b_html}{a_html}{stage_controls}</div></div>'
        f'{captions_html}'
        f'</div>'
    )
    return f'<div class="vis-compare-slide">{card_html}</div>' if wrap_slide else card_html


def render_visuals_block_html(
    visuals: list[dict[str, Any]] | None,
    *,
    search_dirs: list[Path],
    concept_lookup: dict[str, str],
    eager: bool = False,
    block_id: str = "vis",
    gallery_min: int = GALLERY_MIN_VISUALS,
    group_pairs_in_gallery: bool = False,
    step_titles: dict[str, str] | None = None,
    gallery_label: str = "Screenshots",
) -> str:
    """Render a visuals block, grouping smartly.

    - A `before` + `after` pair renders as one unified interactive compare card (wipe slider +
      side-by-side toggle + zoom-both modal).
    - By default (steps), 3+ remaining screenshots render as a horizontal slider gallery.
    - When `group_pairs_in_gallery=True` (Overview), `before` + `after` pairs become a single
      comparison slide inside the slider whenever 2+ slides exist.
    """
    if not visuals:
        return ""
    items = [v for v in visuals if isinstance(v, dict)]
    before_vis = next((v for v in items if str(v.get("role") or "").lower() == "before"), None)
    after_vis = next((v for v in items if str(v.get("role") or "").lower() == "after"), None)
    pair = [before_vis, after_vis] if (before_vis is not None and after_vis is not None) else []
    rest = [v for v in items if not any(v is p for p in pair)]
    safe_block = re.sub(r"[^a-zA-Z0-9_-]+", "-", block_id).strip("-") or "vis"

    if group_pairs_in_gallery:
        slides_data: list[dict[str, Any]] = []
        extras: list[str] = []
        if pair:
            cmp_html = _render_compare_pair_html(
                pair[0],
                pair[1],
                search_dirs=search_dirs,
                concept_lookup=concept_lookup,
                eager=eager,
                step_titles=step_titles,
                wrap_slide=True,
            )
            if cmp_html:
                slide_title = str(pair[1].get("title") or pair[0].get("title") or "Before vs after").strip()
                slides_data.append({
                    "label": _pair_tab_label(pair[0], pair[1], slide_title),
                    "html": cmp_html,
                    "is_compare": True,
                })
        for vis in rest:
            html_card, kind = _render_visual_card_html(
                vis, search_dirs=search_dirs, concept_lookup=concept_lookup,
                eager=eager and not slides_data, step_titles=step_titles,
            )
            if kind == "figure":
                slides_data.append({"label": _visual_tab_label(vis, len(slides_data) + 1), "html": html_card})
            elif html_card:
                extras.append(html_card)

        parts: list[str] = []
        if len(slides_data) >= gallery_min:
            parts.append(_render_gallery_html(slides_data, safe_block=safe_block, gallery_label=gallery_label))
        else:
            extras = [item["html"] for item in slides_data] + extras
        if extras:
            parts.append(f'<div class="visuals-stack">{"".join(extras)}</div>')
        return f'<div class="visuals-block">{"".join(parts)}</div>' if parts else ""

    parts = []
    if pair:
        cmp_html = _render_compare_pair_html(
            pair[0],
            pair[1],
            search_dirs=search_dirs,
            concept_lookup=concept_lookup,
            eager=eager,
            step_titles=step_titles,
            wrap_slide=False,
        )
        if cmp_html:
            parts.append(cmp_html)

    figures: list[dict[str, Any]] = []
    extras = []
    for vis in rest:
        html_card, kind = _render_visual_card_html(
            vis, search_dirs=search_dirs, concept_lookup=concept_lookup,
            eager=eager and not figures, step_titles=step_titles,
        )
        if kind == "figure":
            figures.append({"label": _visual_tab_label(vis, len(figures) + 1), "html": html_card})
        elif html_card:
            extras.append(html_card)

    if len(figures) >= gallery_min:
        parts.append(_render_gallery_html(figures, safe_block=safe_block, gallery_label=gallery_label))
    else:
        extras = [item["html"] for item in figures] + extras

    if extras:
        parts.append(f'<div class="visuals-stack">{"".join(extras)}</div>')
    return f'<div class="visuals-block">{"".join(parts)}</div>' if parts else ""


def render_overview_visuals_html(
    plan: dict[str, Any],
    *,
    search_dirs: list[Path],
    concept_lookup: dict[str, str],
    step_titles: dict[str, str],
) -> str:
    """Build the Overview visual tour: authored overview shots plus distinct step visuals (up to 8 slides)."""
    overview = plan.get("overview") or {}
    raw_ov = [v for v in (overview.get("visuals") or []) if isinstance(v, dict)]
    seen_srcs: set[str] = set()
    slides: list[dict[str, Any]] = []
    extras: list[str] = []

    def append_group(items: list[dict[str, Any]], default_step_id: str | None, default_title: str = "") -> None:
        if len(slides) >= MAX_OVERVIEW_VISUALS or not items:
            return
        before_vis = next((v for v in items if str(v.get("role") or "").lower() == "before" and v.get("src")), None)
        after_vis = next((v for v in items if str(v.get("role") or "").lower() == "after" and v.get("src")), None)
        pair_items: list[dict[str, Any]] = []
        if before_vis is not None and after_vis is not None:
            pair_items = [before_vis, after_vis]
            b_key, a_key = _visual_src_key(before_vis), _visual_src_key(after_vis)
            if (b_key and b_key not in seen_srcs) or (a_key and a_key not in seen_srcs):
                if b_key:
                    seen_srcs.add(b_key)
                if a_key:
                    seen_srcs.add(a_key)
                cmp_html = _render_compare_pair_html(
                    before_vis,
                    after_vis,
                    search_dirs=search_dirs,
                    concept_lookup=concept_lookup,
                    eager=not slides,
                    step_id=default_step_id,
                    step_titles=step_titles,
                    default_title=default_title,
                    wrap_slide=True,
                )
                if cmp_html:
                    slides.append({
                        "label": _pair_tab_label(before_vis, after_vis, default_title),
                        "html": cmp_html,
                        "is_compare": True,
                    })

        for vis in items:
            if len(slides) >= MAX_OVERVIEW_VISUALS:
                break
            if any(vis is p for p in pair_items):
                continue
            key = _visual_src_key(vis)
            if key and key in seen_srcs:
                continue
            vis_copy = dict(vis)
            if default_step_id and not vis_copy.get("step_id"):
                vis_copy["step_id"] = default_step_id
            html_card, kind = _render_visual_card_html(
                vis_copy,
                search_dirs=search_dirs,
                concept_lookup=concept_lookup,
                eager=not slides,
                step_titles=step_titles,
            )
            if kind == "figure":
                if key:
                    seen_srcs.add(key)
                slides.append({"label": _visual_tab_label(vis_copy, len(slides) + 1), "html": html_card})
            elif html_card and default_step_id is None:
                extras.append(html_card)

    append_group(raw_ov, default_step_id=None)
    for st in plan.get("steps") or []:
        if len(slides) >= MAX_OVERVIEW_VISUALS:
            break
        st_visuals = [v for v in (st.get("visuals") or []) if isinstance(v, dict)]
        if st_visuals:
            append_group(st_visuals, default_step_id=st["id"], default_title=strip_concept_markup(st.get("title") or ""))

    parts: list[str] = []
    if len(slides) >= OVERVIEW_GALLERY_MIN_VISUALS:
        parts.append(
            f'<div class="overview-tour">'
            f'<h3 class="block-heading overview-tour-heading">Visual tour of changes '
            f'<span class="overview-tour-sub">({len(slides)} views — click tabs, arrows, or swipe)</span></h3>'
            + _render_gallery_html(slides, safe_block="overview", gallery_label="Visual tour of changes")
            + "</div>"
        )
    else:
        extras = [item["html"] for item in slides] + extras

    if extras:
        parts.append(f'<div class="visuals-stack">{"".join(extras)}</div>')
    return f'<div class="visuals-block">{"".join(parts)}</div>' if parts else ""
