---
name: unmaze
description: Resurrects human code review in the AI era by turning sprawling pull requests and git diffs into a shareable, step-by-step interactive review guide—with Arc-style stacked PR chapters, cumulative file evolution across the timeline, clickable repo concept modals, annotated Figma/UI screenshots, and verified 100% diff coverage. Use when asked to review a PR, walk through a diff, explain branch changes, untangle a large AI-generated PR, or when invoked via /unmaze.
argument-hint: "[pr-number | pr-url | git-range | --staged | path.patch | --refresh]"
license: MIT
compatibility: Requires Python 3.9+ and git (plus gh CLI when fetching GitHub PRs by number or URL).
metadata:
  author: t10ko
  version: "0.18.1"
---

# Build a guided code review

Turn the requested PR or diff into a standalone review board. Walk a teammate through the change in build order, explain unfamiliar project concepts, and account for every changed line.

User arguments (if any): `$ARGUMENTS`. Resolve `<SKILL_DIR>` as the directory containing this `SKILL.md`.

For `--refresh` or a stale-board hook, follow [Refresh a published board](references/refresh.md). When only reviews, checks or comments have changed, use the snapshot-only procedure in that reference.

## New board

1. [Parse the diff and gather context](references/prepare.md). Keep the work directory for future refreshes. Trace the affected code to its consumers and capture the relevant screen, including for backend changes.
2. [Write the review plan](references/author-plan.md). Explain the whole task, what this PR touches and what ships with it. Order the steps so the reader meets each idea before its uses. Write in a casual teammate voice.
3. [Run both concept sweeps](references/concept-sweeps.md). Give the cold reader only the written prose. Then use the repo and diff to explain the selected terms and link them in context.
4. [Compile, verify and publish](references/build-and-publish.md). Include saved end-to-end evidence when available. Resolve validation errors, publish the guide, record it for refreshes and give the user the link and review summary.
