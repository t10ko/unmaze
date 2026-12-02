"""Locate and rewrite prose slots for the two concept sweeps."""

from __future__ import annotations

import re
from typing import Any


BRACKET_CONCEPT_RE = re.compile(r"\[\[([^\]]+)\]\]")
SLOT_PATH_RE = re.compile(r"^([a-zA-Z_][a-zA-Z0-9_]*)(?:\[(\d+)\])?$")


# "the report", "this key", "it": a determiner plus at most one word says nothing on its own,
# so a dotted link on it is noise. Name the thing instead, or leave the phrase unlinked.
VAGUE_LINK_PHRASE_RE = re.compile(
    r"^(?:(?:the|this|that|these|those|its|it's|our|their|a|an)\s+\S+|it|they|them|this|that)$",
    re.IGNORECASE,
)


def normalize_concept_id(raw: str) -> str:
    return re.sub(r"[^a-z0-9_-]+", "-", str(raw).strip().lower()).strip("-")


def normalize_origin(raw: Any) -> str:
    val = str(raw or "existing").strip().lower()
    return "introduced" if val in {"introduced", "new", "this_pr", "task", "added"} else "existing"


def strip_concept_markup(value: Any) -> str:
    """Strip `[[concept-id|Label]]` -> `Label` for plain-text sidebar tabs and Markdown export."""
    if value is None:
        return ""

    def _repl(m: re.Match[str]) -> str:
        raw = m.group(1).strip()
        return raw.split("|", 1)[1].strip() if "|" in raw else raw

    return BRACKET_CONCEPT_RE.sub(_repl, str(value))


def collect_prose_slots(plan: dict[str, Any]) -> dict[str, str]:
    """Collect every user-facing prose string in `plan.json` keyed by exact path."""
    slots: dict[str, str] = {}

    ov = plan.get("overview")
    if isinstance(ov, dict):
        for k in ("whole_task", "tldr", "global_context", "this_pr_part", "before_state", "after_state"):
            val = ov.get(k)
            if isinstance(val, str) and val.strip():
                if k == "tldr" and isinstance(ov.get("whole_task"), str) and ov["whole_task"].strip():
                    continue
                slots[f"overview.{k}"] = val
        for v_i, vis in enumerate(ov.get("visuals") or []):
            if isinstance(vis, dict) and isinstance(vis.get("caption"), str) and vis["caption"].strip():
                slots[f"overview.visuals[{v_i}].caption"] = vis["caption"]

    for c_i, ch in enumerate(plan.get("chapters") or []):
        if isinstance(ch, dict) and isinstance(ch.get("summary"), str) and ch["summary"].strip():
            slots[f"chapters[{c_i}].summary"] = ch["summary"]

    for s_i, st in enumerate(plan.get("steps") or []):
        if not isinstance(st, dict):
            continue
        for k in ("title", "explanation", "why_now"):
            val = st.get(k)
            if isinstance(val, str) and val.strip():
                slots[f"steps[{s_i}].{k}"] = val

        tbl = st.get("table")
        if isinstance(tbl, dict) and isinstance(tbl.get("rows"), list):
            for r_i, row in enumerate(tbl["rows"]):
                if isinstance(row, list):
                    for col_i, cell in enumerate(row):
                        if isinstance(cell, str) and cell.strip():
                            slots[f"steps[{s_i}].table.rows[{r_i}][{col_i}]"] = cell

        for p_i, pt in enumerate(st.get("points") or []):
            if isinstance(pt, dict):
                if isinstance(pt.get("text"), str) and pt["text"].strip():
                    slots[f"steps[{s_i}].points[{p_i}].text"] = pt["text"]
            elif isinstance(pt, str) and pt.strip():
                slots[f"steps[{s_i}].points[{p_i}]"] = pt

        for h_i, hl in enumerate(st.get("diff_highlights") or []):
            if isinstance(hl, dict) and isinstance(hl.get("explanation"), str) and hl["explanation"].strip():
                slots[f"steps[{s_i}].diff_highlights[{h_i}].explanation"] = hl["explanation"]

        for v_i, vis in enumerate(st.get("visuals") or []):
            if isinstance(vis, dict) and isinstance(vis.get("caption"), str) and vis["caption"].strip():
                slots[f"steps[{s_i}].visuals[{v_i}].caption"] = vis["caption"]

        for co_i, co in enumerate(st.get("callouts") or []):
            if isinstance(co, dict) and isinstance(co.get("text"), str) and co["text"].strip():
                slots[f"steps[{s_i}].callouts[{co_i}].text"] = co["text"]

        for g_i, gap in enumerate(st.get("untested_gaps") or []):
            if isinstance(gap, str) and gap.strip():
                slots[f"steps[{s_i}].untested_gaps[{g_i}]"] = gap

        hnotes = st.get("hunk_notes")
        if isinstance(hnotes, dict):
            for hk, hv in hnotes.items():
                if isinstance(hv, str) and hv.strip():
                    slots[f"steps[{s_i}].hunk_notes.{hk}"] = hv

    mech = plan.get("mechanical")
    if isinstance(mech, dict):
        for g_i, grp in enumerate(mech.get("groups") or []):
            if isinstance(grp, dict) and isinstance(grp.get("reason"), str) and grp["reason"].strip():
                slots[f"mechanical.groups[{g_i}].reason"] = grp["reason"]

    return slots


def set_slot_value(plan: dict[str, Any], path_expr: str, new_text: str) -> None:
    """Assign `new_text` at `path_expr` (e.g. `steps[1].table.rows[0][1]` or `steps[0].hunk_notes.H001`)."""
    if ".hunk_notes." in path_expr:
        prefix, hk = path_expr.split(".hunk_notes.", 1)
        m = re.fullmatch(r"steps\[(\d+)\]", prefix)
        if not m:
            raise KeyError(f"Unsupported hunk_notes slot path `{path_expr}`.")
        plan["steps"][int(m.group(1))]["hunk_notes"][hk] = new_text
        return

    parts = path_expr.split(".")
    cur: Any = plan
    for idx, part in enumerate(parts):
        is_last = idx == len(parts) - 1
        m2 = re.fullmatch(r"([a-zA-Z_][a-zA-Z0-9_]*)\[(\d+)\]\[(\d+)\]", part)
        if m2:
            key, r_i, c_i = m2.group(1), int(m2.group(2)), int(m2.group(3))
            if not is_last:
                cur = cur[key][r_i][c_i]
            else:
                cur[key][r_i][c_i] = new_text
            continue

        m1 = SLOT_PATH_RE.fullmatch(part)
        if not m1:
            raise KeyError(f"Invalid slot path segment `{part}` in `{path_expr}`.")
        key = m1.group(1)
        arr_idx = int(m1.group(2)) if m1.group(2) is not None else None
        if arr_idx is not None:
            if is_last:
                cur[key][arr_idx] = new_text
            else:
                cur = cur[key][arr_idx]
        else:
            if is_last:
                cur[key] = new_text
                if path_expr == "overview.whole_task" and "tldr" in cur:
                    cur["tldr"] = new_text
            else:
                cur = cur[key]
