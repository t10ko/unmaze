"""Normalize a review plan and account for every changed line."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from unmaze.diff.slices import (
    compute_hunk_changed_anchors,
    match_slice_rows,
    parse_hunk_spec,
    parse_line_ranges,
)
from unmaze.plan.budget import check_step_budget, check_code_note_quality
from unmaze.plan.concepts import normalize_concept_id, normalize_origin
from unmaze.plan.diagram import check_diagram_decision, validate_diagram
from unmaze.plan.overview import (
    validate_footprint_decl,
    validate_overview_links,
    validate_ship_facts,
)
from unmaze.plan.schema import VALID_LAYERS
from unmaze.plan.visuals import MAX_OVERVIEW_VISUALS, validate_visuals_list


class PlanValidationError(Exception):
    pass


def validate_and_normalize_plan(
    manifest: dict[str, Any],
    plan: dict[str, Any],
    *,
    search_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """Validate 100% changed-line accounting across hunks/slices, chapters, concepts, and visuals."""
    hunk_map: dict[str, dict[str, Any]] = {h["id"]: h for h in manifest.get("hunks", [])}
    if not hunk_map:
        raise PlanValidationError("Manifest contains zero hunks.")

    hunk_anchors: dict[str, dict[int, int]] = {
        hid: compute_hunk_changed_anchors(h) for hid, h in hunk_map.items()
    }

    errors: list[str] = []

    overview = plan.get("overview")
    if not isinstance(overview, dict):
        errors.append("`overview` object is required in plan.json.")
        overview = {}
    whole_task = str(overview.get("whole_task") or overview.get("tldr") or "").strip()
    if not whole_task:
        errors.append(
            "`overview.whole_task` (or `overview.tldr`) must be a non-empty string explaining the whole task."
        )
    overview["whole_task"] = whole_task
    overview["tldr"] = whole_task
    for req_field in ("before_state", "after_state"):
        if not str(overview.get(req_field, "")).strip():
            errors.append(f"`overview.{req_field}` must be a non-empty string.")
    this_pr_part_raw = overview.get("this_pr_part")
    if this_pr_part_raw is None:
        this_pr_part_raw = overview.get("pr_part") or overview.get("this_pr_scope")
    if this_pr_part_raw is not None and not isinstance(this_pr_part_raw, str):
        errors.append("`overview.this_pr_part` must be a string when provided.")
    overview["this_pr_part"] = (
        str(this_pr_part_raw).strip() if isinstance(this_pr_part_raw, str) else ""
    )
    overview["_links"] = validate_overview_links(overview.get("links"), errors)
    overview["_ship_facts"] = validate_ship_facts(overview.get("ship_facts"), errors)
    overview["_footprint_decl"] = validate_footprint_decl(overview.get("footprint"), manifest, errors)
    overview["_diagram"] = validate_diagram(overview.get("diagram"), manifest, errors)
    ov_visuals = overview.get("visuals")
    if isinstance(ov_visuals, list) and len(ov_visuals) > MAX_OVERVIEW_VISUALS:
        errors.append(
            f"Overview Focus Check FAILED — `overview.visuals` has {len(ov_visuals)} screenshots "
            f"(max {MAX_OVERVIEW_VISUALS}). Keep the overview slider focused on the main screens and "
            f"states this PR changes, and leave extra detail crops inside their steps."
        )
    visual_warnings: list[str] = []
    total_annotated_visuals = validate_visuals_list(
        overview.get("visuals"), "overview", errors, search_dirs=search_dirs, warnings=visual_warnings
    )

    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("`steps` must be a non-empty array of review steps.")
        steps = []

    seen_step_ids: set[str] = set()
    claimed_rows: dict[tuple[str, int], str] = {}
    row_step_order: dict[tuple[str, int], int] = {}

    def claim_spec(raw_spec: str, owner_label: str, timeline_idx: int) -> dict[str, Any] | None:
        try:
            hid, ranges = parse_hunk_spec(raw_spec)
        except ValueError as exc:
            errors.append(f"In `{owner_label}`: {exc}")
            return None
        if hid not in hunk_map:
            errors.append(f"`{owner_label}` references unknown hunk ID `{hid}`.")
            return None
        matched = match_slice_rows(hunk_anchors[hid], ranges)
        if not matched:
            avail = sorted(set(hunk_anchors[hid].values()))
            errors.append(
                f"Slice `{raw_spec}` in `{owner_label}` matched zero changed lines in `{hid}` "
                f"(changed lines in `{hid}`: {avail[0]}..{avail[-1] if avail else '?'})."
            )
            return None
        for r_idx in matched:
            key = (hid, r_idx)
            if key in claimed_rows:
                anchor_ln = hunk_anchors[hid][r_idx]
                errors.append(
                    f"Duplicate hunk/line assignment: `{hid}` line {anchor_ln} claimed in both "
                    f"`{claimed_rows[key]}` and `{owner_label}`."
                )
            else:
                claimed_rows[key] = owner_label
                row_step_order[key] = timeline_idx
        return {"raw": raw_spec, "hunk_id": hid, "ranges": ranges, "row_indices": matched}

    for idx, step in enumerate(steps, start=1):
        if not isinstance(step, dict):
            errors.append(f"Step #{idx} must be an object.")
            continue
        sid = str(step.get("id") or f"step-{idx}").strip()
        step["id"] = sid
        step["_timeline_order"] = idx
        if sid in seen_step_ids:
            errors.append(f"Duplicate step id `{sid}`.")
        seen_step_ids.add(sid)

        if not str(step.get("title", "")).strip():
            errors.append(f"Step `{sid}` is missing a `title`.")
        layer = str(step.get("layer", "")).strip().lower()
        if layer not in VALID_LAYERS:
            errors.append(
                f"Step `{sid}` has invalid `layer` `{layer}`. Expected one of: {', '.join(VALID_LAYERS)}."
            )
        step["layer"] = layer
        total_annotated_visuals += validate_visuals_list(
            step.get("visuals"), f"steps[{sid}]", errors, search_dirs=search_dirs, warnings=visual_warnings
        )

        raw_specs = step.get("hunk_ids")
        if not isinstance(raw_specs, list) or not raw_specs:
            errors.append(f"Step `{sid}` must have a non-empty `hunk_ids` array.")
            continue
        parsed_slices = []
        for spec in raw_specs:
            item = claim_spec(str(spec), sid, idx)
            if item:
                item["_highlights"] = []
                parsed_slices.append(item)
        step["_slices"] = parsed_slices

        # Validate optional code notes (`diff_highlights`): one idea each, non-overlapping
        raw_hls = step.get("diff_highlights")
        if raw_hls is not None:
            if not isinstance(raw_hls, list):
                errors.append(f"`steps[{sid}].diff_highlights` must be an array if provided.")
            else:
                slices_by_hid: dict[str, list[dict[str, Any]]] = {}
                for sl_obj in parsed_slices:
                    slices_by_hid.setdefault(sl_obj["hunk_id"], []).append(sl_obj)
                seen_hl_lines: dict[str, set[int]] = {}
                for hl_idx, hl in enumerate(raw_hls):
                    if not isinstance(hl, dict):
                        errors.append(f"`steps[{sid}].diff_highlights[{hl_idx}]` must be an object.")
                        continue
                    hl_hid = str(hl.get("hunk_id") or "").strip()
                    if not hl_hid and len(parsed_slices) == 1:
                        hl_hid = parsed_slices[0]["hunk_id"]
                    if hl_hid not in slices_by_hid:
                        errors.append(
                            f"`steps[{sid}].diff_highlights[{hl_idx}]` references hunk `{hl_hid}` "
                            f"which is not in `{sid}.hunk_ids`."
                        )
                        continue
                    hl_title = str(hl.get("title") or "").strip()
                    hl_expl = str(hl.get("explanation") or "").strip()
                    if not hl_title or not hl_expl:
                        errors.append(
                            f"`steps[{sid}].diff_highlights[{hl_idx}]` requires non-empty `title` and `explanation`."
                        )
                        continue
                    raw_ln_spec = str(hl.get("lines") or "").strip()
                    try:
                        hl_ranges = parse_line_ranges(raw_ln_spec, f"steps[{sid}].diff_highlights[{hl_idx}]")
                    except ValueError as exc:
                        errors.append(str(exc))
                        continue
                    errors.extend(
                        check_code_note_quality(
                            f"steps[{sid}].diff_highlights[{hl_idx}]", hl_title, hl_expl, hl_ranges
                        )
                    )
                    expanded_lns = {ln_no for lo, hi in hl_ranges for ln_no in range(lo, hi + 1)}
                    claimed_set = seen_hl_lines.setdefault(hl_hid, set())
                    overlap = sorted(claimed_set & expanded_lns)
                    if overlap:
                        errors.append(
                            f"`steps[{sid}].diff_highlights[{hl_idx}]` overlaps already-highlighted line(s) "
                            f"{overlap[:5]} on `{hl_hid}`."
                        )
                        continue
                    claimed_set.update(expanded_lns)
                    slices_by_hid[hl_hid][0]["_highlights"].append(
                        {
                            "title": hl_title,
                            "explanation": hl_expl,
                            "lines_raw": raw_ln_spec,
                            "ranges": hl_ranges,
                        }
                    )

    if isinstance(ov_visuals, list):
        for v_idx, vis in enumerate(ov_visuals):
            if isinstance(vis, dict) and isinstance(vis.get("step_id"), str) and vis["step_id"].strip():
                ref_sid = vis["step_id"].strip()
                if ref_sid not in seen_step_ids:
                    errors.append(f"`overview.visuals[{v_idx}].step_id` references unknown step `{ref_sid}`.")

    mechanical = plan.get("mechanical") or {}
    if not isinstance(mechanical, dict):
        errors.append("`mechanical` must be an object if provided.")
        mechanical = {}
    mech_groups = mechanical.get("groups") or []
    if not isinstance(mech_groups, list):
        errors.append("`mechanical.groups` must be an array if provided.")
        mech_groups = []

    mech_timeline = len(steps) + 1
    for g_idx, grp in enumerate(mech_groups, start=1):
        if not isinstance(grp, dict):
            errors.append(f"`mechanical.groups[{g_idx - 1}]` must be an object.")
            continue
        g_label = str(grp.get("title") or f"mechanical-{g_idx}").strip()
        grp["title"] = g_label
        g_specs = grp.get("hunk_ids") or []
        if not isinstance(g_specs, list) or not g_specs:
            errors.append(f"Mechanical group `{g_label}` must have a non-empty `hunk_ids` array.")
            continue
        parsed_slices = []
        for spec in g_specs:
            item = claim_spec(str(spec), f"mechanical:{g_label}", mech_timeline)
            if item:
                parsed_slices.append(item)
        grp["_slices"] = parsed_slices

    # Verify 100% changed-line coverage across every hunk
    unclaimed_msgs: list[str] = []
    for hid, anchors in hunk_anchors.items():
        missing_anchors = [
            anchor for r_idx, anchor in sorted(anchors.items()) if (hid, r_idx) not in claimed_rows
        ]
        if missing_anchors:
            h = hunk_map[hid]
            if len(missing_anchors) == len(anchors):
                unclaimed_msgs.append(
                    f"  - {hid}: entire hunk unclaimed ({h['file_path']} L{h['new_start']}, +{h['additions']}/-{h['deletions']})"
                )
            else:
                preview = ", ".join(str(x) for x in missing_anchors[:10])
                more = f" (+{len(missing_anchors) - 10} more)" if len(missing_anchors) > 10 else ""
                unclaimed_msgs.append(
                    f"  - {hid} ({h['file_path']}): unclaimed changed line(s) [{preview}{more}]"
                )
    if unclaimed_msgs:
        errors.append(
            "100% Diff Coverage Check FAILED — some hunks or sliced lines were omitted:\n"
            + "\n".join(unclaimed_msgs)
        )

    # Validate optional Chapters (Virtual Stacked PRs)
    chapters = plan.get("chapters")
    if chapters is not None:
        if not isinstance(chapters, list) or not chapters:
            errors.append("`chapters` must be a non-empty array when provided.")
        else:
            chapter_steps_seen: list[str] = []
            for c_idx, ch in enumerate(chapters, start=1):
                if not isinstance(ch, dict):
                    errors.append(f"`chapters[{c_idx - 1}]` must be an object.")
                    continue
                ch["id"] = str(ch.get("id") or f"chapter-{c_idx}").strip()
                if not str(ch.get("title") or "").strip():
                    errors.append(f"Chapter `{ch['id']}` requires a `title`.")
                sids = [str(s).strip() for s in (ch.get("step_ids") or [])]
                if not sids:
                    errors.append(f"Chapter `{ch['id']}` must list at least one step in `step_ids`.")
                ch["step_ids"] = sids
                for s in sids:
                    if s not in seen_step_ids:
                        errors.append(f"Chapter `{ch['id']}` references unknown step `{s}`.")
                    chapter_steps_seen.append(s)
            ordered_step_ids = [st["id"] for st in steps]
            if chapter_steps_seen != ordered_step_ids:
                errors.append(
                    "`chapters[*].step_ids` must partition `steps[*].id` in exact reading order without omissions or duplicates."
                )

    # Validate Concepts (both Task-Introduced & Existing Repo Concepts) + Pass-2 Semantic Sweep Gate
    concepts = plan.get("concepts") or []
    if not isinstance(concepts, list):
        errors.append("`concepts` must be an array if provided.")
        concepts = []
    seen_concepts: set[str] = set()
    for c_idx, c in enumerate(concepts):
        if not isinstance(c, dict):
            errors.append(f"`concepts[{c_idx}]` must be an object.")
            continue
        cid = normalize_concept_id(c.get("id") or c.get("term") or f"concept-{c_idx}")
        if not cid or cid in seen_concepts:
            errors.append(f"Duplicate or empty concept id `{cid}`.")
        seen_concepts.add(cid)
        c["id"] = cid
        c["origin"] = normalize_origin(c.get("origin"))
        if not str(c.get("term") or "").strip():
            errors.append(f"Concept `{cid}` requires `term`.")
        if not str(c.get("what_it_is") or "").strip():
            errors.append(f"Concept `{cid}` requires `what_it_is` (1-sentence plain-English definition).")
        for rs in c.get("related_steps") or []:
            if str(rs) not in seen_step_ids:
                errors.append(f"Concept `{cid}` references unknown `related_steps` entry `{rs}`.")

    no_concepts_just = str(plan.get("no_concepts_justification") or "").strip()
    if not concepts and len(no_concepts_just) < 15:
        errors.append(
            "Two-Sweep Concept Pipeline Check FAILED — `concepts[]` is empty without `\"no_concepts_justification\"`!\n"
            "  Run both sweeps after writing `plan.json`:\n"
            "    - Sweep 1 (Extract & filter candidates cold from written text):\n"
            "        `python3 <SKILL_DIR>/scripts/concept_sweep.py dump-prose --plan $WORK_DIR/plan.json`\n"
            "        `python3 <SKILL_DIR>/scripts/concept_sweep.py save-candidates --plan $WORK_DIR/plan.json --candidates $WORK_DIR/concept-candidates.json`\n"
            "    - Sweep 2 (Explain confirmed concepts from repo/diff + link mentions):\n"
            "        `python3 <SKILL_DIR>/scripts/concept_sweep.py apply --plan $WORK_DIR/plan.json --patch $WORK_DIR/concept-links.json`"
        )
    elif concepts and (
        not bool(plan.get("concept_candidates_extracted"))
        or not bool(plan.get("concept_sweep_completed"))
    ):
        errors.append(
            "Two-Sweep Concept Pipeline Check FAILED — both `\"concept_candidates_extracted\": true` (Sweep 1) "
            "and `\"concept_sweep_completed\": true` (Sweep 2) are required before compiling!\n"
            "  1. Sweep 1 (Extract & filter candidates cold from written text): `concept_sweep.py dump-prose` -> `save-candidates`\n"
            "  2. Sweep 2 (Explain confirmed concepts from repo/diff + link mentions): `concept_sweep.py apply`"
        )

    check_step_budget(manifest, plan, hunk_map, errors)
    check_diagram_decision(manifest, plan, errors)

    # Enforce Mandatory Visual Grounding (even on backend PRs with a frontend consumer!)
    no_vis_reason = str(plan.get("no_visuals_justification") or "").strip()
    if total_annotated_visuals == 0 and len(no_vis_reason) < 20:
        errors.append(
            "Visual Grounding Check FAILED — zero red-annotated screenshots attached across the review!\n"
            "  Even when a PR only changes backend/API/DB code, you MUST:\n"
            "    1. Trace which frontend screen, admin view, or user flow consumes or triggers this backend logic,\n"
            "    2. Capture/export a screenshot or Figma frame of that UI into `$WORK_DIR/visuals/`,\n"
            "    3. View it with `Read` and add red `circle` / `arrow` / `box` marks showing what this code is for.\n"
            "  ONLY if you verified no UI consumer exists anywhere (or no app/Figma/PR image is reachable), "
            "set top-level `\"no_visuals_justification\"` (>= 20 chars) stating which downstream UI you checked and why no screenshot could be captured."
        )

    if errors:
        raise PlanValidationError("\n".join(errors))

    # Normalize optional `file_scopes` (`{"path/to/file": {"surface": "...", "area": "..."}}`)
    raw_file_scopes = plan.get("file_scopes")
    if raw_file_scopes is not None and not isinstance(raw_file_scopes, dict):
        raise PlanValidationError("`file_scopes` must be an object mapping file paths to `{surface, area}`.")

    plan["_row_step_order"] = row_step_order
    plan["_total_annotated_visuals"] = total_annotated_visuals
    plan["_visual_warnings"] = visual_warnings
    return plan
