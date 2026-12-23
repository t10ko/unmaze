#!/usr/bin/env python3
"""Compile a validated, 100%-line-accounted, syntax-highlighted interactive HTML
(and optional Markdown) code review guide from `diff-manifest.json` + `plan.json`.

Features:
- Arc-style vertical chapter & step rail (Virtual Stacked PRs)
- Cumulative timeline file evolution (each step shows the file at THAT point in the PR timeline)
- Sub-hunk line slicing (`H007:1-31,52`) with 100% changed-line accounting
- Clickable project concept modals explaining repo components from scratch
- Dynamic visual formatting rotation (1-sentence BLUF, tables, anchored bullets, callouts)
- Annotated Figma & real-app screenshots (red circles, boxes, directional arrows)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Also support callers loading this script directly by its file path.
script_dir = str(Path(__file__).resolve().parent)
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)

# Keep the original Python imports available alongside this command.
from unmaze import UNMAZE_HOMEPAGE, UNMAZE_PITCH
from unmaze.diff.links import compute_row_pr_url
from unmaze.diff.slices import (
    HUNK_SPEC_RE,
    compute_hunk_changed_anchors,
    match_slice_rows,
    parse_hunk_spec,
    parse_line_ranges,
)
from unmaze.diff.timeline import build_file_timeline_tokens, evaluate_file_at_step
from unmaze.e2e import results as e2e_results
from unmaze.github import snapshot as github_snapshot
from unmaze.images import parse_image_dimensions, resolve_visual_asset
from unmaze.json_files import read_json
from unmaze.markup import esc, safe_http_url
from unmaze.owners.approvals import build_approvals
from unmaze.plan.budget import (
    CODE_SPAN_RE,
    DOC_DIR_NAMES,
    DOC_FILE_SUFFIXES,
    MAX_STEPS_PER_CHAPTER,
    NOTE_MAX_BLOCK_LINES,
    NOTE_MAX_SENTENCES,
    NOTE_MAX_TITLE_WORDS,
    NOTE_MAX_WORDS,
    NOTE_MIN_WORDS,
    SENTENCE_END_RE,
    STEP_BUDGET_LINES_PER_STEP,
    STEP_BUDGET_MAX,
    STEP_BUDGET_MIN,
    TINY_STEP_CHANGED_LINES,
    check_code_note_quality,
    compute_step_budget,
    hunk_review_kind,
)
from unmaze.plan.concepts import BRACKET_CONCEPT_RE as BRACKET_CLEAN_RE, strip_concept_markup
from unmaze.plan.diagram import (
    DIAGRAM_CHANGE_EDGE_STATUSES,
    DIAGRAM_DECISION_MIN_PARTS,
    DIAGRAM_EDGE_STATUSES,
    DIAGRAM_MAX_EDGES,
    DIAGRAM_MAX_NODES,
    DIAGRAM_MIN_CHANGED_EDGES,
    DIAGRAM_MIN_REAL_NODES,
    DIAGRAM_NODE_STATUSES,
    EVIDENCE_RE,
    count_code_parts,
)
from unmaze.plan.overview import (
    MAX_FOOTPRINT_ROWS,
    MAX_OVERVIEW_LINKS,
    MONOREPO_CONTAINER_DIRS,
    SHIP_FACT_FIELDS,
    SHIP_FACT_NONE_VALUES,
    SHIP_FACT_UNKNOWN_VALUES,
    VALID_LINK_KINDS,
    build_change_footprint,
    classify_ship_fact,
    collect_overview_links,
    detect_deployable_unit,
)
from unmaze.plan.schema import (
    VALID_ANNOTATION_KINDS,
    VALID_CALLOUT_KINDS,
    VALID_LAYERS,
    VALID_NODE_STATUS,
    VALID_VISUAL_ROLES,
)
from unmaze.plan.validate import PlanValidationError, validate_and_normalize_plan
from unmaze.plan.visuals import MAX_OVERVIEW_VISUALS
from unmaze.board.document import build_html_artifact, render_appendix_next_btn
from unmaze.board.diff.cards import EXPAND_CHUNK, render_timeline_slice_card_html
from unmaze.board.concepts.panel import (
    render_concept_templates_html,
)
from unmaze.board.diagram.panel import (
    DIAGRAM_STATUS_LABELS,
    layout_diagram,
    render_diagram_html,
    render_diagram_mermaid,
)
from unmaze.board.diff.highlight import (
    COMMON_TYPES,
    GO_RS_JAVA_KEYWORDS,
    JS_TS_KEYWORDS,
    LITERAL_CONSTS,
    PY_KEYWORDS,
    SQL_KEYWORDS,
    SQL_TYPES,
    TOKEN_DATA_RE,
    TOKEN_HASH_RE,
    TOKEN_SLASHS_RE,
    TOKEN_SQL_RE,
    detect_lang_family,
    highlight_code_line,
)
from unmaze.markdown import build_markdown_summary
from unmaze.board.overview.panel import (
    render_footprint_html,
    render_ship_facts_html,
    render_source_links_html,
    render_this_pr_block_html,
)
from unmaze.board.concepts.prose import (
    CONCEPT_LINK_HTML_RE,
    PROSE_TOKEN_RE,
    SENTENCE_BREAK_RE,
    dedupe_concept_links,
    fmt_prose,
)
from unmaze.board.diff.rows import render_code_row_html, render_inline_note_html
from unmaze.board.scope_filter.panel import render_scope_popover_html
from unmaze.board.steps.panel import render_rotated_structured_blocks_html
from unmaze.board.scope_filter.areas import (
    ACRONYM_WORDS,
    CANONICAL_SURFACE_ORDER,
    GENERIC_PATH_PARTS,
    STRIP_FILE_EXTS_RE,
    clean_area_label,
    infer_file_scope,
    normalize_surface_label,
    resolve_slice_scope,
)
from unmaze.board.visuals.panel import (
    GALLERY_MIN_VISUALS,
    OVERVIEW_GALLERY_MIN_VISUALS,
    render_annotations_svg,
    render_overview_visuals_html,
    render_visuals_block_html,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate 100% diff coverage and compile the unmaze HTML/Markdown artifact."
    )
    parser.add_argument("--manifest", default=".unmaze/diff-manifest.json")
    parser.add_argument("--plan", default=".unmaze/plan.json")
    parser.add_argument("--assets-dir", help="Optional base directory to resolve relative visual screenshot paths")
    parser.add_argument("--out", default=".unmaze/unmaze-review.html")
    parser.add_argument("--markdown-out", default=None, help="Optional output path for the companion Markdown guide")
    parser.add_argument(
        "--activity",
        default=None,
        help="PR reviews/checks/comments snapshot (default: `pr-activity.json` next to the manifest, if present)",
    )
    parser.add_argument(
        "--github-connector",
        default=github_snapshot.DEFAULT_CONNECTOR_NAME,
        help="Name of the viewer's claude.ai GitHub connector the board uses for live data (default: GitHub)",
    )
    parser.add_argument(
        "--e2e-results",
        default=None,
        help='End-to-end check results to show in a "Tested end to end" section (format: references/e2e-results.md)',
    )
    parser.add_argument(
        "--asset-urls",
        default=None,
        help="JSON object mapping each step GIF's sha256 to its URL in the Artifact's asset store (a missing file means none yet)",
    )
    parser.add_argument(
        "--inline-gifs",
        action="store_true",
        help="Embed step GIFs in the page for a board opened from disk (never publish it: the page grows past the asset store)",
    )
    args = parser.parse_args(argv)

    manifest_path = Path(args.manifest)
    plan_path = Path(args.plan)

    if not manifest_path.exists():
        print(f"Error: Manifest not found at `{manifest_path}`. Run `parse_diff.py` first.", file=sys.stderr)
        return 1
    if not plan_path.exists():
        print(f"Error: Plan not found at `{plan_path}`.", file=sys.stderr)
        return 1

    try:
        manifest = read_json(manifest_path)
        plan = read_json(plan_path)
    except json.JSONDecodeError as exc:
        print(f"Error: Invalid JSON input: {exc}", file=sys.stderr)
        return 1

    search_dirs: list[Path] = []
    if args.assets_dir:
        assets_root = Path(args.assets_dir).resolve()
        search_dirs.append(assets_root)
        if (assets_root / "visuals").is_dir():
            search_dirs.append(assets_root / "visuals")
    plan_dir = plan_path.resolve().parent
    search_dirs.append(plan_dir)
    if (plan_dir / "visuals").is_dir():
        search_dirs.append(plan_dir / "visuals")
    search_dirs.append(manifest_path.resolve().parent)
    search_dirs.append(Path.cwd())

    try:
        validated_plan = validate_and_normalize_plan(manifest, plan, search_dirs=search_dirs)
    except PlanValidationError as exc:
        print(f"Plan validation error:\n{exc}", file=sys.stderr)
        return 2

    for warning in validated_plan.get("_visual_warnings") or []:
        print(f"Warning: {warning}", file=sys.stderr)

    activity = None
    activity_path = Path(args.activity) if args.activity else manifest_path.resolve().parent / "pr-activity.json"
    if activity_path.exists():
        try:
            activity = read_json(activity_path)
        except json.JSONDecodeError:
            print(f"Warning: ignoring unreadable GitHub snapshot `{activity_path}`.", file=sys.stderr)
    elif args.activity:
        print(f"Warning: GitHub snapshot `{activity_path}` not found; the board will show no snapshot.", file=sys.stderr)
    github_cfg = github_snapshot.build_github_config(manifest["meta"], activity, args.github_connector)
    approvals = build_approvals([f["path"] for f in manifest["files"]], activity)

    e2e = None
    if args.e2e_results:
        input_path = Path(args.e2e_results)
        try:
            results = e2e_results.load_results(input_path)
            if args.asset_urls:
                input_path = Path(args.asset_urls)
                asset_urls = e2e_results.load_asset_urls(input_path)
            else:
                asset_urls = {}
            input_path = Path(args.e2e_results)
            e2e = e2e_results.prepare(
                results, asset_urls, manifest["meta"].get("head_sha"), inline_gifs=args.inline_gifs
            )
        except e2e_results.E2EResultsError as exc:
            print(f"E2E results error in `{input_path}`:\n{exc}", file=sys.stderr)
            return 2
    elif args.asset_urls:
        print("Warning: `--asset-urls` does nothing without `--e2e-results`.", file=sys.stderr)

    html_content = build_html_artifact(
        manifest, validated_plan, search_dirs=search_dirs, github_cfg=github_cfg, e2e=e2e, approvals=approvals
    )
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_content, encoding="utf-8")

    vis_count = validated_plan.get("_total_annotated_visuals", 0)
    vis_msg = f", {vis_count} red-marked screenshot(s)" if vis_count else " (no-UI justification recorded)"
    print(
        f"✓ Verified 100% diff coverage ({manifest['stats']['total_hunks']}/"
        f"{manifest['stats']['total_hunks']} hunks accounted across {len(validated_plan['steps'])} steps{vis_msg})."
    )
    print(f"✓ Interactive HTML artifact written to: {out_path} ({len(html_content):,} bytes)")
    # Step GIFs live in the Artifact's asset store, which the page has to declare.
    asset_caps = {"assets": {}} if e2e and e2e["has_gif"] else {}
    if github_cfg:
        snap = github_cfg.get("snapshot")
        print(
            "✓ GitHub review status: "
            + (f"snapshot from {snap['fetched_at']}" if snap else "no snapshot (header will say so)")
            + ". Publish with capabilities="
            + json.dumps({**github_snapshot.github_capabilities(args.github_connector), **asset_caps})
            + " so viewers with a GitHub connector get live data."
        )
    elif asset_caps:
        print(f"✓ Step GIFs come from the board's asset store. Publish with capabilities={json.dumps(asset_caps)}.")
    shrunk = e2e_results.shrunk_compare_gifs(e2e) if e2e else []
    if shrunk:
        print(
            f"Warning: {len(shrunk)} before/after recording(s) are smaller than the originals next to them and will "
            f"look blurry ({', '.join(shrunk)}). Run unmaze:e2e's `e2e_runs.py combine` again, then rebuild.",
            file=sys.stderr,
        )
    if e2e and e2e["uploads"]:
        print("e2e-uploads=" + json.dumps(e2e["uploads"]))

    if args.markdown_out:
        md_path = Path(args.markdown_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_content = build_markdown_summary(manifest, validated_plan, github_cfg, e2e, approvals)
        md_path.write_text(md_content, encoding="utf-8")
        print(f"✓ Companion Markdown summary written to: {md_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
