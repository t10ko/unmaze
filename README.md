<p align="center">
  <img src="assets/logo.svg" alt="unmaze logo" width="104" height="104" />
</p>

<h1 align="center">unmaze</h1>

<h3 align="center">Stop reading AI pull requests in alphabetical order.</h3>

<p align="center">
  A free, open-source Claude Code plugin for AI code review: it turns any GitHub pull request, branch, or git diff into a shareable, interactive code review guide—ordered by how the code was built.
</p>

<p align="center">
  <strong>Story &amp; deploy risks first</strong> &nbsp;·&nbsp;
  <strong>Notes on tricky lines</strong> &nbsp;·&nbsp;
  <strong>Clickable repo terms</strong> &nbsp;·&nbsp;
  <strong>100% of changed lines verified</strong>
</p>

<p align="center">
  <a href="https://github.com/t10ko/unmaze/releases"><img src="https://img.shields.io/github/v/release/t10ko/unmaze?color=e6a23c" alt="Latest release" /></a>
  <a href="https://t10ko.github.io/unmaze/"><img src="https://img.shields.io/badge/live%20demo-click%20to%20try-2ea043" alt="Live demo" /></a>
  <a href="#install-in-30-seconds"><img src="https://img.shields.io/badge/Claude%20Code-plugin%20%26%20skill-D97757" alt="Claude Code plugin" /></a>
  <a href="#requirements"><img src="https://img.shields.io/badge/python-3.9%2B-3776AB" alt="Python 3.9+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT" /></a>
</p>

<p align="center">
  <strong>Try a live interactive guide — no install needed:</strong><br />
  <a href="https://t10ko.github.io/unmaze/">Free shipping + E2E QA →</a> &nbsp;·&nbsp;
  <a href="https://t10ko.github.io/unmaze/hono-pr-5693/">Real PR (<code>hono#5693</code>) →</a> &nbsp;·&nbsp;
  <a href="https://t10ko.github.io/unmaze/payments/">Backend webhooks →</a>
</p>

![unmaze code review guide: solved-maze emblem, vertical reading thread in the sidebar, GitHub status in the top bar, and step-by-step code with plain notes above tricky lines](assets/unmaze-walkthrough.gif)

---

## Why unmaze

When AI writes a 300-line or 1,500-line change in two minutes, nobody typed it line by line. Subtle bugs hide in details the author only skimmed, and GitHub still shows files in alphabetical order—pushing reviewers toward blind **"LGTM"** clicks.

Recent 2026 studies show the cost:

- **17% lower comprehension and debugging** when coding with AI—*except* when developers actively unpack what was generated afterward ([Anthropic, Jan 2026](https://arxiv.org/abs/2601.20245)).
- **5.3× longer wait for review** and **32.7% acceptance** versus 84.5% for human code across 8.1M pull requests (LinearB, 2026).
- **28.1% of real bugs still missed** by even the top AI review bot across 1,800 pull requests (Microsoft Research & CMU, 2026).

`unmaze` is not another review bot piling on comments. It helps a **human** read and trust the change fast:

| How you use it | Command | What you get |
| :--- | :--- | :--- |
| **Author (self-review)** | `/unmaze --staged` | Catch subtle AI bugs and unfamiliar repo terms before opening your PR, then share a guide teammates approve fast. |
| **Reviewer** | `/unmaze <pr-url>` | Read any PR in build order with deploy risks upfront, plain notes on tricky lines, and every changed line verified. |
| **Team lead** | Commit `.claude/settings.json` | Turn guided walkthroughs into a team habit—stopping rubber-stamping with code-owner maps and visual proof. |

---

## Install in 30 seconds

First, install the [Claude Code](https://claude.com/claude-code) CLI if you don't have it:

```bash
# macOS / Linux / WSL
curl -fsSL https://claude.ai/install.sh | bash

# or with npm (Node 18+)
npm install -g @anthropic-ai/claude-code
```

Then install the plugin straight from your terminal:

```bash
claude plugin marketplace add t10ko/unmaze
claude plugin install unmaze@unmaze-marketplace
```

Or, from inside a running `claude` session:

```text
/plugin marketplace add t10ko/unmaze
/plugin install unmaze
```

Then, inside any repository:

```text
/unmaze                     # current branch's PR, or diff against main
/unmaze --staged            # self-review staged changes before committing
/unmaze <github-pr-url>     # any GitHub PR by number or URL
/unmaze main...HEAD         # any git range
/unmaze:e2e                 # test your local app end to end first, then include proof in /unmaze
```

You get a shareable interactive board on `claude.ai`, a ready-to-paste PR summary for teammates, and local HTML and Markdown copies.

<details>
<summary><strong>Other install options</strong> (<code>npx skills</code> or manual symlink)</summary>

<br />

**Via `npx skills`:**

```bash
npx skills add t10ko/unmaze --skill unmaze --agent claude-code
```

**Plain Claude skill, symlinked:**

```bash
git clone https://github.com/t10ko/unmaze.git
mkdir -p ~/.claude/skills
ln -s "$(pwd)/unmaze/skills/unmaze" ~/.claude/skills/unmaze
```

</details>

<details>
<summary><strong>Set it up for your whole team or company</strong> (<code>.claude/settings.json</code>)</summary>

<br />

Commit this to your repository's `.claude/settings.json` (or merge these two keys into it):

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

When a teammate opens the repo in Claude Code and trusts the folder, they run `claude plugin install unmaze@unmaze-marketplace --scope project` once.

**For a whole company:** an Owner of a Claude for Teams or Enterprise org can paste the same JSON into **Organization settings → Claude Code → Managed settings** on `claude.ai` (or ship it via MDM / `managed-settings.json`) so everyone gets it automatically. See [Manage Claude Code plugins for your organization](https://code.claude.com/docs/en/plugins/org).

</details>

---

## What it looks like

### 1. The story, connections, and deploy risks first
See what the PR builds, which services connect, and whether migrations, flags, or deploy order matter before you read a single diff hunk.

![unmaze PR overview: what this PR builds, services touched, connection diagram, and deploy ship facts](assets/overview-this-pr.png)

### 2. Step-by-step code with plain notes
Code appears in build order—data shapes before logic, logic before wiring, tests next to the code they prove—with short numbered notes right above tricky blocks.

![unmaze inline code notes: numbered explanations above tricky diff blocks with hover highlighting](assets/code-notes.gif)

### 3. Click any unfamiliar term
A second cold-reader pass spots concepts a newcomer would trip on—both new code and existing repo parts—and links plain explanations right in place.

![unmaze concept links: clicking an underlined term opens a short explanation grounded in the repo](assets/concept-links.gif)

### 4. Visual proof it works—even on backend PRs
`/unmaze:e2e` tests your local app in Chrome like a senior QA and attaches browser GIFs, before-versus-after comparisons, and red-marked screenshots showing what the code affects.

![unmaze red-marked screenshot: a product screen with red circles and arrows pointing at what a backend change affects](assets/red-marked-screenshots.png)

> **100% diff coverage, verified by Python (not the AI):** Every changed line in the diff must land in exactly one step, or the build fails loudly. Nothing can be silently skipped.

<details>
<summary><strong>See 8 more built-in features</strong> (file timeline, area filter, GitHub panel, CODEOWNERS, auto-refresh, 3 themes &amp; mobile)</summary>

<br />

- **Files that grow step by step:** Each file shows only changes up to the current step so later code never leaks ahead, with a one-click full-file view.
  ![unmaze file timeline](assets/file-timeline.gif)
- **Filter by area:** Pick Frontend, Backend, Database, or Infra in the top bar to dim unrelated steps and review only your slice.
  ![unmaze area filter](assets/area-filter.gif)
- **Live GitHub status and inline commenting:** View approvals, checks, logs, and comment threads right on the guide, or press **+** on any line to comment.
  ![unmaze GitHub review status](assets/github-review-status.gif)
- **Expand context &amp; jump to exact GitHub lines:** Expand lines in place or click **PR ↗** on any line to jump straight to that line on GitHub.
  ![unmaze expand context](assets/expand-context.gif)
- **Architecture diagram only when it helps:** Diff-colored service arrows (green new, amber changed, red removed) that link directly to the calling line of code.
  ![unmaze architecture diagram](assets/parts-diagram.png)
- **Who approves what (`CODEOWNERS`):** Computes the true fewest approvals still needed, preferring the author's own team when someone else can approve and showing non-admin paths when a catch-all team exists.
- **Auto-refresh on every `git push`:** Published boards stay linked to the branch and update at the same URL after later pushes (`board_registry.py pause` turns this off).
- **Three switchable themes &amp; phone layout:** Reviewers switch between **Obsidian** (warm dark default), **Carbon** (precision dark), and **Paper** (warm light) in the top bar—remembered across future boards in the browser.
  ![unmaze review guide on a phone](assets/mobile.png)

</details>

---

## How it works

1. **Parse:** A Python script reads the PR (via `gh`), git range, staged diff, or `.patch` file and captures approvals, checks, comments, and `CODEOWNERS`.
2. **Plan:** Claude maps the overview, build-order chapters, inline notes, and annotated screenshots.
3. **Explain:** A second cold-reader pass finds unfamiliar terms and writes short repo-grounded explanations.
4. **Verify &amp; build:** Python checks 100% changed-line coverage and compiles one self-contained HTML page (plus Markdown)—no server, no external scripts.
5. **Publish:** Claude publishes it as a private `claude.ai` artifact you share once and keeps it fresh on later pushes.

---

## Tried it on a real PR?

We are actively tuning `unmaze` on real codebases. Even a two-line note on what worked—or what felt slow, costly, or broken—helps a lot:

- **[Share quick feedback from a real PR →](https://github.com/t10ko/unmaze/issues/new?template=real-pr-feedback.yml)** (3 short fields, takes 30 seconds)
- **[Join GitHub Discussions →](https://github.com/t10ko/unmaze/discussions)**

---

## Details, FAQ &amp; contributing

<details>
<summary><strong>Frequently asked questions</strong> (AI review bots, GitLab, live GitHub connector, privacy, sharing)</summary>

<br />

**Is this an AI review bot like Copilot code review or Codex review?**
No. Review bots leave comments; `unmaze` helps a human understand the change quickly and leave better comments. Bot comments on the PR show up inside the guide alongside human threads.

**Does it work outside GitHub?**
Yes for the guide itself—any git range, staged changes, or `.patch` file works, and line links support GitLab merge requests too. The approvals, checks, and comments panel is GitHub-only.

**How do reviewers get live GitHub data and post comments from the guide?**
1. Add a custom connector named **GitHub** in `claude.ai` → Settings → Connectors pointing at `https://api.githubcopilot.com/mcp/` (org Owners add this once on Team/Enterprise plans).
2. Each reviewer clicks **Connect** next to GitHub and signs in.
3. Inside the guide, open the GitHub panel and click **I have a connector — connect**.

Without a connector, the guide still shows the saved snapshot (refreshed when reviews or checks land) and copies your comment straight to that line on GitHub. Your token never reaches the page.

**Can guides share with my team automatically?**
Not yet—boards start private on `claude.ai`. Share it once; every later refresh keeps the same link and sharing settings.

**Where does my code go?**
Claude Code reads your diff locally just like any other task. The published guide starts private on `claude.ai`, and local HTML/Markdown copies stay inside your repo's `.git` folder.

**How does `/unmaze:e2e` know how to start my app?**
It reads your `README` and `AGENTS.md`/`CLAUDE.md`; an optional `unmaze-e2e.md` at the repo root (or in `.claude/`) can add test accounts and safe-to-record rules. Reruns (`--rerun`) re-test only behaviors new commits can change—see [CHANGELOG.md](CHANGELOG.md).

</details>

<details>
<summary><strong>Try the demos locally</strong> (build from source)</summary>

<br />

Build all three demo guides into `_site/`:

```bash
python3 tools/build-demo-site.py --out-dir _site
open _site/index.html
```

Or build the webhook example directly:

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

Build the free-shipping example (includes E2E GIFs, Before vs After, and CODEOWNERS):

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

README screenshots and GIFs are captured with `node tools/capture-readme-media.mjs <board-url> assets` (headless Chrome, `ffmpeg`, and ImageMagick; no npm packages).

</details>

<details>
<summary><strong>Contributing &amp; codebase map</strong></summary>

<br />

Issues and pull requests are welcome. Both skills keep invocation instructions in `SKILL.md` and detailed workflows in `references/`. Python scripts live in `skills/unmaze/scripts/` beside the shared `unmaze/` package.

| To change | Start in |
| :--- | :--- |
| Diff inputs, hunk slices, or file timelines | `skills/unmaze/scripts/unmaze/diff/` |
| Plan validation, concept selection, or refresh | `skills/unmaze/scripts/unmaze/plan/` |
| GitHub activity or code ownership | `skills/unmaze/scripts/unmaze/github/` or `owners/` |
| Saved QA runs, reruns, preflight, and GIF reuse | [skills/unmaze/scripts/unmaze/e2e/](skills/unmaze/scripts/unmaze/e2e/) |
| Board shell, themes, and assembly | [board.html](skills/unmaze/scripts/unmaze/board/board.html) and [document.py](skills/unmaze/scripts/unmaze/board/document.py) |
| Board components | [skills/unmaze/scripts/unmaze/board/](skills/unmaze/scripts/unmaze/board/) |
| Companion Markdown guide &amp; PR blurb | `skills/unmaze/scripts/unmaze/markdown.py` |

Run the test suite from the repository root (set `CHROME_BIN` to include real-browser tests):

```bash
python3 -m unittest tests.test_unmaze
```

</details>

---

## Requirements

- [Claude Code](https://claude.com/claude-code)
- **Python 3.9+** and **git**
- [`gh` CLI](https://cli.github.com/), signed in, when fetching GitHub PRs by number or URL

**License:** [MIT](LICENSE)
