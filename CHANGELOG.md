# Changelog

## 0.23.0 — Pictures large enough to read

Before/after recordings and screenshots now open large, and each side can be looked at alone and up close.

- **Before or After alone:** every before/after card has four choices: `Slider`, `Side by side`, `Before` and `After`. The zoom view has the same four, so a reader can flip between the two versions up close, and clicking one side opens that side.
- **Large from the start:** wide screens no longer start side by side at half size. Matching pictures start in the slider; recordings that aren't frame-synced start on `After`.
- **Joined recordings keep their size (`e2e_runs.py combine`):** each side used to be shrunk to 640 px; now it keeps its recorded size, up to 1600 px. The build warns about a joined recording smaller than its originals: run `combine` again and rebuild.
- **Zoom in further:** the zoom view fits the picture to the window, and `Zoom in` (or a click on the picture) goes past it, with scrolling. Red marks stay in place on pictures taller than the window.
- **More room for recordings:** "Tested end to end" and "Before vs after" use the full window width, the player gets about two thirds of a check, and a step with only one recording shows it at full width.
- **Larger gallery slides, and a zoom for the "How the parts connect" diagram.**

## 0.22.0 — Red marks that never hide the picture

Red marks on screenshots and recordings now stay off the text and controls a reviewer needs to see, and every picture carries one set of marks.

- **Labels sit on empty space:** the board reads each screenshot's pixels and puts every label on the closest empty spot next to its mark, with a short line when that spot isn't right beside it. Labels no longer cover text, icons or another mark.
- **Numbers when there's no room:** a picture too full for its labels gets small numbered dots, with the words listed below it, in the zoom view and under each side of a before/after card.
- **Thin outlines that hug the element:** outlines are thinner and move off nearby text instead of cutting through it.
- **Recordings follow the same rules (`mark.js`):** labels in GIFs avoid the page's real text, pictures and controls, marks show above open dialogs, and a later mark can't scroll the page under an earlier one.
- **One set of marks per picture:** `take-gif --marks` saves where each mark is, and `extract-frames` exports the frame *before* the marks were drawn together with those exact places as `annotations`. Pictures that only exist with marks use `"marks_in_picture": true`; adding a second set is an error.
- **Build check:** `build_artifact.py` exits with code `2` when even a number would hide something, and warns when it can't read a picture's pixels (non-PNG pictures need `ffmpeg`).
- **Works on Python 3.9 again:** one line added in 0.21.0 needed Python 3.12 and stopped the build on older versions.

## 0.21.1 — Steady screenshot carousel

Picking a slide in a review board's screenshot carousel now swaps it in place, so the page, the carousel and its thumbnail strip stay where the reader left them.

- **No scrolling on a slide change:** the carousel shows only the chosen slide instead of sliding a scrolling track to it. The old track measured each slide from the wrong edge, so a click scrolled past the chosen slide and snapped back.
- **Thumbnail strip stays put on a click:** clicking a thumbnail, even one cut off at the strip's edge, no longer shifts the strip under the pointer; arrow keys, previous/next and swipes still bring a cut-off thumbnail into view.
- **Swipe still steps one slide** on touch screens, and a drag that starts on the before/after wipe stays with the wipe.

## 0.21.0 — Interactive Before/After compare slider, synced composite E2E GIFs, and frame reuse

Before-vs-after screenshots and end-to-end recordings now combine into cleaner, synchronized comparisons with unified zoom and half the comparison GIF uploads.

- **Interactive Before/After screenshot compare card:** Every `before` + `after` screenshot pair now renders inside one full-width compare card with a native range wipe slider (keeping crisp red SVG annotations clipped cleanly to each side), a one-click `Slider` / `Side by side` toggle, and a `Zoom ⤢` modal where the interactive slider keeps working live—with zero duplicated image data in the HTML.
- **Frame-synced composite Before/After E2E GIFs (`e2e_runs.py combine`):** Optional `ffmpeg` support merges each compared step's before and after GIFs into one frame-synced side-by-side `compare_gif` (padding shorter clips cleanly so loops stay locked together). When present, `build_artifact.py` uploads only that single combined GIF—cutting comparison uploads in half—and plays it in both **Tested end to end** and **Before vs after**.
- **Pure-Python fallback compare viewer:** When `ffmpeg` is unavailable or legacy `results.json` files list separate `before_gif` and `gif` files, the board automatically pairs them inside the unified `Slider` / `Side by side` + `Zoom ⤢` compare card.
- **Reuse saved E2E frames for review screenshots (`e2e_runs.py extract-frames`):** `/unmaze` can now pull resting before/after PNG frames straight from saved `unmaze:e2e` recordings instead of launching Chrome a second time.

## 0.20.0 — Leaner E2E QA planning and zero-failure review boards

`/unmaze:e2e` now focuses strictly on high-risk, cross-layer user journeys instead of unit-test-style micro-checks, resolves failures before finishing, and `build_artifact.py` guarantees failing end-to-end checks never appear on a review board.

- **Only-E2E boundary gate & existing-test awareness:** The isolated QA planner inspects existing unit, component, and integration tests first, requires every E2E scenario to cross a real system boundary, and routes pure math, formatting, or isolated visibility checks into a dedicated `Better suited to unit or component tests` section (highlighting both already-covered checks and missing unit tests).
- **Stateful user journeys & self-pruning pass:** Related assertions sharing setup, role, and seed are packed into continuous multi-step user flows instead of one scenario per check, mandatory screen-plus-API duplication is removed unless the API enforces behavior the UI hides, `Compare: yes` is reserved for 1–3 flagship visual deltas, and a final merge-and-prune pass keeps plans tight (typically 2–6 focused scenarios).
- **Resolve-first failure loop:** Failing E2E checks now block review publication and trigger an autonomous triage, fix, and rerun loop (capped at 3 attempts per failing check) for clear bugs and safe local setup issues, while escalating ambiguous requirements or missing credentials to the user and forbidding direct edits to `scenarios.md` or relabeling failures as `skipped`.
- **Hard no-failure board gate & failure-proof reruns:** `build_artifact.py` and `board_registry.py share-blurb` now reject any `results.json` containing a failed scenario or failed step with exit code `2` (while still allowing documented external `skipped` checks), `e2e_runs.py affected` and `triage` always re-run previously failed scenarios regardless of changed files or planner keep verdicts, and dead failure-badge rendering was removed from the review board.

## 0.19.0 — Visual signature, three switchable themes, and shareable board URLs

Every review guide now carries an unmistakable `unmaze` identity—replacing legacy GitHub Dark colors—while remembering each reviewer's preferred theme across different boards and preserving deep links across reloads.

- **Three switchable reviewer themes:** Switch between **Obsidian** (default warm dark with amber thread), **Carbon** (precision dark with cyan-teal path), and **Paper** (warm light editorial with vermilion thread) from the top bar. The choice is saved globally in browser `localStorage` (`unmaze-theme`), applied before first paint with zero flash, and synced across tabs and future boards on the same origin.
- **Solved-maze brand mark, favicon, and reading thread:** Added the geometric solved-maze emblem beside the wordmark (matching each theme's accent), embedded it as every board's inline SVG favicon, and connected sidebar chapters and steps along a vertical reading-progress thread.
- **URL hash state & overview visual gallery:** Deep-link directly to any step, gallery slide, area filter, E2E check, before/after comparison, or approvals panel (`url-state.js`), with interactive overview visual galleries that jump straight to the matching step.
- **Upgraded live demo site & zero-spy attribution:** Added an inline one-click copy-install dialog (Claude Code plugin, `npx skills`, and team `.claude/settings.json`), optional cookie-free analytics flags (`--goatcounter` / `--cf-beacon`) for the public demo site only, a Warm Obsidian + Amber `og-preview.png` share card, and plain clickable `Made with unmaze` links routed cleanly to the live demo.
- **2026 README positioning & feedback form:** Reframed copy for any medium or large AI-written change nobody typed by hand, added 2026 research proof (Anthropic, LinearB, Microsoft Research & CMU), a three-role quick-start table, and a GitHub feedback issue form.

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
