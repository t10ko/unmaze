"""Assemble the panels, navigation and assets of the standalone board."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from unmaze import UNMAZE_GUIDE_INSTALL_URL, UNMAZE_GUIDE_URL, UNMAZE_PITCH
from unmaze.board.approvals import panel as owners_panel
from unmaze.board.assets import asset_bundle, read_asset, render_template
from unmaze.board.concepts.panel import build_concept_lookup, render_concept_templates_html
from unmaze.board.concepts.prose import dedupe_concept_links, fmt_prose
from unmaze.board.diff.cards import EXPAND_CHUNK, SliceCards
from unmaze.board.e2e import panel as e2e_panel
from unmaze.board.github import panel as github_panel
from unmaze.board.navigation.panel import render_chapter_tabs
from unmaze.board.overview.panel import render_overview_panel
from unmaze.board.scope_filter.areas import assign_slice_scopes
from unmaze.board.scope_filter.panel import render_scope_popover_html
from unmaze.board.steps.panel import next_button, render_step_panels
from unmaze.markup import esc, safe_http_url
from unmaze.plan.concepts import strip_concept_markup
from unmaze.plan.overview import collect_overview_links


def render_appendix_next_btn(mech_slice_count: int, mech_idx: int) -> str:
    return next_button(mech_idx, f"Appendix ({mech_slice_count}) →", primary=False)


def build_html_artifact(
    manifest: dict[str, Any],
    plan: dict[str, Any],
    *,
    search_dirs: list[Path] | None = None,
    github_cfg: dict[str, Any] | None = None,
    e2e: dict[str, Any] | None = None,
    approvals: dict[str, Any] | None = None,
) -> str:
    asset_dirs = search_dirs or [Path.cwd()]
    meta = manifest["meta"]
    concepts: list[dict[str, Any]] = plan.get("concepts") or []
    concept_lookup = build_concept_lookup(concepts)
    file_cards = SliceCards(manifest, plan, concept_lookup)
    title = str(plan.get("title") or meta.get("title") or "PR Review Guide")
    pr_url = safe_http_url(meta.get("pr_url"))
    steps: list[dict[str, Any]] = plan["steps"]
    mech_groups: list[dict[str, Any]] = (plan.get("mechanical") or {}).get("groups") or []
    mech_slice_count = sum(len(g["_slices"]) for g in mech_groups)
    total_main_steps = len(steps)
    # Panel order: Overview, steps, the optional pages ("Tested end to end", "Before vs after",
    # "Who approves what"), then the Appendix.
    extra_order: list[str] = []
    if e2e:
        extra_order.append("e2e")
    if e2e and e2e.get("compare_pairs"):
        extra_order.append("cmp")
    if approvals:
        extra_order.append("appr")
    extra_idx = {key: total_main_steps + 1 + i for i, key in enumerate(extra_order)}
    extra_title = {
        "e2e": e2e_panel.SECTION_TITLE,
        "cmp": e2e_panel.COMPARE_TITLE,
        "appr": owners_panel.SECTION_TITLE,
    }
    e2e_idx = extra_idx.get("e2e", total_main_steps + 1)
    mech_idx = total_main_steps + 1 + len(extra_order)

    # Map chapters (`Chapter 1`, `Chapter 2`, ...)
    chapters: list[dict[str, Any]] = plan.get("chapters") or []
    step_to_chapter: dict[str, tuple[int, dict[str, Any]]] = {}
    for c_idx, ch in enumerate(chapters, start=1):
        for sid in ch["step_ids"]:
            step_to_chapter[sid] = (c_idx, ch)

    step_index_by_id = {st["id"]: idx for idx, st in enumerate(steps, start=1)}
    step_title_by_id = {
        st["id"]: f"Step {idx}: {strip_concept_markup(st['title'])}"
        for idx, st in enumerate(steps, start=1)
    }

    surfaces_tree, mech_area_ids = assign_slice_scopes(plan, file_cards.hunks, file_cards.files)
    scope_popover_html = render_scope_popover_html(surfaces_tree)

    e2e_tab_html = e2e_panel.render_sidebar_tab_html(e2e, e2e_idx) if e2e else ""
    if "cmp" in extra_idx:
        e2e_tab_html += e2e_panel.render_compare_tab_html(e2e, extra_idx["cmp"])
    if "appr" in extra_idx:
        e2e_tab_html += owners_panel.render_sidebar_tab_html(approvals, extra_idx["appr"])
    appr_chip_html = owners_panel.render_topbar_chip_html(approvals, extra_idx["appr"]) if approvals else ""
    mech_tab_html = ""
    if mech_groups:
        mech_tab_html = (
            f'<button type="button" class="arc-tab arc-tab-muted" data-panel-index="{mech_idx}">'
            f'<span class="arc-ch-num">⚙</span>'
            f'<span class="arc-tab-label">Appendix ({mech_slice_count})</span>'
            f"</button>"
        )

    all_links = collect_overview_links(plan)
    ticket_topbar_html = "".join(
        f'<a class="ticket-cta-btn" href="{esc(lk["url"])}" target="_blank" rel="noopener noreferrer" '
        f'title="Open the ticket"><span class="ticket-cta-kind">Ticket</span> {esc(lk["label"])} '
        f'<span aria-hidden="true">↗</span></a>'
        for lk in all_links
        if lk["kind"] == "ticket"
    )
    e2e_pill_html = e2e_panel.render_overview_pill_html(e2e, e2e_idx) if e2e else ""
    panels_html = [
        render_overview_panel(
            manifest, plan, asset_dirs, concept_lookup, step_index_by_id,
            e2e_pill_html, all_links, step_title_by_id=step_title_by_id,
            mech_idx=mech_idx if mech_groups else None,
        )
    ]
    # Work back from the appendix so the last step and optional panels all link to their successor.
    next_btn = (
        render_appendix_next_btn(mech_slice_count, mech_idx) if mech_groups
        else '<span class="done-badge" data-done-slot="true">✓ Review complete</span>'
    )
    next_by_panel = {}
    for key in reversed(extra_order):
        next_by_panel[key] = next_btn
        next_btn = next_button(extra_idx[key], f"{extra_title[key]} →")
    panels_html.extend(render_step_panels(steps, step_to_chapter, file_cards, concept_lookup, asset_dirs, next_btn))

    all_area_ids = ",".join(a["id"] for s_node in surfaces_tree for a in s_node["areas"])
    step_files = [
        (st["id"], step_title_by_id[st["id"]], {file_cards.hunks[sl["hunk_id"]]["file_path"] for sl in st["_slices"]})
        for st in steps
    ]
    extra_route = {
        "e2e": ("e2e", ""),
        "cmp": ("compare", "cmp"),
        "appr": ("approvals", "appr"),
    }
    for key in extra_order:
        idx = extra_idx[key]
        route, aliases = extra_route[key]
        if key == "e2e":
            eyebrow = e2e_panel.render_eyebrow_text(e2e)
            body = e2e_panel.render_section_body_html(e2e, step_files)
            banner = "Showing checks outside your active area filter."
        elif key == "cmp":
            eyebrow = e2e_panel.render_compare_eyebrow_text(e2e)
            body = e2e_panel.render_compare_body_html(e2e)
            banner = "Showing checks outside your active area filter."
        else:
            file_steps: dict[str, list[tuple[str, str]]] = {}
            for sid, label, paths in step_files:
                for fp in paths:
                    file_steps.setdefault(fp, []).append((sid, label))
            eyebrow = owners_panel.render_eyebrow_text(approvals)
            body = owners_panel.render_section_body_html(approvals, file_steps)
            banner = "Showing approvals outside your active area filter."
        panels_html.append(
            render_template(
                "steps/extra.html",
                key=key,
                route=route,
                aliases=aliases,
                next_label=esc(extra_title[key] + " →"),
                index=idx,
                areas=esc(all_area_ids),
                banner=banner,
                eyebrow=esc(eyebrow),
                body=body,
                previous=idx - 1,
                next_button=next_by_panel[key],
            )
        )

    # --- Optional Last Panel: Mechanical / Boilerplate ---
    if mech_groups:
        mech_timeline_order = total_main_steps + 1
        mech_blocks: list[str] = []
        for grp in mech_groups:
            reason = str(grp.get("reason") or "").strip()
            reason_p = f'<p class="lead-subtle">{fmt_prose(reason, concept_lookup)}</p>' if reason else ""
            cards: list[str] = []
            for sl in grp["_slices"]:
                cards.append(file_cards.render(sl, mech_timeline_order, collapsed=True))
            mech_blocks.append(
                f'<div class="mech-section"><h3 class="mech-heading">{esc(grp["title"])}</h3>'
                f'{reason_p}<div class="hunk-stack">{"".join(cards)}</div></div>'
            )

        mech_areas_csv = ",".join(mech_area_ids)
        panels_html.append(
            render_template(
                "steps/appendix.html",
                index=mech_idx,
                areas=esc(mech_areas_csv),
                slice_count=mech_slice_count,
                groups=''.join(mech_blocks),
                previous=mech_idx - 1,
            )
        )

    concept_templates_html = render_concept_templates_html(
        concepts,
        concept_lookup=concept_lookup,
        step_title_by_id=step_title_by_id,
    )

    pr_topbar_cta = (
        f'<a class="pr-cta-btn" href="{esc(pr_url)}" target="_blank" rel="noopener noreferrer">'
        f'Open Pull Request <span aria-hidden="true">↗</span></a>'
        if pr_url
        else ""
    )

    section_heading = "CHAPTERS" if chapters else "STEPS"

    styles = asset_bundle(
        "base.css",
        "navigation/navigation.css",
        "scope_filter/scope-filter.css",
        "steps/steps.css",
        "overview/overview.css",
        "concepts/concepts.css",
        "diagram/diagram.css",
        "visuals/visuals.css",
        "diff/diff.css",
    )
    if github_cfg:
        styles += github_panel.GH_CSS
    if e2e:
        styles += e2e_panel.E2E_CSS
    if approvals:
        styles += owners_panel.APPR_CSS

    panel_scripts = []
    if github_cfg:
        panel_scripts.append("<script>" + github_panel.GH_JS + "</script>")
    if e2e:
        panel_scripts.append(e2e_panel.render_player_script())
    if approvals:
        panel_scripts.append(owners_panel.render_script())

    return render_template(
        "board.html",
        title=esc(title),
        guide_url=UNMAZE_GUIDE_URL,
        guide_install_url=UNMAZE_GUIDE_INSTALL_URL,
        pitch=UNMAZE_PITCH,
        styles=styles,
        expand_chunk=EXPAND_CHUNK,
        total_main_steps=total_main_steps,
        scope_filter=render_template(
            "scope_filter/trigger.html", total_main_steps=total_main_steps, scope_popover_html=scope_popover_html,
        ),
        appr_chip_html=appr_chip_html,
        github_header=github_panel.render_github_header_html(github_cfg),
        ticket_topbar_html=ticket_topbar_html,
        pr_topbar_cta=pr_topbar_cta,
        sidebar=render_template(
            "navigation/sidebar.html", title=esc(title), section_heading=section_heading,
            chapter_tabs=render_chapter_tabs(chapters, steps, step_index_by_id),
            e2e_tab_html=e2e_tab_html, mech_tab_html=mech_tab_html,
        ),
        concept_dialog=read_asset("concepts/dialog.html"),
        zoom_dialog=read_asset("visuals/dialog.html"),
        panels="".join(dedupe_concept_links(panel) for panel in panels_html),
        concept_templates_html=concept_templates_html,
        navigation_templates=read_asset("navigation/navigation.html"),
        approval_templates=read_asset("approvals/approvals.html") if approvals else "",
        template_script=read_asset("templates.js"),
        github_dialog=github_panel.render_github_dialog_html(github_cfg),
        github_data=github_panel.render_github_data_script(github_cfg),
        owners_data=owners_panel.render_data_script(approvals) if approvals else "",
        board_scripts=asset_bundle(
            "navigation/navigation.js", "scope_filter/filter.js", "diff/interactions.js",
            "concepts/dialog.js", "visuals/gallery.js", "visuals/compare.js", "visuals/zoom.js",
            "navigation/url-state.js", "events.js",
        ),
        panel_scripts="".join(panel_scripts),
    )
