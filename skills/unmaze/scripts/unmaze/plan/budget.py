"""Classify review work and enforce the step budget and code note limits."""

from __future__ import annotations

import re
from typing import Any

from unmaze.plan.concepts import strip_concept_markup


# Step budget: roughly one step per 150 lines of production code (tests, docs and lockfiles don't
# count), plus a little room for contracts/wiring, clamped to 5..12 steps.
STEP_BUDGET_LINES_PER_STEP = 150
STEP_BUDGET_MIN = 5
STEP_BUDGET_MAX = 12
TINY_STEP_CHANGED_LINES = 12
MAX_STEPS_PER_CHAPTER = 5
DOC_FILE_SUFFIXES = (".md", ".mdx", ".rst", ".adoc")
DOC_DIR_NAMES = {"docs", "doc", "adr", "adrs", "rfcs"}


# Code notes (`diff_highlights`): one idea per note, explained in one sentence (two at most).
NOTE_MAX_BLOCK_LINES = 40
NOTE_MIN_WORDS = 12
NOTE_MAX_WORDS = 60
NOTE_MAX_SENTENCES = 2
NOTE_MAX_TITLE_WORDS = 8


CODE_SPAN_RE = re.compile(r"`[^`\n]*`")
SENTENCE_END_RE = re.compile(r"[.!?](?=\s|$)")


def check_code_note_quality(
    label: str, title: str, explanation: str, ranges: list[tuple[int, int]]
) -> list[str]:
    """A code note covers one idea and says something a reviewer can't read off the code itself."""
    problems: list[str] = []
    span = max(hi for _, hi in ranges) - min(lo for lo, _ in ranges) + 1
    if span > NOTE_MAX_BLOCK_LINES:
        problems.append(
            f"Code Note Check FAILED — `{label}` spans {span} lines (max {NOTE_MAX_BLOCK_LINES}). "
            f"A note covers one idea: split this block where the code changes what it's doing, "
            f"and give each part its own note."
        )
    plain = strip_concept_markup(explanation)
    words = len(plain.split())
    if words < NOTE_MIN_WORDS:
        problems.append(
            f"Code Note Check FAILED — `{label}` says too little ({words} words). Say what the block does in "
            f"plain words AND the part that isn't obvious: why it's written this way, which case it handles, or "
            f"what would break without it."
        )
    elif words > NOTE_MAX_WORDS:
        problems.append(
            f"Code Note Check FAILED — `{label}` runs {words} words (max {NOTE_MAX_WORDS}). Keep it to one "
            f"sentence, two at most; if it needs more, the block holds more than one idea, so split it."
        )
    sentences = len(SENTENCE_END_RE.findall(CODE_SPAN_RE.sub("code", plain.replace("e.g.", "eg").replace("i.e.", "ie"))))
    if sentences > NOTE_MAX_SENTENCES:
        problems.append(
            f"Code Note Check FAILED — `{label}` has {sentences} sentences (max {NOTE_MAX_SENTENCES}). "
            f"Keep one sentence, two at most, or split the block."
        )
    if len(strip_concept_markup(title).split()) > NOTE_MAX_TITLE_WORDS:
        problems.append(
            f"Code Note Check FAILED — `{label}` title is too long; name the idea in at most "
            f"{NOTE_MAX_TITLE_WORDS} words."
        )
    return problems


def hunk_review_kind(hunk: dict[str, Any]) -> str:
    """`test`, `docs`, `generated`, or `code` — only `code` counts toward the step budget."""
    hint = str(hunk.get("category_hint") or "")
    if hint == "test":
        return "test"
    if hint == "generated_or_lockfile":
        return "generated"
    path = str(hunk.get("file_path") or "")
    parts = [seg.lower() for seg in path.split("/")]
    if hint == "docs" or path.lower().endswith(DOC_FILE_SUFFIXES) or any(seg in DOC_DIR_NAMES for seg in parts[:-1]):
        return "docs"
    return "code"


def compute_step_budget(manifest: dict[str, Any]) -> tuple[int, int]:
    """Return `(budget, production_changed_lines)` for the review."""
    prod_lines = sum(
        int(h.get("additions") or 0) + int(h.get("deletions") or 0)
        for h in manifest.get("hunks", [])
        if hunk_review_kind(h) == "code"
    )
    budget = -(-prod_lines // STEP_BUDGET_LINES_PER_STEP) + 3
    return max(STEP_BUDGET_MIN, min(STEP_BUDGET_MAX, budget)), prod_lines


def check_step_budget(
    manifest: dict[str, Any], plan: dict[str, Any], hunk_map: dict[str, dict[str, Any]], errors: list[str]
) -> None:
    steps = [st for st in plan.get("steps") or [] if isinstance(st, dict) and st.get("_slices") is not None]
    budget, prod_lines = compute_step_budget(manifest)
    if len(steps) <= budget:
        return
    has_code = any(hunk_review_kind(h) == "code" for h in hunk_map.values())
    tests_only: list[str] = []
    docs_only: list[str] = []
    tiny: list[str] = []
    for st in steps:
        kinds = {hunk_review_kind(hunk_map[sl["hunk_id"]]) for sl in st["_slices"]}
        changed = sum(len(sl["row_indices"]) for sl in st["_slices"])
        if kinds == {"test"}:
            tests_only.append(st["id"])
        elif kinds == {"docs"} and has_code:
            docs_only.append(st["id"])
        elif changed < TINY_STEP_CHANGED_LINES:
            tiny.append(f"{st['id']} ({changed} lines)")
    big_chapters = [
        f"{ch.get('id')} ({len(ch.get('step_ids') or [])} steps)"
        for ch in plan.get("chapters") or []
        if isinstance(ch, dict) and len(ch.get("step_ids") or []) > MAX_STEPS_PER_CHAPTER
    ]
    hints: list[str] = []
    if tests_only:
        hints.append(f"Fold tests into the step whose code they prove (tests-only steps: {', '.join(tests_only)}).")
    if docs_only:
        hints.append(
            f"Move plans, docs and evidence into `mechanical` groups, which render in the Appendix "
            f"(docs-only steps: {', '.join(docs_only)})."
        )
    if tiny:
        hints.append(f"Merge tiny steps into the neighbour they serve: {', '.join(tiny)}.")
    if big_chapters:
        hints.append(f"Keep chapters to 2–{MAX_STEPS_PER_CHAPTER} steps: {', '.join(big_chapters)}.")
    hints.append("Merge a small `contracts` step (request/response shapes, types) into the `core` step that uses it.")
    errors.append(
        f"Step Budget Check FAILED — {len(steps)} steps for ~{prod_lines:,} changed lines of production code "
        f"(budget: {budget}; tests, docs and lockfiles don't count). Every step should be worth a reviewer's stop:\n"
        + "\n".join(f"  - {h}" for h in hints)
    )
