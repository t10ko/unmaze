# Changelog

## 0.18.0 — Faster E2E reruns

`/unmaze:e2e --rerun` pays only for what the new commits can change, and proves it the same way: the same plan, the same results file, a GIF for every browser step.

- **By behavior, not just by file:** the QA planner says, for each saved check whose files changed, whether the new commits can change anything its steps do or show. A check it keeps carries over with that reason in the summary; anything it doesn't decide runs again.
- **Preflight:** one command, before any runner starts, proves the app port is served from this worktree and the base version from another, runs the project's own readiness checks (seed loaded, test users exist, flags set) and lists the GIF every browser step owes.
- **"Before" GIFs carry over** while the base commit and the scenario's steps stay the same.
- **No step comes back without its GIF:** a runner checks its GIFs before it returns, frames come from short waits (a screenshot may add none), and calls it can predict go out together in one browser batch.
- **API and job checks run in a background lane** while the browser checks run.

Measured on a real pull request with 22 saved checks (2026-12-01):

| What | Before | After |
| --- | --- | --- |
| One 10-step browser check with before/after, run again | 8.3 min, 304 browser actions (before GIFs recorded again, one step re-recorded) | 3.3 min, 42 browser actions ("before" carried over, no re-recording) |
| Checks rerun after one small commit | 6 (by file) | 4 (the planner kept 2, each with a reason; about 1.5 min of planning) |
| A rerun where most behaviors really changed | 14 | 13 (behavior rarely beats file matching there) |
| API checks of a 104-minute rerun | 7.7 min in line with the browser checks | beside them (a 6.1-min check that pauses a shared service still waits its turn) |
| Preflight | problems found mid-run | 0.5 s before any runner starts |

Two ideas were tried and measured, and left out:

- **Two browser runners at once:** Chrome keeps one GIF recording per tab group, and every subagent of a session shares that group, so a click in one tab landed in the other tab's recording. Browser checks stay one at a time.
- **Replaying saved steps without reasoning:** the replay of the same 10-step check passed but took 4.6 min, against 3.3 min for a full run that batches its browser calls.
