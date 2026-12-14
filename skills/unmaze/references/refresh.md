# Refresh a published board

The plugin's hook watches `git push` (and session start). When the branch moved past the commit a published board was built from, it tells you to refresh—**do it right away, without waiting for the user to ask for `/unmaze`**, then carry on with what you were doing.

1. **Find the board:** `python3 "<SKILL_DIR>/scripts/board_registry.py" status` prints `url`, `work_dir`, `built_sha`, `current_sha` and `refresh_args`. Set `WORK_DIR` to its `work_dir`. If no board is recorded, follow the new-board workflow in [SKILL.md](../SKILL.md).
2. **Re-parse the same PR or range into the same work dir**, keeping the old manifest for the carry-over:
   ```bash
   cp "$WORK_DIR/diff-manifest.json" "$WORK_DIR/diff-manifest.prev.json"
   python3 "<SKILL_DIR>/scripts/parse_diff.py" <refresh_args from status> --out-dir "$WORK_DIR"
   ```
3. **Carry the plan over to the new diff** (renumbered hunks, shifted lines, moved highlights):
   ```bash
   python3 "<SKILL_DIR>/scripts/refresh_plan.py" \
     --old-manifest "$WORK_DIR/diff-manifest.prev.json" --new-manifest "$WORK_DIR/diff-manifest.json" \
     --plan "$WORK_DIR/plan.json" --out "$WORK_DIR/plan.json"
   ```
   Its report lists what you still own: **unclaimed new hunks** (place each in the right step, a new step, or `mechanical`), **steps to re-read** (update their sentence, points, tables, highlights and screenshots to match the new code), **empty steps** (delete them or give them lines) and dropped highlights. Also re-check `overview.footprint`, `overview.ship_facts` and `this_pr_part`. Link any new prose to existing concepts with `[[concept-id|phrase]]`; write a new concept only for a genuinely new term.
4. **Build** as in [Compile and publish](build-and-publish.md) until `✓ Verified 100% diff coverage`. If the branch has saved end-to-end checks, check `e2e_runs.py status`: if any check failed (or the checks are stale on a checked-out branch), resolve failures and run `unmaze:e2e --rerun` first—never refresh a published board with failing E2E results (`build_artifact.py` rejects failures with exit code `2`). Once zero checks fail, pass the latest `--e2e-results` and `--asset-urls "$WORK_DIR/asset-urls.json"`; already-uploaded GIFs keep their URLs because they're keyed by content.
5. **Republish to the same URL:** read the board with the `Artifact` tool (`action: "read"`, `url`), then publish the new HTML with that `url` so every link to it (PR description, Slack) keeps working. When the build printed a `capabilities=` line, always pass that **full** object on the republish: boards published before v0.17.0 lack `db`, and a non-empty declaration replaces the stored one, so it must carry everything (`mcp`, `db`, and `assets` once there are step GIFs). Drop `mcp` only if this board's first publish had to. If the build printed `e2e-uploads=`, upload and rebuild as in Step 7 before the final republish. Re-parsing in step 2 also refreshed the review, checks and comments snapshot.
6. **Refresh the snapshot doc too** (GitHub PRs only), so the board's shared copy matches what you just built: steps 2–3 of "Refresh only the GitHub snapshot" below.
7. **Record the new commit:** `python3 "<SKILL_DIR>/scripts/board_registry.py" record --work-dir "$WORK_DIR" --url "<same-url>"`.
8. Tell the user in one line that the board was refreshed, what changed in it, and its link.

## Refresh only the GitHub snapshot (new reviews, checks or comments, no new commits)

The reviews, checks and comment threads in a board are a snapshot. New commits call for the full refresh above; anything else (a new approval, a finished CI run, a new comment) needs only this cheap path: no parse, no build, no republish. Open boards pick the new snapshot up within seconds; the "Snapshot · …" chip shows its age.

1. **Find the board:** `python3 "<SKILL_DIR>/scripts/board_registry.py" status` prints its `url`, `pr_url` and `work_dir` (or use the board URL and PR URL you already have).
2. **Fetch the snapshot as a document:**
   ```bash
   python3 "<SKILL_DIR>/scripts/github_panel.py" snapshot-doc --pr "<pr_url>" --out "$WORK_DIR/github-snapshot.json"
   ```
   It prints one line (approvals, checks, open threads, size). Never read the file into the conversation.
3. **Write it to the board's shared database** with the `ArtifactData` tool: `action: "set"`, `url`: the board, `collection: "github"`, `doc_id: "snapshot"`, `file_path`: the file above. `set` replaces the whole document, so threads resolved or dropped on GitHub don't linger. The first write creates it (no `if_version`); every later write passes `if_version`: the `version` from your last write's result. If you don't have it, read it with `action: "get"` plus `out_dir` (the document goes to a file, not the conversation), then write again with that version.

The board ignores a document for a different PR or one older than the snapshot it was built with. Only editors and the owner can write the document; viewers read it. A board published before v0.17.0 doesn't declare `db`: if the write is refused or the open board doesn't change, do one full refresh, which republishes it with the full `capabilities`.
