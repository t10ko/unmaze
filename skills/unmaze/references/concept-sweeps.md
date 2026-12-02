# Link concepts in the written review

## Step 4: Sweep 1 — Cold-Reader Candidate Extraction & Filtering From the Written Text

Do **NOT** guess `concepts[]` during drafting (`Step 3` can leave `"concepts": []` empty)! Instead, extract candidates **from the finished casual text** with cold eyes, then filter down to only real concepts worth explaining:

1. **Dump ONLY the written prose slots** (no code diffs, no explanations):
   ```bash
   python3 "<SKILL_DIR>/scripts/concept_sweep.py" dump-prose --plan "$WORK_DIR/plan.json" > "$WORK_DIR/prose-dump.json"
   ```
2. **Run a Cold-Reader Subagent (Prose-Only, Zero Code Bias):** Pass **ONLY** `$WORK_DIR/prose-dump.json` (never the raw diff or repo files!) to a lightweight `Agent`/`Task` subagent on a small model (`model: haiku`; it only reads prose) (or cold-reader pass) to write `$WORK_DIR/concept-candidates.json` with `"candidates": [...]`:
   - Pull out every unfamiliar or domain-specific term/phrase in the text—both **brand-new things introduced by this task** (`"origin": "introduced"`) and **existing repo/product concepts** (`"origin": "existing"`).
   - Explicitly judge every candidate with boolean `"keep": true` or `"keep": false` + `"reason"`: keep **only real task/product/repo concepts (`4..10` items)** a reviewer genuinely benefits from clicking, and mark generic tech words (`Express`, `Postgres`, `HTTP 400`, `Promise`) or self-explanatory words `"keep": false`.
3. **Validate & save the filtered shortlist:**
   ```bash
   python3 "<SKILL_DIR>/scripts/concept_sweep.py" save-candidates \
     --plan "$WORK_DIR/plan.json" \
     --candidates "$WORK_DIR/concept-candidates.json" > "$WORK_DIR/sweep2-input.json"
   ```

---

## Step 5: Sweep 2 — Repo-Grounded Concept Explanations & Semantic Linking

Now switch back to **full repository + diff context** (`Read` / `Grep` + `$WORK_DIR/hunks-readable.txt`) so zero concept explanations are guessed from prose:

1. Read `$WORK_DIR/sweep2-input.json`. For **every** confirmed concept in `confirmed_concepts_to_explain_in_sweep_2`:
   - Verify the real owning file, callers, sync vs. async execution, edge cases, and PR impact in the codebase/diff.
   - Write `"concepts": [...]` **super casually** (`id`, `term`, `origin`, `file`, `what_it_is`, `how_it_works` bullets, `pr_impact`, `related_steps`)—accurate engineering facts, zero fairy-tale metaphors.
2. Walk `prose_slots` top-to-bottom and write `"rewrites": { ... }` wrapping `[[concept-id|exact phrase in text]]` **every time any confirmed concept is talked about** across `overview`, `chapters`, `steps`, `points`, `table`, `visuals[*].caption`, `diff_highlights`, `callouts`, and `untested_gaps`—including indirect casual phrasing (`[[claimed-lease|its 60s timer ran out]]`, `[[idempotency-store|frees the lock]]`), while skipping generic English coincidences (*"as a rule"*, *"not an issue"*). Link each concept **once per step** (its first mention there); the builder renders later mentions in the same step as plain text anyway. **Never link a vague phrase** like *"the report"*, *"the key"* or *"it"*—link a phrase that names the thing (*"the Impact Report tab"*), or leave it unlinked; `apply` rejects vague links.
3. **Apply Sweep 2** (verifies Sweep 1 ran, verifies every confirmed concept has a grounded explanation, validates all slot paths & `[[...]]` links, and marks `"concept_sweep_completed": true`):
   ```bash
   python3 "<SKILL_DIR>/scripts/concept_sweep.py" apply \
     --plan "$WORK_DIR/plan.json" \
     --patch "$WORK_DIR/concept-links.json"
   ```
