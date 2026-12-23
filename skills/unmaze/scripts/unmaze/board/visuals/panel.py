"""Render annotated screenshots, before/after pairs and slider galleries."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from unmaze.board.assets import render_template
from unmaze.board.concepts.prose import fmt_prose
from unmaze.images import resolve_visual_asset
from unmaze.markup import esc, safe_http_url
from unmaze.marks import lay_out_marks, mark_key_html
from unmaze.pixels import load_canvas
from unmaze.plan.concepts import strip_concept_markup
from unmaze.plan.schema import VALID_VISUAL_ROLES
from unmaze.plan.visuals import MAX_OVERVIEW_VISUALS


# Inside a step, 3+ standalone screenshots render as a gallery; Overview uses 2+ via gallery_min=2.
GALLERY_MIN_VISUALS = 3
OVERVIEW_GALLERY_MIN_VISUALS = 2


def render_annotations_svg(annotations: list[dict[str, Any]], width: int, height: int) -> str:
    """The overlay alone, for a picture whose pixels aren't at hand."""
    return lay_out_marks(annotations, width, height, None).svg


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

    marks = lay_out_marks(annotations, w, h, load_canvas(resolved_src))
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
            annotations=marks.svg,
            mark_key=mark_key_html(marks.key),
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


def compare_captions_html(before: str, after: str) -> str:
    """What each side of a compare card shows, for the slider, which hides each side's own caption."""
    rows = "".join(
        f'<div class="vis-cmp-cap"><span class="vis-role-badge vis-role-{role}">{role.capitalize()}</span>'
        f'<div class="vis-cmp-cap-body">{body}</div></div>'
        for role, body in (("before", before), ("after", after))
        if body
    )
    return f'<div class="vis-cmp-captions">{rows}</div>' if rows else ""


# Two pictures up to this wide can still be read next to each other; wider ones start one at a time.
SPLIT_MAX_WIDTH = 1000
MAX_SLIDER_ASPECT_GAP = 1.25
COMPARE_MODES = (("slider", "Slider"), ("split", "Side by side"), ("before", "Before"), ("after", "After"))


def compare_mode(before_size: tuple[int, int], after_size: tuple[int, int], *, in_sync: bool = True) -> str:
    """The layout a compare card opens in: the largest one that still makes sense for these two pictures.

    The slider needs matching shapes, and recordings that play in step.
    """
    b_ar, a_ar = (w / max(1, h) for w, h in (before_size, after_size))
    if in_sync and max(b_ar, a_ar) / max(0.01, min(b_ar, a_ar)) <= MAX_SLIDER_ASPECT_GAP:
        return "slider"
    return "split" if max(before_size[0], after_size[0]) <= SPLIT_MAX_WIDTH else "after"


def compare_card_html(
    before: str,
    after: str,
    *,
    title: str,
    zoom_title: str,
    size: tuple[int, int],
    mode: str,
    captions: str = "",
    step_link: str = "",
    extra_class: str = "",
) -> str:
    """Two pictures in one card: a slider, side by side, or either one alone, with a zoom view that has the same choices."""
    buttons = "".join(
        f'<button type="button" class="vis-cmp-mode" data-set-mode="{key}" '
        f'aria-pressed="{"true" if key == mode else "false"}">{label}</button>'
        for key, label in COMPARE_MODES
    )
    width, height = size
    cls_suffix = f" {extra_class.strip()}" if extra_class.strip() else ""
    return (
        f'<div class="visual-card vis-compare-card{cls_suffix}" data-compare-mode="{mode}" '
        f'data-zoom-title="{esc(zoom_title)}" '
        f'style="--cmp-pos: 50%; --vis-ar: {max(0.1, width / max(1, height)):.4f}; --vis-w: {width}">'
        f'<div class="visual-head vis-compare-head">'
        f'<span class="vis-head-left"><span class="vis-role-badge vis-role-compare">Before vs after</span>'
        f'<span class="vis-badge">{esc(title)}</span></span>'
        f'<div class="visual-actions">'
        f'<div class="vis-cmp-modes" role="group" aria-label="Comparison layout">{buttons}</div>'
        f'<button type="button" class="vis-cmp-zoom" aria-label="Zoom before and after comparison">Zoom ⤢</button>'
        f'{step_link}</div></div>'
        f'<div class="vis-cmp-body"><div class="vis-compare">{before}{after}'
        f'<span class="vis-cmp-tag is-before" aria-hidden="true">Before</span>'
        f'<span class="vis-cmp-tag is-after" aria-hidden="true">After</span>'
        f'<div class="vis-cmp-divider" aria-hidden="true"><span class="vis-cmp-knob">⇆</span></div>'
        f'<input type="range" class="vis-cmp-range" min="0" max="100" value="50" step="1" '
        f'aria-label="Compare before and after" aria-valuetext="50% Before, 50% After">'
        f'</div></div>{captions}</div>'
    )


def _visual_mark_key(vis: dict[str, Any], search_dirs: list[Path]) -> str:
    src, w, h = resolve_visual_asset(vis, search_dirs=search_dirs)
    annotations = [a for a in (vis.get("annotations") or []) if isinstance(a, dict)]
    return mark_key_html(lay_out_marks(annotations, w, h, load_canvas(src)).key)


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
    """Render a Before + After pair as ONE unified interactive compare card (slider, side by side, or one side alone)."""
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
    sid = str(after_vis.get("step_id") or before_vis.get("step_id") or step_id or "").strip() or None
    step_link = _render_step_jump_html(sid, step_titles)
    slide_title = str(after_vis.get("title") or before_vis.get("title") or default_title or "Before vs after").strip()
    captions = []
    for vis in (before_vis, after_vis):
        text = str(vis.get("caption") or "").strip()
        captions.append((f"<span>{fmt_prose(text, concept_lookup)}</span>" if text else "") + _visual_mark_key(vis, search_dirs))
    captions_html = compare_captions_html(*captions)

    card_html = compare_card_html(
        b_html,
        a_html,
        title=slide_title,
        zoom_title=slide_title,
        size=(aw, ah),
        mode=compare_mode((bw, bh), (aw, ah)),
        captions=captions_html,
        step_link=step_link,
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

    - A `before` + `after` pair renders as one unified interactive compare card (slider, side by
      side, or one side alone, also in the zoom view).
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
