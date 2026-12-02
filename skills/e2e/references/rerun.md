# Run the saved checks again

Any later session can repeat the checks without this conversation. See where they stand:

```bash
python3 "<SKILL_DIR>/scripts/e2e_runs.py" status
```

A rerun pays only for what the new commits can change: first by file, then by behavior.

1. Find the saved scenarios whose files changed:

   ```bash
   python3 "<SKILL_DIR>/scripts/e2e_runs.py" affected --since <tested_sha>
   ```

   When `only_tests_or_docs` is true, run nothing, only update `tested_sha`, and say so in
   `summary`. Scenarios in `keep` carry over: no file they exercise changed.
2. Follow [the QA planning brief](qa-plan.md) with Range `<tested_sha>..working tree`, the existing scenario titles, and the
   `rerun` scenarios filled in as "Saved scenarios this range may affect":

   ```bash
   python3 "<SKILL_DIR>/scripts/e2e_runs.py" blocks <the rerun ids>
   ```

   Save its whole answer to `$E2E_DIR/rerun-answer.md`. Insert its `###` scenarios word for word at
   the end of `## Scenarios` in `scenarios.md`, and its lines under the matching `## Variants…` and
   `## Not tested…` headings. Change nothing else.
3. Turn the planner's "Run again or keep" into the run list:

   ```bash
   python3 "<SKILL_DIR>/scripts/e2e_runs.py" triage --since <tested_sha> --answer "$E2E_DIR/rerun-answer.md"
   ```

   It writes `rerun.json`: `run` (the scenarios to run again, plus every new one), and `keep`,
   each with why it carries over. A scenario the planner didn't decide runs again.
4. Make sure the app runs the commit you are testing, then run the `run` scenarios as in [Step 2](run-and-save.md#step-2--run),
   starting with the preflight (`--ids` with the `run` list). Copy each kept scenario's result
   and GIFs over unchanged, and put the triage's `carried_note` in `summary`.
5. Rewrite `results.json` and check it as in [Step 3](run-and-save.md#step-3--save). Report each new FAIL or `skipped` scenario to
   the user.
