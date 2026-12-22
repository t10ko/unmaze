"""Validate screenshot references and their annotations."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from unmaze.images import resolve_visual_asset
from unmaze.marks import lay_out_marks
from unmaze.pixels import load_canvas
from unmaze.plan.schema import VALID_ANNOTATION_KINDS, VALID_VISUAL_ROLES


# Overview can hold a visual tour slider of the main screens and states this PR changes.
MAX_OVERVIEW_VISUALS = 8


def validate_visuals_list(
    visuals: Any,
    owner_name: str,
    errors: list[str],
    *,
    search_dirs: list[Path] | None = None,
    warnings: list[str] | None = None,
) -> int:
    """Validate visuals array and return count of annotated raster/vector screenshot cards."""
    if visuals is None:
        return 0
    if not isinstance(visuals, list):
        errors.append(f"`{owner_name}.visuals` must be an array if provided.")
        return 0
    annotated_count = 0
    for v_idx, vis in enumerate(visuals):
        if not isinstance(vis, dict):
            errors.append(f"`{owner_name}.visuals[{v_idx}]` must be an object.")
            continue
        raw_src = str(vis.get("src") or "").strip()
        has_src = bool(raw_src)
        has_figma = bool(str(vis.get("figma_url") or "").strip())
        if not has_src and not has_figma:
            errors.append(f"`{owner_name}.visuals[{v_idx}]` must specify `src` and/or `figma_url`.")
        role = vis.get("role")
        if role is not None and str(role).strip().lower() not in VALID_VISUAL_ROLES:
            errors.append(
                f"`{owner_name}.visuals[{v_idx}].role` must be one of: {', '.join(sorted(VALID_VISUAL_ROLES))}."
            )
        if vis.get("label") is not None and not isinstance(vis.get("label"), str):
            errors.append(f"`{owner_name}.visuals[{v_idx}].label` must be a short string.")
        if vis.get("title") is not None and not isinstance(vis.get("title"), str):
            errors.append(f"`{owner_name}.visuals[{v_idx}].title` must be a short string.")
        if vis.get("step_id") is not None and not isinstance(vis.get("step_id"), str):
            errors.append(f"`{owner_name}.visuals[{v_idx}].step_id` must be a step id string.")
        src_ok = True
        if has_src and search_dirs is not None:
            resolved_src, _, _ = resolve_visual_asset(vis, search_dirs=search_dirs)
            if resolved_src is None:
                src_ok = False
                errors.append(
                    f"`{owner_name}.visuals[{v_idx}].src` (`{raw_src}`) was not found on disk "
                    f"(searched: {', '.join(str(d) for d in search_dirs)}). "
                    f"Save screenshots into `$WORK_DIR/visuals/` before compiling."
                )
        anns = vis.get("annotations")
        burned_in = vis.get("marks_in_picture") is True
        if vis.get("marks_in_picture") not in (None, True, False):
            errors.append(f"`{owner_name}.visuals[{v_idx}].marks_in_picture` must be true or false.")
        if burned_in and anns:
            errors.append(
                f"`{owner_name}.visuals[{v_idx}]` (`{raw_src}`) already shows its red marks (`marks_in_picture`) and adds "
                f"`annotations[]` on top. Keep one set: use a picture without marks, or drop `annotations`."
            )
            continue
        if burned_in and has_src:
            annotated_count += src_ok
            continue
        if has_src and (not isinstance(anns, list) or len(anns) == 0):
            errors.append(
                f"`{owner_name}.visuals[{v_idx}]` attaches screenshot `{raw_src}` with zero red marks! "
                f"Every screenshot MUST include at least one `circle`, `arrow`, or `box` in `annotations[]` "
                f"pointing at the exact UI part this code is for."
            )
            continue
        if anns is not None:
            if not isinstance(anns, list):
                errors.append(f"`{owner_name}.visuals[{v_idx}].annotations` must be an array.")
                continue
            known_errors = len(errors)
            for a_idx, ann in enumerate(anns):
                if not isinstance(ann, dict):
                    errors.append(f"`{owner_name}.visuals[{v_idx}].annotations[{a_idx}]` must be an object.")
                    continue
                kind = str(ann.get("kind") or "circle").lower()
                if kind not in VALID_ANNOTATION_KINDS:
                    errors.append(
                        f"`{owner_name}.visuals[{v_idx}].annotations[{a_idx}]` has invalid kind `{kind}`."
                    )
                ann["kind"] = kind
                coord_keys = (
                    ("x", "y")
                    if kind == "circle"
                    else (("from_x", "from_y", "to_x", "to_y") if kind == "arrow" else ("x", "y", "w", "h"))
                )
                for ck in coord_keys:
                    if ck not in ann or not isinstance(ann[ck], (int, float)):
                        errors.append(
                            f"`{owner_name}.visuals[{v_idx}].annotations[{a_idx}]` ({kind}) requires numeric `{ck}`."
                        )
            if has_src and src_ok and len(anns) > 0:
                annotated_count += 1
                if search_dirs is not None and len(errors) == known_errors:
                    _check_marks(vis, f"{owner_name}.visuals[{v_idx}]", search_dirs, errors, warnings)
    return annotated_count


def _check_marks(
    vis: dict[str, Any], where: str, search_dirs: list[Path], errors: list[str], warnings: list[str] | None
) -> None:
    """Fail a picture whose labels can't be placed without hiding something, even as numbers."""
    src, width, height = resolve_visual_asset(vis, search_dirs=search_dirs)
    layout = lay_out_marks(vis["annotations"], width, height, load_canvas(src))
    if layout.covered:
        errors.append(
            f"`{where}` (`{vis['src']}`) has no empty spot for {', '.join(repr(c) for c in layout.covered)}: even a "
            f"number would hide part of the picture or another mark. Crop the picture less tightly, mark fewer "
            f"things on it, or split the marks over two pictures."
        )
    elif not layout.checked and any(a.get("label") for a in vis["annotations"]) and warnings is not None:
        warnings.append(
            f"`{where}` (`{vis['src']}`): couldn't read the picture's pixels, so its labels are numbers with the words "
            f"below, and nothing checked what they cover. Save it as PNG or install ffmpeg."
        )
