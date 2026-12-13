# <img src="assets/logo.svg" alt="" width="30" height="30" align="absmiddle" /> unmaze — Human code review guides for AI-written pull requests

### Keeping humans in control of code nobody typed line by line.

**A Claude Code skill that turns any medium or large pull request into a calm, step-by-step review guide a human can actually follow.**

[![Latest release](https://img.shields.io/github/v/release/t10ko/unmaze?color=4c8bf5)](https://github.com/t10ko/unmaze/releases)
[![Live demo](https://img.shields.io/badge/live%20demo-click%20to%20try-2ea043)](https://t10ko.github.io/unmaze/)
[![Claude Code plugin](https://img.shields.io/badge/Claude%20Code-plugin%20%26%20skill-D97757)](#install-in-30-seconds)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB)](#requirements)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> **Try a live interactive guide right now — no install needed:**
> **[Free shipping + E2E QA demo →](https://t10ko.github.io/unmaze/)** · [Real open-source PR (`honojs/hono#5693`) →](https://t10ko.github.io/unmaze/hono-pr-5693/) · [Backend webhook migration →](https://t10ko.github.io/unmaze/payments/)

![unmaze code review guide: chapters in a sidebar, the PR's approval, checks and comment status in the top bar, and the code shown step by step with short notes above the tricky lines](assets/unmaze-walkthrough.gif)

When an AI agent writes a medium or large change in two minutes—whether 300 lines or 1,500—nobody on the team typed those lines by hand. Subtle bugs hide in details the author only skimmed, and GitHub still shows the diff in alphabetical file order. So code review quietly turns into either an hour of tab-juggling or a blind **"LGTM"**.

Recent 2026 research shows how steep that cost has become:

- **17% lower comprehension and debugging** when developers code with AI—*except* when they actively unpack what was generated afterward ([Anthropic, Jan 2026](https://arxiv.org/abs/2601.20245)).
- **5.3× longer wait for review** and **32.7% acceptance** versus 84.5% for human-written code across 8.1M pull requests (LinearB, 2026 Benchmarks).
- **28.1% of real bugs still missed** by even the top AI code review bot across 1,800 pull requests (Microsoft Research & Carnegie Mellon, CRBugBench 2026).

`unmaze` is a free, open-source [Claude Code](https://claude.com/claude-code) plugin built to close that comprehension gap. Run `/unmaze` on a branch or PR and Claude reads the whole diff, works out the order it was built in, and publishes an interactive review guide you can use yourself or share with your team:

- **The story first:** what the whole task is, what *this* PR does, which services it touches and what has to happen at deploy time.
- **Then the code, in the order it makes sense:** data shapes before logic, logic before wiring, tests next to the code they prove.
- **Plain notes on the hard parts**, the PR's approvals, checks and comments right on the page, and a check that **every changed line** made it into the guide.
- **Proof it works:** `/unmaze:e2e` tests the PR like a senior QA would, clicking through your local app in your Chrome, and the guide's "Tested end to end" section shows each check in plain words, with a GIF of every browser step and red marks on the spot to look at. Screens the PR changes get a **Before vs after** page that plays the old and new version side by side.
- **Who has to approve:** the top bar shows which code-owner teams still need to approve, and a "Who approves what" page maps every changed file to its owners from your CODEOWNERS.

It does not replace your reviewers or spam your PR with bot comments. A plain Python check (not the AI) proves 100% of changed lines made it into the guide, so a human can understand the change fast enough to review it properly.

---

## Contents

- [Three ways teams use unmaze](#three-ways-teams-use-unmaze)
- [Install in 30 seconds](#install-in-30-seconds)
- [Set it up for your whole team](#set-it-up-for-your-whole-team)
- [Why reviewing AI-written pull requests is hard](#why-reviewing-ai-written-pull-requests-is-hard)
- [Everything unmaze does, one feature at a time](#everything-unmaze-does-one-feature-at-a-time)
- [How it works](#how-it-works)
- [FAQ](#faq)
- [Tried it on a real PR?](#tried-it-on-a-real-pr)
- [Try the demo locally](#try-the-demo-locally)

---

## Three ways teams use unmaze

| Role | When you run it | What you get |
| :--- | :--- | :--- |
| **Author (self-review)** | `/unmaze --staged` or `/unmaze` before opening the PR | Catch subtle AI bugs, click any unfamiliar repo term to verify assumptions, and attach a guide teammates actually review fast. |
| **Reviewer** | `/unmaze <pr-url>` when an opaque PR hits your queue | Read in build order with ship facts upfront, inline notes on tricky blocks, and a Python proof that 100% of changed lines are shown. |
| **Hands-on team lead** | One-time `.claude/settings.json` commit for the repo | Stop rubber-stamping across medium and large PRs without slowing shipping, with code-owner maps and visual proof built in. |

---

## Install in 30 seconds

You need [Claude Code](https://claude.com/claude-code), **Python 3.9+** and **git**. Reviewing GitHub PRs by number or URL also needs the [`gh` CLI](https://cli.github.com/), signed in. No other packages.

**Option 1 — Claude Code plugin marketplace (recommended):**

```text
/plugin marketplace add t10ko/unmaze
/plugin install unmaze
```

**Option 2 — `npx skills`:**

```bash
npx skills add t10ko/unmaze --skill unmaze --agent claude-code
```

**Option 3 — plain Claude skill, symlinked:**

```bash
git clone https://github.com/t10ko/unmaze.git
mkdir -p ~/.claude/skills
ln -s "$(pwd)/unmaze/skills/unmaze" ~/.claude/skills/unmaze
```

Then, inside any repository in Claude Code:

```text
/unmaze                     # the current branch's PR, or its diff against main
/unmaze 142                 # GitHub PR #142
/unmaze <github-pr-url>     # any PR by URL
/unmaze main...HEAD         # any git range
/unmaze --staged            # your staged changes, before you even commit
/unmaze:e2e                 # test the current branch end to end first; /unmaze then shows the results
```

`/unmaze:e2e` reads how to start your app from your README and `AGENTS.md`/`CLAUDE.md`; an `unmaze-e2e.md` at the repo root (or in `.claude/`) can add test accounts and which data is safe to record. Reruns (`--rerun`) only re-test behaviors the new commits can change — see [CHANGELOG.md](CHANGELOG.md) for measured timings.

You get a link to a shareable board on claude.ai, a ready-to-paste PR summary block for your reviewers, plus local `.html` and `.md` copies.

---

## Set it up for your whole team

For hands-on team leads trying to keep developers in control of AI-written code: adding `unmaze` once to the repository makes guided walkthroughs a normal habit on every medium or large PR—so authors inspect what the agent wrote and reviewers stop rubber-stamping.

**For one repository:** commit this to the repository's `.claude/settings.json` (if the file already exists, add these two keys to it):

```json
{
  "extraKnownMarketplaces": {
    "unmaze-marketplace": {
      "source": { "source": "github", "repo": "t10ko/unmaze" },
      "autoUpdate": true
    }
  },
  "enabledPlugins": {
    "unmaze@unmaze-marketplace": true
  }
}
```

When a teammate opens the repository in Claude Code and trusts the folder, Claude Code adds the unmaze marketplace for them. Each teammate then installs unmaze once in their copy of the repository:

```bash
claude plugin install unmaze@unmaze-marketplace --scope project
```

**For the whole company:** an Owner of a Claude for Teams or Enterprise organization can paste the same JSON into **Organization settings → Claude Code → Managed settings** on claude.ai, or ship it through MDM or a `managed-settings.json` file. Claude Code then installs unmaze for everyone at the start of their next session, with no step for each person. See [Manage Claude Code plugins for your organization](https://code.claude.com/docs/en/plugins/org) for the details.

---

## Why reviewing AI-written pull requests is hard

| What you open | Reading order | What happens to your brain |
| :--- | :--- | :--- |
| **GitHub's "Files changed" tab** | `__tests__/` → `api/routes.ts` → `pnpm-lock.yaml` → `store.ts` → `types.ts` | You read mocked tests and route glue before you've seen the data types or the business rules they depend on. |
| **An unmaze guide** | Overview → Chapter 1: Storage → Chapter 2: Route & UI → Appendix | Every idea shows up before anything that uses it. No jumping between 15 tabs. |

Even a medium 300-line change is hard to trust when nobody typed it by hand—the author only skimmed it, subtle edge cases hide in plain sight, and automated review bots still miss more than a quarter of real bugs. A good code review still needs a human who understands the change, and `unmaze` is built to get both the author and the reviewer there quickly.

---

## Everything unmaze does, one feature at a time

### 1. A PR overview that answers "what is this and what does it touch?"

The guide opens with the whole task in one casual sentence, the spec and Figma links (the ticket sits in the top bar, next to the PR button), and then a **"This PR"** block: what this PR builds, every service, app or package it touches (with new routes and entry points), and its **ship facts** — schema migrations, backfills, config, feature flags, new dependencies, contract changes and deploy order, with "none" said out loud so reviewers don't have to guess.

![unmaze PR overview: what this PR builds, a table of the services it touches, a diagram of how the parts connect, and ship facts such as migrations and deploy order](assets/overview-this-pr.png)

### 2. A diagram only when it actually helps

When the hard part of a PR is how several parts call each other, the overview adds a small **"How the parts connect"** picture, marked like a code diff: new parts in green, changed in amber, removed in red. Every arrow links to the exact line that makes the call. On PRs where a diagram would only repeat the file list, unmaze skips it on purpose.

![unmaze architecture diagram of a pull request: new and changed services and calls, each arrow linked to the line of code that makes the call](assets/parts-diagram.png)

### 3. Short notes right above the tricky code

Every block a newcomer would have to stop and decode gets a numbered note **inside the diff**, right above it: a short title you click to open one sentence on what the block does and why it's written that way. Hover a note to light up its lines (and the other way round). One "Hide notes" button per file when you just want the code.

![unmaze inline code notes: numbered explanations above each tricky block of a diff, with hover highlighting and a hide notes button](assets/code-notes.gif)

### 4. Files that grow step by step, in build order

Large PRs are split into **chapters and steps** in the order the code was built. Each file is shown **as it exists at that step**: earlier steps are already in it, this step's lines glow green or red, and later steps haven't happened yet — so nothing from the future leaks in. "File at this step" shows the whole file at that moment.

![unmaze file timeline: a file shown as it exists at one step of the review, then the full file at that step](assets/file-timeline.gif)

### 5. Click any term you don't know

A second Claude pass finds the words a newcomer would trip on — new names from this task *and* existing parts of your repo — and links them where they're used, even when the sentence says "frees the lock" instead of `releaseClaim()`. Click one for a short, plain explanation.

![unmaze concept links: clicking an underlined term in the review guide opens a short explanation of that part of the codebase](assets/concept-links.gif)

### 6. Review only your part: filter by area

Frontend, backend, database, infra — the top-bar filter dims every chapter and step outside the areas you pick, so each reviewer can take their own slice of a big PR.

![unmaze area filter: choosing only the database part of a pull request dims every unrelated step](assets/area-filter.gif)

### 7. Approvals, checks and comments from GitHub, right on the guide

The top bar shows who still has to approve (below), the PR's **checks** (passed, failed, running) and its **open comment threads**, plus a red **Changes requested** when a reviewer asked for changes. Comment threads sit right on the lines they're about, and the side panel lists reviewers, every check with a link to its logs, and the whole conversation.

Hover any line and press **+** to comment on it. Viewers who have GitHub connected in claude.ai see live data and post as themselves. Everyone else sees a dated snapshot, marked by a small grey **"Snapshot · 3 h"** chip, and the comment box copies their text and opens that exact line on GitHub. The snapshot stays fresh without a rebuild: when a new review, check result or comment lands, Claude writes a new copy to the guide's shared storage and every open guide updates within seconds. The side panel opens wide, has a **Wider** button and a drag handle, and never scrolls sideways.

**Who approves what.** For a GitHub PR, unmaze reads the repo's `CODEOWNERS` at the PR's base, groups the changed files by their owners (the last matching line wins, as on GitHub), and checks each group against the PR's approvals, counting a team approval when `gh` can see who is in the team. The top bar always shows who is still needed, in at most two names: **"Needs dev-admins"**, **"Needs checkout + web"**, **"Needs 3 approvals"** when it takes more, or **"✓ Owners approved"**. That's the true fewest approvals that cover every waiting file, worked out exactly, with teams that own the same files treated as one choice ("platform or platform-fifth"). When the chip names one of those teams, it picks the PR author's own team if someone else in it can approve (teammates are usually the quickest approvers), and otherwise the smallest team; it never names a team or person only the author could approve for. When one catch-all team (like an admins team listed on every line) could cover everything alone, the **Who approves what** page also says what it takes without them: "One approval covers everything: dev-admins. Without dev-admins: platform or platform-fifth, plus dev." The page lists each group with its files and links to the steps that change them, and every file card shows its owners. The author's own approval never counts. GitHub's review status on the PR stays the final word, since branch rules decide whether code-owner approval is required.

![unmaze GitHub review status: approval state, failed checks and open threads in the top bar, a side panel with reviewers and checks, an inline comment thread and a comment box on a line](assets/github-review-status.gif)

### 8. Screenshots with red marks — even on backend PRs

unmaze traces backend, API and database changes to the screen they affect and attaches screenshots or Figma frames with **red circles, boxes and arrows** showing what the code is for. Three or more screenshots become a gallery; before/after pairs sit side by side.

![unmaze red-marked screenshot: a product screen with red arrows and labels pointing at what the backend change affects](assets/red-marked-screenshots.png)

### 9. More context and a one-click jump to the exact line on GitHub

Need more around a change? "Show lines above / below" expands it in place. Every line number and every row's **PR ↗** badge opens GitHub scrolled to that exact line, ready for your comment.

![unmaze expand context: showing more lines above a change, then jumping to the exact line in the GitHub pull request](assets/expand-context.gif)

### 10. Every changed line is accounted for

A plain Python check — not the AI — verifies that **every changed line in the diff** lands in exactly one step. Nothing can be silently skipped, and the build fails loudly if anything is missing:

```text
✓ Verified 100% diff coverage (8/8 hunks accounted across 5 steps, 2 red-marked screenshot(s)).
✓ Interactive HTML artifact written to: .unmaze/demo/unmaze-review.html (754,816 bytes)
```

### 11. Guides that stay up to date after every push

Once a guide is published, unmaze remembers it for that branch. After each later `git push`, Claude refreshes it **at the same link** — carrying your walkthrough over to the new diff and refreshing approvals, checks and comments — without anyone typing `/unmaze` again. New reviews, checks or comments without a new commit take a much cheaper path: `github_panel.py snapshot-doc` fetches them and Claude writes them to the guide's shared storage, with no rebuild and no republish. `board_registry.py pause` turns it off.

The reminder only fires for a push that really reached the remote, from the repo and branch the guide belongs to: pushing another repo from the same session, or a command that merely mentions `git push`, stays quiet. A new session on that branch is told the guide is out of date and refreshes it only when its task is about that PR.

A published guide starts private. Share it with your team once in claude.ai; every refresh keeps the same link and the same sharing.

### 12. Calm to read, in three themes — even on a phone

Fewer, fuller steps (about one per 150 lines of production code, 5–12 in total), roomy text at ~75 characters a line, a connected vertical reading thread in the sidebar, and a layout that works on a phone: notes and comments stay readable while the code scrolls sideways. Reviewers can switch between **Obsidian** (default warm dark with an amber thread), **Carbon** (precision dark with a cyan-teal path), and **Paper** (warm light with a vermilion thread) right in the top bar—and their browser remembers the choice across every board they open later.

![unmaze review guide on a phone: overview, inline code notes and a comment thread on a narrow screen](assets/mobile.png)

---

## How it works

1. **Parse.** A Python script reads the PR (via `gh`), a git range, staged changes or a `.patch` file, and splits it into numbered pieces with full-file context. For a GitHub PR it also saves the current approvals, checks and comment threads.
2. **Plan.** Claude writes a plan: the overview, chapters and steps in build order, notes on tricky blocks, and red-marked screenshots of the screens the change affects.
3. **Explain.** A second, cold-reader pass finds unfamiliar terms and writes short explanations grounded in your repo.
4. **Verify and build.** A deterministic check confirms 100% of changed lines are covered, then one self-contained HTML page (plus a Markdown copy) is built — no server, no external scripts.
5. **Publish.** Claude publishes it as a private claude.ai artifact you can share, and keeps it fresh after each push.

---

## FAQ

### How do I review a medium or large pull request written with AI?

Read it in the order it was built, not alphabetically: start with what the PR is for and what it touches, then data shapes, then the core logic, then the wiring, then the tests. unmaze does that ordering for you, links unfamiliar terms in your repo, and adds short notes on the hard parts. Run `/unmaze --staged` to self-review before opening, or `/unmaze <pr-url>` to review someone else's PR.

### How should I code review AI-generated code?

Assume nobody fully understood it yet — including the person who opened the PR. Check the whole task, the ship facts (migrations, flags, deploy order) and how the parts call each other before you judge single lines. unmaze puts exactly that on the first page and makes sure no changed line is skipped.

### Is this an AI code review bot like GitHub Copilot code review or Codex review?

No. Review bots read the diff and leave comments. unmaze helps a **human** read and understand the PR, then leave better comments themselves. They work well together: bot comments on the PR show up on the guide like any other comment.

### Does it work outside GitHub?

Yes for the guide itself: any git range, staged changes or `.patch` file works, and line links can point at GitLab merge requests too. The approvals, checks and comments panel is GitHub-only.

### How do reviewers get live GitHub data and comment from the guide?

Through a claude.ai connector named **GitHub** that points at GitHub's own MCP server (`https://api.githubcopilot.com/mcp/`):

1. Someone who may add connectors adds it once: claude.ai → Settings → Connectors → Add custom connector. On Team and Enterprise plans only Owners can add a custom connector, so members ask an Owner.
2. Each reviewer then opens Settings → Connectors, clicks **Connect** next to GitHub and signs in to GitHub.
3. In the guide, open the GitHub panel and press **I have a connector — connect**. claude.ai asks first.

If claude.ai's dialog says **"No matching connector found"**, your account has no connector named GitHub yet: close it and do step 1. The guide remembers that answer in your browser and stops offering the button. If GitHub's sign-in fails, the connector may need your own GitHub OAuth app (callback `https://claude.ai/api/mcp/auth_callback`) with its client ID and secret in the connector's advanced settings. Your token never reaches the page; claude.ai makes the calls as you. Without a connector the guide still shows the saved snapshot and the copy-and-open comment box.

### Can guides be shared with my team automatically?

Not yet: Claude Code can publish a guide but can't change who it's shared with. Share it once in claude.ai; every later refresh keeps the link and the sharing.

### Where does my code go?

The diff is read locally by Claude Code, the same way Claude Code reads your repo for any other task. The guide is published as a **private** claude.ai artifact that only you can open until you share it, and local HTML and Markdown copies stay on your machine, inside the repo's `.git` folder.

### Is it free?

Yes — unmaze is MIT licensed. You need access to Claude Code to run it.

---

## Tried it on a real PR?

We are actively tuning unmaze on real codebases. If you tried it on a real medium or large PR—even if you only ran it once—we would love to hear what worked and what felt slow, costly, or broken:

- **[Share quick feedback from a real PR →](https://github.com/t10ko/unmaze/issues/new?template=real-pr-feedback.yml)** (3 short fields, takes 30 seconds)
- **[Start or join a discussion →](https://github.com/t10ko/unmaze/discussions)**

---

## Try the demo locally

Want to click around first without running anything? Open the hosted guides directly: **[Free shipping + E2E QA](https://t10ko.github.io/unmaze/)**, **[Real open-source PR (`honojs/hono#5693`)](https://t10ko.github.io/unmaze/hono-pr-5693/)**, or **[Backend webhooks](https://t10ko.github.io/unmaze/payments/)**.

Or build all three demo guides locally into `_site/`:

```bash
python3 tools/build-demo-site.py --out-dir _site
open _site/index.html
```

```bash
python3 skills/unmaze/scripts/parse_diff.py \
  --patch examples/sample-hairball.patch \
  --context-dir examples/sample-context \
  --pr-url https://github.com/acme/payments/pull/142 \
  --out-dir .unmaze/demo

python3 skills/unmaze/scripts/build_artifact.py \
  --manifest .unmaze/demo/diff-manifest.json \
  --plan examples/sample-plan.json \
  --activity examples/sample-activity.json \
  --out .unmaze/demo/unmaze-review.html

open .unmaze/demo/unmaze-review.html
```

The free-shipping example also has an end-to-end run with red marks and two before/after checks, and its snapshot has a CODEOWNERS file, so its board shows the "Tested end to end", "Before vs after" and "Who approves what" pages (`--inline-gifs` embeds them for a board opened from disk):

```bash
python3 skills/unmaze/scripts/parse_diff.py \
  --patch examples/free-shipping/free-shipping.patch \
  --context-dir examples/free-shipping/context \
  --pr-url https://github.com/acme/shop/pull/27 \
  --out-dir .unmaze/free-shipping

python3 skills/unmaze/scripts/build_artifact.py \
  --manifest .unmaze/free-shipping/diff-manifest.json \
  --plan examples/free-shipping/plan.json \
  --activity examples/free-shipping/activity.json \
  --assets-dir examples/free-shipping \
  --e2e-results examples/free-shipping/e2e/results.json --inline-gifs \
  --out .unmaze/free-shipping/unmaze-review.html

open .unmaze/free-shipping/unmaze-review.html
```

The screenshots and GIFs in this README are captured from that demo with `node tools/capture-readme-media.mjs <board-url> assets` (headless Chrome, ffmpeg and ImageMagick; no npm packages).

## Requirements

- [Claude Code](https://claude.com/claude-code)
- Python 3.9 or newer and git
- The [`gh` CLI](https://cli.github.com/), signed in, for GitHub PRs by number or URL

## Contributing

Issues and pull requests are welcome. Both skills keep their invocation instructions in `SKILL.md` and their detailed workflows in `references/`. The Python commands stay in `skills/unmaze/scripts/`. Their shared implementation lives in the `unmaze/` package beside them.

| To change | Start in |
| --- | --- |
| Diff inputs, hunk slices or file timelines | `scripts/unmaze/diff/` |
| Plan validation, concept selection or refresh | `scripts/unmaze/plan/` |
| GitHub activity or code ownership | `scripts/unmaze/github/` or `scripts/unmaze/owners/` |
| Saved QA runs, rerun decisions, preflight checks and GIF reuse | [scripts/unmaze/e2e/](skills/unmaze/scripts/unmaze/e2e/) |
| Board shell and assembly | [board.html](skills/unmaze/scripts/unmaze/board/board.html) and [document.py](skills/unmaze/scripts/unmaze/board/document.py) |
| Board components | [board/](skills/unmaze/scripts/unmaze/board/) |
| Companion Markdown guide | `scripts/unmaze/markdown.py` |

The paths in the table are relative to `skills/unmaze/`. Each board component owns its HTML, CSS, browser behavior, and any Python that prepares its view. For example, [diff/](skills/unmaze/scripts/unmaze/board/diff/) contains the card template, code-row renderer, styles, and click handlers. Larger components have subfolders such as [github/composer/](skills/unmaze/scripts/unmaze/board/github/composer/).

At build time, Python fills `${field}` placeholders with escaped values or rendered HTML fragments. In the browser, the shared template helper clones native `<template>` elements and fills named slots with text or DOM nodes. The compiler embeds the templates, styles and scripts in one HTML file that opens from disk.

Run the full suite from the repository root.

```bash
python3 -m unittest tests.test_unmaze
```

Set `CHROME_BIN` to a Chromium executable to include the standalone board’s browser test.

## License

[MIT](LICENSE)
