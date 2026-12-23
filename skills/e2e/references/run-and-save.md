# Run and save the checks

## Step 2 — Run

Start the app with this change's code the way the project notes say, and never take over or
rebuild an environment another worktree or person is using. Tell the user in one line before you
start driving their Chrome.

Run every scenario in `scenarios.md`. Nothing is skipped silently: a scenario that can't run gets
status `skipped` with the reason, and the user is told. If `scenarios.md` has no scenarios, tell
the user and stop.

Never put tokens, cookies, passwords or real customer data in `results.json` or a GIF.

**Preflight, before any runner starts.** Most lost time in a run is a runner finding out halfway
that the app, the data or an account isn't ready. Check it all once:

```bash
python3 "<SKILL_DIR>/scripts/e2e_runs.py" preflight --url <app URL> [--base-url <base version URL>] \
  [--check "<name>=<command that exits 0 only when it's ready>" ...] [--ids <the scenarios to run>]
```

- It proves the app answers and is served from this worktree, and the base version from another
  one. A port another worktree or person holds is a problem to report, never one to take over.
- Add one `--check` for each thing the scenarios' Setup lines need that the project notes say how
  to verify: each seed is loaded, each test account the steps sign in as exists, each flag is set.
- It lists, per browser scenario, the GIF each step must produce and its `before` (`reuse` when
  the "before" GIFs already show this base commit, else `record`).

Fix everything it reports, then run it again, before starting any runner.

**Seeds and order.** Read every scenario's Setup once and group the scenarios by the data they
need. Load each seed once, before the first scenario that uses it, never per scenario. A scenario
whose Setup changes shared data or services mid-run (rewrites rows other scenarios read, pauses a
service, flips a flag) runs alone, after the scenarios it would disturb, and restores what it
changed.

**Two lanes at once.** Chrome records one GIF per tab group, and every subagent of this
conversation shares that group, so two browser runners at once would mix their recordings:
browser scenarios run one at a time. Scenarios that need no Chrome don't have to wait for them:

- **Browser lane:** one scenario at a time (below).
- **API and job lane:** at the same time, one background subagent (Agent tool, `run_in_background`,
  a fast model) runs every api and job scenario in plan order, with the same notes and rules.
  A scenario that runs alone, or that changes data a browser scenario in the queue reads, waits
  and runs between browser scenarios instead.

- **Browser, one scenario per subagent:** the browser work is the most expensive part of a run,
  because every screenshot and page read stays in the context that does it. Run each browser
  scenario in its own fresh subagent (Agent tool, a fast model such as Sonnet), one at a time.
  Give it the scenario block from `scenarios.md`, the project notes, the app URL, `$E2E_DIR`, the
  GIF names from the preflight and the steps below, and take back only each step's status, what
  it saw in one line, and the GIF paths. Don't drive Chrome from the main conversation.

  For each step, in the user's Chrome through the Claude in Chrome tools:
  1. Start a GIF recording with `gif_creator`, then `computer` `wait` 0.3 seconds for the first
     frame, and do the action. The recording takes a frame on each click, key, navigation and
     wait; a screenshot or a JavaScript call may add none. Take a screenshot (`scale: 0.5`) only
     to look at the page.
  2. Once the result is on screen, `computer` `wait` 0.3 seconds: the review guide reuses this
     frame, without marks, as its screenshot. Then draw the red marks on the spot the step's "Look at" names: run the text of
     `<SKILL_DIR>/scripts/mark.js` once per page load with the JavaScript tool, then call
     `__unmazeMark([{ sel: "<css selector>", label: "<2–4 words>" }])` (or `{ text: "<exact
     visible text>" }` when there is no stable selector). Then `computer` `wait` 0.3 seconds, so
     the last frame shows the marks. The script puts each label on empty space by itself, or uses
     numbers when there is none (the guide then lists the words under the recording). Keep the JSON
     it returns for the next step. `"covers": true` means even a number hides something: mark fewer
     things and call it again.
  3. Stop the recording, export it with `download: true` and filename
     `<scenario-id>-step<N>.gif`, `clear` the frames, and call `__unmazeUnmark()`. Move the GIF
     into `media/` with the JSON from step 2, exactly as it came, so the guide knows where the
     marks are instead of guessing:

     ```bash
     python3 "<SKILL_DIR>/scripts/e2e_runs.py" take-gif <scenario-id>-step<N>.gif --marks - <<'MARKS'
     {"drawn":1,"numbered":false,"marks":[{"kind":"box","x":10,"y":5,"w":30,"h":6,"label":"Amount left"}]}
     MARKS
     ```

  Judge the result by reading only the part of the page under test (`find`, or `read_page` with a
  `ref_id`), not the whole page and not the picture alone. A browser step is `pass` only when its
  GIF is in `media/`. If Claude in Chrome isn't connected, ask the user to connect it; meanwhile
  run the other scenarios.

  Each tool call is a round trip: send the calls you can already predict together in one
  `browser_batch` (for example start, wait and the action; or stop, export, clear and unmark).
  When the scenario is done, check its GIFs and re-record any step `gifs` lists as missing before
  returning, so no step comes back without its recording. `without_marks` lists recordings taken
  without `--marks`; record those again too:

  ```bash
  python3 "<SKILL_DIR>/scripts/e2e_runs.py" gifs <scenario-id>
  ```
- **Before vs after (`Compare: yes`):** when the preflight says `before: reuse`, the "before" GIFs
  (and the `before_note` of steps without one) already show this base version: keep them. When it
  says `record`, after the scenario passes, run the same steps with the same marks on the base
  version of the app and save them
  as `<scenario-id>-step<N>-before.gif`, then record which base commit they show:

  ```bash
  python3 "<SKILL_DIR>/scripts/e2e_runs.py" before-done <scenario-id> --base-sha <preflight base_sha>
  ```

  The project notes say how to run the base version (for example a second worktree at the base
  commit on another port). If they don't, or it can't start, give each step a `before_note` saying
  why instead of a GIF.

  Once all `Compare: yes` scenarios have their before and after GIFs in `media/`, merge them into
  frame-synced side-by-side comparison GIFs, each side at its recorded size (requires `ffmpeg`; if `ffmpeg` isn't installed, the
  command reports `"ffmpeg": false` and the board falls back cleanly to an interactive compare card):

  ```bash
  python3 "<SKILL_DIR>/scripts/e2e_runs.py" combine
  ```

  Keep the separate `-before.gif` files in `media/` so future reruns can still reuse them via
  `before.json`.
- **API:** call the real local endpoint the way the project notes say. Save the request, without
  any token, and the full response.
- **Job:** trigger the real job on the local stack, wait for it to finish, then check the data it
  wrote and its logs. Save what you ran and what you checked.
- **Check the truth:** when the scenario names a query or log to check, run it after the steps and
  put the command and its output in the last step's `response`; if it disagrees with what the
  screen showed, that step fails.
- **A scenario about old behavior:** compare against a running base-branch app only when the
  project notes say how to run a second copy (for example a separate worktree and port). Otherwise
  check every control, field and request parameter the base code has (`git show <base>:<path>`)
  against this branch's screen, and say which way you compared in the step's `expected`. Any
  difference the ticket doesn't ask for: stop and ask the user, unless a calling skill said to note
  it and keep going.
- **A scenario about scale:** time the query or job cold, read its query plan, and record both in
  the step's `response`.

## Step 3 — Save

Write `$E2E_DIR/results.json` in the format of `<SKILL_DIR>/../unmaze/references/e2e-results.md`:
`tested_sha` is `git rev-parse HEAD`, `uncommitted_changes` is `true` when `git status --porcelain`
printed anything when the run started or ended, `environment` names the app URL, accounts and
browser you actually used, each scenario keeps its id, title, why, kind and files from
`scenarios.md`, each browser step's `gif` is `media/<scenario-id>-step<N>.gif`, and each step
carries its `look_at` and `dont_miss` from the plan. A `Compare: yes` scenario gets
`"compare": true`, with `compare_gif` (`media/<scenario-id>-step<N>-compare.gif`, when `combine`
produced it—halving uploads and locking before/after playback in sync) or `before_gif`
(`media/<scenario-id>-step<N>-before.gif`) / `before_note` on its steps. Then check it:

```bash
python3 "<SKILL_DIR>/scripts/e2e_runs.py" check
```

It holds the run to the plan (every planned scenario is there, with the same kind) and to its own
claims (a passing browser step has its GIF, a passing api or job step has its response). Fix any
structural issues it reports in `results.json` until it passes.

## Step 4 — Resolve failures before any review board

A failing end-to-end check means the change is **not ready for review**. `build_artifact.py` rejects
any `results.json` with a `fail` scenario or step, and a published board must never be refreshed
while any scenario is failing.

If any scenario failed:

1. **Diagnose the root cause** before changing anything:
   - **Clear bug in this change** (code contradicts the ticket, the user's request, or breaks old
     behavior): fix the code yourself (and add or update unit tests when useful), rebuild or restart
     the local app so it serves the fix, and run [the rerun flow](rerun.md) until every failing
     check passes with fresh evidence.
   - **Local setup or environment issue** (stale build, seed from the project notes not loaded,
     flaky wait): fix it yourself when safe and documented in the project notes, then rerun. If it
     needs credentials, secrets, external services or manual setup you can't do, **ask the user**
     and wait before continuing.
   - **Ambiguous requirement or possible wrong expectation in `scenarios.md`**: never guess and
     never hand-edit `scenarios.md`. Ask the user whether the code should change or the current
     behavior is intended. If the user confirms the behavior is intended, re-run Step 1 (the
     isolated QA planner) with that clarification so `scenarios.md` updates cleanly, then rerun.
2. **Guardrails:**
   - Never edit `scenarios.md` yourself to weaken a step or drop a failing scenario.
   - Never relabel a failing scenario as `skipped` to get past the failure gate (`skipped` is
     strictly for legitimate external or unsupported environment limits where the check could not
     run at all).
   - Cap autonomous fix-and-rerun loops at **3 attempts per failing scenario**. If it still fails
     (or needs a risky design decision), stop and ask the user with the exact failure evidence and
     what you already tried.

Once **zero scenarios are failing** (every scenario is `pass`, or legitimately `skipped` with a
documented external limit), report to the user: one table of scenario, how tested (browser, API,
job), PASS/SKIPPED and proof (GIF or response), then the variants the code branches on, any checks
flagged as better suited to unit or component tests, and what was not tested end to end.

`/unmaze` picks these passing results up on its own for the branch's review guide. Only when zero
scenarios failed: if a guide is already published for this branch, refresh it now with these
results, without running the checks again during that refresh.
