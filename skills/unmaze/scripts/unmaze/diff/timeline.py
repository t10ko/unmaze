"""Reconstruct the contents of a file at each review step."""

from __future__ import annotations

from typing import Any


def build_file_timeline_tokens(
    file_obj: dict[str, Any],
    file_hunks: list[dict[str, Any]],
    row_step_order: dict[tuple[str, int], int],
) -> list[dict[str, Any]]:
    """Build a unified ordered token stream representing a file's entire evolution across steps."""
    post_lines: list[str] | None = file_obj.get("post_lines")
    is_added_file = file_obj.get("status") == "added"
    tokens: list[dict[str, Any]] = []

    if post_lines and all(not h["is_synthetic"] for h in file_hunks):
        sorted_hunks = sorted(file_hunks, key=lambda h: (h["new_start"], h["old_start"]))
        post_cursor = 1
        old_cursor = 1
        total_post = len(post_lines)

        for h in sorted_hunks:
            hid = h["id"]
            h_start = max(1, int(h["new_start"]))
            while post_cursor < h_start and post_cursor <= total_post:
                tokens.append(
                    {
                        "type": "unchanged",
                        "content": post_lines[post_cursor - 1],
                        "hunk_id": None,
                        "row_idx": None,
                        "step_order": 0,
                        "pr_old_line": None if is_added_file else old_cursor,
                        "pr_new_line": post_cursor,
                    }
                )
                post_cursor += 1
                old_cursor += 1

            if not is_added_file and int(h.get("old_start") or 0) > 0:
                old_cursor = int(h["old_start"])

            for r_idx, ln in enumerate(h["lines"]):
                kind = ln["kind"]
                if kind == "ctx":
                    pr_ol = (
                        int(ln["old_line"])
                        if ln.get("old_line") is not None
                        else (None if is_added_file else old_cursor)
                    )
                    pr_nl = int(ln["new_line"]) if ln.get("new_line") is not None else post_cursor
                    tokens.append(
                        {
                            "type": "unchanged",
                            "content": ln["content"],
                            "hunk_id": hid,
                            "row_idx": r_idx,
                            "step_order": 0,
                            "pr_old_line": pr_ol,
                            "pr_new_line": pr_nl,
                        }
                    )
                    if pr_ol is not None:
                        old_cursor = pr_ol + 1
                    post_cursor = pr_nl + 1
                elif kind == "del":
                    pr_ol = int(ln["old_line"]) if ln.get("old_line") is not None else old_cursor
                    tokens.append(
                        {
                            "type": "del",
                            "content": ln["content"],
                            "hunk_id": hid,
                            "row_idx": r_idx,
                            "step_order": row_step_order.get((hid, r_idx), 1),
                            "pr_old_line": pr_ol,
                            "pr_new_line": None,
                        }
                    )
                    old_cursor = pr_ol + 1
                elif kind == "add":
                    pr_nl = int(ln["new_line"]) if ln.get("new_line") is not None else post_cursor
                    tokens.append(
                        {
                            "type": "add",
                            "content": ln["content"],
                            "hunk_id": hid,
                            "row_idx": r_idx,
                            "step_order": row_step_order.get((hid, r_idx), 1),
                            "pr_old_line": None,
                            "pr_new_line": pr_nl,
                        }
                    )
                    post_cursor = pr_nl + 1

        while post_cursor <= total_post:
            tokens.append(
                {
                    "type": "unchanged",
                    "content": post_lines[post_cursor - 1],
                    "hunk_id": None,
                    "row_idx": None,
                    "step_order": 0,
                    "pr_old_line": None if is_added_file else old_cursor,
                    "pr_new_line": post_cursor,
                }
            )
            post_cursor += 1
            old_cursor += 1
        return tokens

    # Fallback when full post_lines are unavailable (deleted files, synthetic files, or partial patches)
    for h_idx, h in enumerate(file_hunks):
        if h_idx > 0:
            tokens.append(
                {
                    "type": "gap",
                    "content": "⋯",
                    "hunk_id": None,
                    "row_idx": None,
                    "step_order": 0,
                }
            )
        hid = h["id"]
        for r_idx, ln in enumerate(h["lines"]):
            kind = ln["kind"]
            if kind == "ctx":
                tokens.append(
                    {
                        "type": "unchanged",
                        "content": ln["content"],
                        "hunk_id": hid,
                        "row_idx": r_idx,
                        "step_order": 0,
                        "fallback_old": ln.get("old_line"),
                        "fallback_new": ln.get("new_line"),
                        "pr_old_line": ln.get("old_line"),
                        "pr_new_line": ln.get("new_line"),
                    }
                )
            elif kind == "del":
                tokens.append(
                    {
                        "type": "del",
                        "content": ln["content"],
                        "hunk_id": hid,
                        "row_idx": r_idx,
                        "step_order": row_step_order.get((hid, r_idx), 1),
                        "fallback_old": ln.get("old_line"),
                        "pr_old_line": ln.get("old_line"),
                        "pr_new_line": None,
                    }
                )
            elif kind == "add":
                tokens.append(
                    {
                        "type": "add",
                        "content": ln["content"],
                        "hunk_id": hid,
                        "row_idx": r_idx,
                        "step_order": row_step_order.get((hid, r_idx), 1),
                        "fallback_new": ln.get("new_line"),
                        "pr_old_line": None,
                        "pr_new_line": ln.get("new_line"),
                    }
                )
            else:
                tokens.append(
                    {
                        "type": "meta",
                        "content": ln["content"],
                        "hunk_id": hid,
                        "row_idx": r_idx,
                        "step_order": row_step_order.get((hid, r_idx), 1),
                    }
                )
    return tokens


def evaluate_file_at_step(
    tokens: list[dict[str, Any]],
    *,
    has_full_file: bool,
    step_order: int,
    active_keys: set[tuple[str, int]],
) -> list[dict[str, Any]]:
    """Project `tokens` onto timeline step `step_order` (`F^(t-1) -> F^(t)`).

    - Changes from steps `< step_order` are already merged into `F^(t-1)` and `F^(t)`.
    - Changes in `active_keys` (at `step_order`) appear as `+` / `-` diff rows.
    - Changes from future steps `> step_order` are NOT applied yet (`add` omitted, `del` kept as unchanged).
    """
    prev_ln = 1
    curr_ln = 1
    rows: list[dict[str, Any]] = []

    for tok in tokens:
        ttype = tok["type"]
        key = (tok["hunk_id"], tok["row_idx"])
        is_active = key in active_keys
        t_step = tok["step_order"]

        if ttype == "gap":
            rows.append(
                {
                    "kind": "meta",
                    "old_line": None,
                    "new_line": None,
                    "content": tok["content"],
                    "active": False,
                }
            )
            continue

        if ttype == "meta":
            if is_active or t_step <= step_order:
                rows.append(
                    {
                        "kind": "meta",
                        "old_line": None,
                        "new_line": None,
                        "content": tok["content"],
                        "active": is_active,
                    }
                )
            continue

        if ttype == "unchanged":
            ol = prev_ln if has_full_file else tok.get("fallback_old")
            nl = curr_ln if has_full_file else tok.get("fallback_new")
            rows.append(
                {
                    "kind": "ctx",
                    "old_line": ol,
                    "new_line": nl,
                    "pr_old_line": tok.get("pr_old_line"),
                    "pr_new_line": tok.get("pr_new_line"),
                    "content": tok["content"],
                    "active": False,
                }
            )
            prev_ln += 1
            curr_ln += 1

        elif ttype == "add":
            if t_step < step_order:
                # Added in an earlier step -> already part of the file at this point in the timeline!
                ol = prev_ln if has_full_file else tok.get("fallback_new")
                nl = curr_ln if has_full_file else tok.get("fallback_new")
                rows.append(
                    {
                        "kind": "ctx",
                        "old_line": ol,
                        "new_line": nl,
                        "pr_old_line": tok.get("pr_old_line"),
                        "pr_new_line": tok.get("pr_new_line"),
                        "content": tok["content"],
                        "active": False,
                        "from_earlier_step": True,
                    }
                )
                prev_ln += 1
                curr_ln += 1
            elif t_step == step_order:
                nl = curr_ln if has_full_file else tok.get("fallback_new")
                if is_active:
                    rows.append(
                        {
                            "kind": "add",
                            "old_line": None,
                            "new_line": nl,
                            "pr_old_line": tok.get("pr_old_line"),
                            "pr_new_line": tok.get("pr_new_line"),
                            "content": tok["content"],
                            "active": True,
                        }
                    )
                else:
                    # Another slice in the same step
                    rows.append(
                        {
                            "kind": "ctx",
                            "old_line": prev_ln if has_full_file else None,
                            "new_line": nl,
                            "pr_old_line": tok.get("pr_old_line"),
                            "pr_new_line": tok.get("pr_new_line"),
                            "content": tok["content"],
                            "active": False,
                        }
                    )
                curr_ln += 1
            else:
                # Future step (`t_step > step_order`) -> does NOT exist in the file yet!
                pass

        elif ttype == "del":
            if t_step < step_order:
                # Deleted in an earlier step -> already gone!
                pass
            elif t_step == step_order:
                ol = prev_ln if has_full_file else tok.get("fallback_old")
                if is_active:
                    rows.append(
                        {
                            "kind": "del",
                            "old_line": ol,
                            "new_line": None,
                            "pr_old_line": tok.get("pr_old_line"),
                            "pr_new_line": tok.get("pr_new_line"),
                            "content": tok["content"],
                            "active": True,
                        }
                    )
                prev_ln += 1
            else:
                # Will be deleted in a future step -> still present as normal code right now!
                ol = prev_ln if has_full_file else tok.get("fallback_old")
                nl = curr_ln if has_full_file else ol
                rows.append(
                    {
                        "kind": "ctx",
                        "old_line": ol,
                        "new_line": nl,
                        "pr_old_line": tok.get("pr_old_line"),
                        "pr_new_line": tok.get("pr_new_line"),
                        "content": tok["content"],
                        "active": False,
                    }
                )
                prev_ln += 1
                curr_ln += 1

    return rows
