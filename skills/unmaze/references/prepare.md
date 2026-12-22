# Prepare the review

Pick a **durable work dir inside the git directory** so the plan survives for later refreshes and never shows up as untracked files (use `pr-<number>` as the key for PRs, the range or branch name otherwise):
```bash
WORK_DIR="$(python3 "<SKILL_DIR>/scripts/board_registry.py" work-dir --key "<pr-142 | branch-or-range>")" \
  || WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/unmaze.XXXXXX")"   # fallback outside a git repo
```

Map `$ARGUMENTS` to `<SKILL_DIR>/scripts/parse_diff.py`:
- **PR number or URL** (`142`, `#142`, `https://github.com/org/repo/pull/142`):
  ```bash
  python3 "<SKILL_DIR>/scripts/parse_diff.py" --pr "<pr>" --out-dir "$WORK_DIR"
  ```
- **Git revision range** (`main...HEAD`, `HEAD~3..HEAD`):
  ```bash
  python3 "<SKILL_DIR>/scripts/parse_diff.py" --range "<range>" --out-dir "$WORK_DIR"
  ```
- **Staged or working-tree changes** (`--staged` or `--working`):
  ```bash
  python3 "<SKILL_DIR>/scripts/parse_diff.py" --staged --out-dir "$WORK_DIR"
  ```
- **Patch file** (`*.patch` or `*.diff`):
  ```bash
  python3 "<SKILL_DIR>/scripts/parse_diff.py" --patch "<file>" --out-dir "$WORK_DIR"
  ```
- **Empty `$ARGUMENTS`** (auto-detects current branch PR or `<default-branch>...HEAD`):
  ```bash
  python3 "<SKILL_DIR>/scripts/parse_diff.py" --out-dir "$WORK_DIR"
  ```

## Gather context and screenshots

1. Read `$WORK_DIR/hunks-readable.txt` (plus PR body, commit messages, or linked ticket hints) to understand **the whole task / bigger picture**—what user or engineering problem the team is solving overall, and whether this PR finishes the whole thing or builds one part of a larger effort.
2. Perform 2–6 targeted lookups in surrounding repo files so you understand **how the touched subsystem actually works from scratch** (who calls it, whether it runs sync or async, what DB tables/services it owns, and what happens on error). You will use these concrete facts to write **Concept Modals (`concepts[]`)** for reviewers who don't know this codebase!
3. **Hunt & Capture Impacted UI Screenshots — EVEN FOR 100% BACKEND PRs (Hard Requirement):**
   - **Never skip screenshots just because zero frontend files appear in `git diff`!** Whenever a PR changes an API route, GraphQL/tRPC resolver, DB column, webhook handler, queue job, permission rule, or config flag, **trace its callers/consumers forward across the repo or monorepo** (`Grep` endpoint paths, client SDK methods, DTO fields, or status enums -> UI pages/tables/modals/forms) to find **which frontend screen or user flow eventually uses or displays this work**.
   - Obtain real visual images (`$WORK_DIR/visuals/`) in this priority order:
     1. **Saved `unmaze:e2e` recordings (avoid driving Chrome twice):** Check `e2e_runs.py status`; if this branch already has saved browser E2E GIFs (including before/after pairs), extract their resting PNG frames straight into `$WORK_DIR/visuals/`:
        ```bash
        python3 "<SKILL_DIR>/../e2e/scripts/e2e_runs.py" extract-frames --out-dir "$WORK_DIR/visuals"
        ```
        Then reuse the matching `*-before.png` / `*-after.png` pairs in `plan.json`. Each picture is the frame *before* the recording's red marks, so copy its `annotations` from the command's output as they are: they are the exact places, so don't redo them by eye. If `annotations` is empty, add your own after inspecting with `Read`. If `marks_in_picture` is true, the red marks are part of the picture: set `"marks_in_picture": true` on the visual and add no `annotations[]`, or take a clean screenshot instead. **One set of marks per picture, never two.**
     2. **Figma designs:** Export the relevant frame PNG via Figma MCP (`get_screenshot` / node export) from any Figma URL in the PR, ticket, or code comments, and attach `figma_url`.
     3. **Running local app / Storybook / browser:** Open the **impacted frontend screen** (even if its `.tsx`/`.vue` file wasn't edited in this PR!) via Playwright, Chrome DevTools MCP, or local preview URL and save a clean screenshot into `$WORK_DIR/visuals/`.
     4. **PR/repo visual assets:** Download PR/issue image attachments from `$WORK_DIR/hunks-readable.txt` or copy matching E2E/Playwright/docs screenshots (`__screenshots__`, `e2e`, `docs`, `assets`) into `$WORK_DIR/visuals/`.
   - **Inspect with `Read` -> Add Red Marks (`annotations[]`):** View every image file with your `Read` tool first to verify exact visual coordinates, then draw **red circles (`circle`), directional arrows (`arrow`), or boxes (`box`)** in `0..100` percentage coordinates with short labels explaining *what this code is for on that screen*. Unmarked raw screenshots are rejected by `build_artifact.py`! You only say where the mark goes: the build puts each label on empty space next to it, or uses numbers with the words below the picture when there is no room, and exits with code `2` when even a number would hide something.
