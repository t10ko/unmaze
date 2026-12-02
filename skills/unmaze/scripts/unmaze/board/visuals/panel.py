"""Render annotated screenshots, pairs and galleries."""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from unmaze.board.assets import render_template
from unmaze.board.concepts.prose import fmt_prose
from unmaze.images import resolve_visual_asset
from unmaze.markup import esc, safe_http_url
from unmaze.plan.schema import VALID_VISUAL_ROLES


# Any visuals block with this many screenshots (outside a before/after pair) renders as a gallery.
GALLERY_MIN_VISUALS = 3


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


def _visual_tab_label(vis: dict[str, Any], position: int) -> str:
    explicit = str(vis.get("label") or "").strip()
    if explicit:
        return explicit
    for ann in vis.get("annotations") or []:
        if isinstance(ann, dict) and str(ann.get("label") or "").strip():
            return str(ann["label"]).strip()
    return f"Screen {position}"


def _render_visual_card_html(
    vis: dict[str, Any],
    *,
    search_dirs: list[Path],
    concept_lookup: dict[str, str],
    eager: bool,
    extra_attrs: str = "",
) -> tuple[str, str]:
    """Render one screenshot card. Returns `(html, kind)` with kind `figure`, `figma`, or `skip`."""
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
                f"{figma_link_html}</div>",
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

    return (
        render_template(
            "visuals/figure.html",
            attributes=extra_attrs,
            role=role_badge,
            source=esc(source_label),
            figma=figma_link_html,
            aspect=f"{aspect:.4f}",
            src=esc(resolved_src),
            alt=esc(alt_text),
            width=w,
            height=h,
            loading=loading_attr,
            annotations=overlay_svg,
            caption=f'<figcaption class="visual-caption">{fmt_prose(caption, concept_lookup)}</figcaption>' if caption else '',
        ),
        "figure",
    )


def render_visuals_block_html(
    visuals: list[dict[str, Any]] | None,
    *,
    search_dirs: list[Path],
    concept_lookup: dict[str, str],
    eager: bool = False,
    block_id: str = "vis",
) -> str:
    """Render a visuals block, grouping smartly.

    - A `role: "before"` + `role: "after"` pair renders side by side (never inside a gallery).
    - 3+ remaining screenshots render as a gallery: one large image plus a captioned thumbnail strip.
    - 1-2 remaining screenshots stack as before.
    """
    if not visuals:
        return ""
    items = [v for v in visuals if isinstance(v, dict)]
    before_vis = next((v for v in items if str(v.get("role") or "").lower() == "before"), None)
    after_vis = next((v for v in items if str(v.get("role") or "").lower() == "after"), None)
    pair = [before_vis, after_vis] if (before_vis is not None and after_vis is not None) else []

    parts: list[str] = []
    if pair:
        pair_cards = [
            _render_visual_card_html(v, search_dirs=search_dirs, concept_lookup=concept_lookup, eager=eager)[0]
            for v in pair
        ]
        parts.append(f'<div class="vis-compare">{"".join(c for c in pair_cards if c)}</div>')

    rest = [v for v in items if not any(v is p for p in pair)]
    attrs_marker = "\x00gallery-attrs\x00"
    figures: list[tuple[dict[str, Any], str]] = []
    extras: list[str] = []
    safe_block = re.sub(r"[^a-zA-Z0-9_-]+", "-", block_id).strip("-") or "vis"
    for vis in rest:
        html_card, kind = _render_visual_card_html(
            vis, search_dirs=search_dirs, concept_lookup=concept_lookup, eager=eager, extra_attrs=attrs_marker
        )
        if kind == "figure":
            figures.append((vis, html_card))
        elif html_card:
            extras.append(html_card)

    if len(figures) >= GALLERY_MIN_VISUALS:
        total = len(figures)
        tabs = []
        slides = []
        for idx, (vis, card) in enumerate(figures):
            slide_id = f"gal-{safe_block}-{idx}"
            slides.append(
                card.replace(
                    attrs_marker,
                    f' id="{slide_id}" role="tabpanel" aria-labelledby="{slide_id}-tab"'
                    f'{" hidden" if idx else ""}',
                    1,
                )
            )
            selected = idx == 0
            tabs.append(
                f'<button type="button" role="tab" class="vis-gallery-tab" id="{slide_id}-tab" '
                f'aria-controls="{slide_id}" aria-selected="{"true" if selected else "false"}" '
                f'tabindex="{"0" if selected else "-1"}" data-gallery-index="{idx}">'
                f'<img class="vis-thumb" alt="" data-thumb-for="{slide_id}">'
                f'<span class="vis-tab-label"><span class="vis-tab-num">{idx + 1}</span>'
                f"{esc(_visual_tab_label(vis, idx + 1))}</span>"
                f"</button>"
            )
        parts.append(
            f'<div class="vis-gallery" data-active="0">'
            f'<div class="vis-gallery-bar">'
            f'<div class="vis-gallery-tabs" role="tablist" aria-label="Screenshots ({total})">{"".join(tabs)}</div>'
            f'<div class="vis-gallery-nav">'
            f'<button type="button" class="vis-gallery-step" data-gallery-step="-1" aria-label="Previous screenshot">‹</button>'
            f'<span class="vis-gallery-count" aria-live="polite">1 / {total}</span>'
            f'<button type="button" class="vis-gallery-step" data-gallery-step="1" aria-label="Next screenshot">›</button>'
            f"</div></div>"
            f'<div class="vis-gallery-slides">{"".join(slides)}</div>'
            f"</div>"
        )
    else:
        extras = [card.replace(attrs_marker, "", 1) for _, card in figures] + extras

    if extras:
        parts.append(f'<div class="visuals-stack">{"".join(extras)}</div>')
    return f'<div class="visuals-block">{"".join(parts)}</div>' if parts else ""
