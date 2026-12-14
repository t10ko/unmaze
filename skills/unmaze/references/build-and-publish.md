# Compile and publish the board

## Step 6: Compile & Verify 100% Diff Coverage + Visual Grounding + Two-Sweep Pipeline

```bash
python3 "<SKILL_DIR>/scripts/build_artifact.py" \
  --manifest "$WORK_DIR/diff-manifest.json" \
  --plan "$WORK_DIR/plan.json" \
  --assets-dir "$WORK_DIR" \
  --out "$WORK_DIR/unmaze-review.html" \
  --markdown-out "$WORK_DIR/unmaze-review.md"
```

For a GitHub PR, `parse_diff.py` also saves `pr-activity.json` (reviews, approvals, checks, comment threads, and the CODEOWNERS file at the PR's base with the members of each owning team, via `gh`) next to the manifest, and `build_artifact.py` picks it up on its own; pass `--no-github-activity` to `parse_diff.py` to skip it. When the build prints a `capabilities=` line, keep it for publishing.

**End-to-end results (optional):** first see whether the `unmaze:e2e` skill saved checks for this branch:
```bash
python3 "<SKILL_DIR>/../e2e/scripts/e2e_runs.py" status --sha <the commit the board is built from>
```
For a PR that isn't checked out here, add `--branch <its head branch>`. If the command fails (not a git repo, a detached HEAD, or no e2e skill installed), skip it. When its `results` isn't `null`, check `has_failures` (or `counts.fail > 0`) first: **failing end-to-end checks mean the change is not ready for review**, and `build_artifact.py` refuses any results file with a `fail` scenario or step (`exit 2`). If any check failed and this branch is checked out here, stop building the board and resolve the failures through `unmaze:e2e` (fixing clear bugs or local setup issues yourself and rerunning, or asking the user when requirements are ambiguous or manual setup is needed) until zero scenarios fail; if the PR isn't checked out here, stop and tell the user that failing E2E checks must be resolved before publishing a review guide. When zero scenarios failed and `stale` is `true`, the checks ran on an older commit: run `unmaze:e2e --rerun` first, so the guide shows results for the latest commit. Don't rerun when `unmaze:e2e` itself sent you here, or when the PR isn't checked out here: use the passing file as it is (the board warns that the checks are older) and tell the user that `/unmaze:e2e` from a checkout of that branch refreshes them. Uncommitted changes alone never call for a rerun; the section already says "plus uncommitted changes". For a results file from anywhere else (format: `<SKILL_DIR>/references/e2e-results.md`), use its path (it must also have zero failing scenarios or steps). Then add `--e2e-results <path/to/results.json> --asset-urls "$WORK_DIR/asset-urls.json"` to the command. The board gets a "Tested end to end" section, a pill in the Overview and a sidebar entry. Step GIFs are never embedded: a GIF with no URL in `asset-urls.json` yet (a missing file means none) shows a placeholder, and the build prints an `e2e-uploads=` line listing the files to upload in Step 7. To look at a board from disk before publishing, `--inline-gifs` embeds the GIFs instead; never publish a board built that way.

If `build_artifact.py` exits with code `2` (unclaimed/overlapping hunk lines, too many steps for the step budget, missing ship facts, a missing diagram decision or an ungrounded/unneeded diagram, missing red-marked screenshots, skipped Sweep 1/Sweep 2, a broken end-to-end results file, or schema error), fix the reported issue and re-run until `✓ Verified 100% diff coverage` succeeds.

---

## Step 7: Publish Artifact & Present Concise Summary

1. **Publish via Claude Code `Artifact` tool (Primary):** Read `$WORK_DIR/unmaze-review.html` and invoke the `Artifact` tool so the user receives a live shareable `claude.ai/code/artifact/...` URL. When the build printed a `capabilities=` line (the board is about a GitHub PR, has step GIFs, or both), pass that object as the publish's `capabilities` on the **first** publish: its `mcp` part lets viewers who have a claude.ai connector named "GitHub" get live reviews, checks and comments and comment from the board, its `db` part lets open boards pick up a fresher GitHub snapshot without a republish (see "Refresh only the GitHub snapshot"; everyone reads it, only editors write it), and its `assets` part lets the board show uploaded GIFs. If the publish is refused because of the `mcp` part, publish again without it (keep `db` and `assets` when they're there): the board still shows the saved snapshot and says it isn't connected. Tell the user in one line that the board shows a GitHub snapshot, and that live updates need a claude.ai connector named "GitHub" (GitHub's MCP server, `https://api.githubcopilot.com/mcp/`) that an org Owner adds once on Team and Enterprise plans; the board's GitHub panel lists the steps. Sharing is one click: a board starts private, so remind the user once, after its first publish, to share it with their team in claude.ai; every later republish to the same URL keeps that sharing.
   - **When the build printed an `e2e-uploads=` line** (step GIFs not uploaded yet), right after that first publish:
     1. Upload the listed files to the board with the `Artifact` tool (`action: "publish"`, `url`: the board, `asset: true`, `file_paths`: up to 25 files per call).
     2. Save each file's URL from the result, keyed by the file's sha256, merging with what's already saved:
        ```bash
        python3 "<SKILL_DIR>/scripts/e2e_results.py" record-urls --asset-urls "$WORK_DIR/asset-urls.json" \
          "<file-1>=<url-1>" "<file-2>=<url-2>"
        ```
     3. Rebuild exactly as in Step 6 (with `--asset-urls "$WORK_DIR/asset-urls.json"`) until no `e2e-uploads=` line is printed, then republish to the same `url` without `capabilities`.
2. **Remember the board for automatic refreshes:** right after publishing, record it so later pushes keep it fresh at the same URL:
   ```bash
   python3 "<SKILL_DIR>/scripts/board_registry.py" record --work-dir "$WORK_DIR" --url "<artifact-url>"
   ```
   The board is keyed by the PR's head branch. Tell the user in one line that the board now refreshes itself after each push, and that `board_registry.py pause` turns that off.
3. **Local Fallback:** Include `$WORK_DIR/unmaze-review.html` (and `$WORK_DIR/unmaze-review.md`), opening locally only if `Artifact` is unavailable or `--open` was passed.
4. **Ready-to-paste PR blurb & Low-Load Chat Summary:** Generate a copy-ready PR description snippet with:
   ```bash
   python3 "<SKILL_DIR>/scripts/board_registry.py" share-blurb --work-dir "$WORK_DIR" --url "<artifact-url>"
   ```
   (add `--e2e-results <path>` when end-to-end results were included). Give a 1-sentence BLUF, a compact chapter/step table, top risks/gaps, the Artifact link, and that fenced Markdown snippet so the author can paste it straight into their PR description or comment.
