# Run the saved checks again

Any later session can repeat the checks without this conversation. See where they stand:

```bash
python3 "<SKILL_DIR>/scripts/e2e_runs.py" status
```

A rerun pays only for what the new commits can change: first by file, then by behavior.

1. Find the saved scenarios whose files changed (or that failed on the last run):

   ```bash
   python3 "<SKILL_DIR>/scripts/e2e_runs.py" affected --since <tested_sha>
   ```

   Previously failed scenarios always land in `rerun`, even when their files didn't change. When
   `only_tests_or_docs` is true and `rerun` is empty, run nothing, only update `tested_sha`, and
   say so in `summary`. Scenarios in `keep` carry over: they did not fail and no file they exercise
   changed.
2. Follow [the QA planning brief](qa-plan.md) with Range `<tested_sha>..working tree`, the existing scenario titles, and the
   `rerun` scenarios filled in as "Saved scenarios this range may affect":

   ```bash
   python3 "<SKILL_DIR>/scripts/e2e_runs.py" blocks <the rerun ids>
   ```

   Save its whole answer to `$E2E_DIR/rerun-answer.md`. Insert its `###` scenarios word for word at
   the end of `## Scenarios` in `scenarios.md`, and its lines under the matching `## Variants…`,
   `## Better suited…` and `## Not tested…` headings. Change nothing else.
3. Turn the planner's "Run again or keep" into the run list:

   ```bash
   python3 "<SKILL_DIR>/scripts/e2e_runs.py" triage --since <tested_sha> --answer "$E2E_DIR/rerun-answer.md"
   ```

   It writes `rerun.json`: `run` (every previously failed scenario, every affected scenario to run
   again, plus every new one), and `keep`, each with why it carries over. A scenario the planner
   didn't decide—or any scenario whose last run failed—runs again.
4. Make sure the app runs the commit you are testing, then run the `run` scenarios as in [Step 2](run-and-save.md#step-2--run),
   starting with the preflight (`--ids` with the `run` list). Copy each kept scenario's result
   and GIFs over unchanged, and put the triage's `carried_note` in `summary`.
5. Rewrite `results.json` and check it as in [Step 3](run-and-save.md#step-3--save). If any scenario
   failed, resolve it through [Step 4](run-and-save.md#step-4--resolve-failures-before-any-review-board)
   before refreshing or building any review board.
