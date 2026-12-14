---
name: e2e
description: Tests a PR or branch end to end the way a senior QA engineer would, so its unmaze review guide can show what was proven. A fresh, isolated QA subagent plans the scenarios from the diff, the ticket and the code; Claude then runs every scenario itself on the locally running app (in the user's Chrome when a screen shows the result, through the real API or background job when nothing on screen does), records a GIF of each browser step, and saves the scenarios and results per branch so later sessions can run them again. It never adds committed tests. Use when asked to "test this PR end to end", "e2e test this change", "QA this branch", "/unmaze:e2e", or before an unmaze review guide that should show tested results.
argument-hint: "[--rerun] [notes on how to run the app]"
license: MIT
compatibility: Requires Python 3.9+ and git, the Claude in Chrome extension for browser scenarios, and gh for GitHub PRs.
metadata:
  author: t10ko
  version: "0.20.0"
---

# unmaze:e2e — Test the Change Like a Senior QA, Then Show It

Four steps, in order:

1. **QA plan.** A fresh QA subagent plans a lean set of high-risk, cross-layer user journeys (skipping unit-testable micro-checks).
2. **Run.** Claude runs every scenario itself on the local app and records what happened.
3. **Resolve failures.** Any failing check means the change isn't ready for review: fix clear bugs or local setup issues yourself and rerun until green, asking the user when requirements are ambiguous or manual setup is needed.
4. **Save.** Only runs with zero failures go into `/unmaze` for its "Tested end to end" section (`build_artifact.py` rejects failing E2E results).

These checks are for the review. Never add them to the repo's test suites or commit them anywhere.

User arguments (if any): `$ARGUMENTS`

Resolve `<SKILL_DIR>` as the directory containing this `SKILL.md` file.

## Saved checks

Each branch's checks live in one folder inside the git directory, so they are never committed and
any later session can run them again:

```bash
E2E_DIR="$(python3 "<SKILL_DIR>/scripts/e2e_runs.py" dir)"
```

On a detached HEAD (for example mid-rebase), add `--branch <the branch name>` to every `e2e_runs.py`
call in this skill.

- `scenarios.md`: the QA plan, with steps exact enough to repeat without this conversation.
- `results.json`: the latest run, in the format of `<SKILL_DIR>/../unmaze/references/e2e-results.md`.
- `media/`: one GIF per browser step.
- `before.json`: which base commit each scenario's "before" GIFs show, so reruns keep them.
- `preflight.json`, `rerun.json`: the last preflight, and the last rerun's run/keep decision.

Only the QA subagent writes `scenarios.md`: never edit a step or its Expected yourself, least of
all to make a run pass, and never mark a failing check `skipped` to bypass the failure gate. When
the requirements change (the user answers a question, clarifies intended behavior, or the ticket
moves), run Step 1 again and replace `scenarios.md` and the old GIFs.


For `--rerun`, follow [Run the saved checks again](references/rerun.md).

## Project notes

Gather how to run and test this project before planning, and pass the same notes to the QA
subagent and to yourself in Step 2:

- Notes the user or a calling skill gave in the arguments.
- The repo's own context: `AGENTS.md`, `CLAUDE.md`, the README and any local-development docs.
- `unmaze-e2e.md` at the repo root or under `.claude/`, if the project keeps one.

They should say how to start the app locally, its URL, how to sign in (test accounts), how to
call its APIs and trigger its jobs, which data is safe to record, any rules about shared local
environments, and how to run the version before this change next to it (for example a second
worktree at the base commit on another port) for the before/after recordings. If you can't work out how to start the app, ask the user before planning.


## Fresh run

1. [Plan the QA scenarios](references/qa-plan.md). Give the isolated QA subagent the brief and keep its scenario wording for the run.
2. [Run and record the scenarios](references/run-and-save.md). Start with the preflight, then run browser scenarios one at a time alongside independent API and job checks. Record both versions for scenarios marked `Compare: yes`.
3. Resolve any failing scenarios before finishing, following the resolve-and-rerun procedure in the same reference (fix clear bugs or local setup issues autonomously and rerun; ask the user on ambiguity or missing credentials/services).
4. Follow the save procedure in the same reference. Validate the results against the saved plan, confirm zero failures before refreshing any review board, and report each outcome and its evidence.
