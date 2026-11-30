#!/usr/bin/env python3
"""Who must approve a PR: the CODEOWNERS owners of every changed file, grouped, with approval state.

GitHub asks for one approval from an owner of each changed file when the base branch requires
code-owner reviews. This module reads the repo's CODEOWNERS (at the PR's base commit), maps every
changed file to the owners on its last matching line, groups files that share the same owners,
and works out which groups an approval already covers and the fewest owners that would cover the
rest. The board shows this as an always-visible "Approvals" chip and a "Who approves what" page.

Everything here is best-effort: GitHub's own review status on the PR stays the final word (branch
rules are often unreadable without admin rights), and the page says so.

CLI (used by `pr_activity.py`, handy by hand too):
    codeowners.py owners --codeowners .github/CODEOWNERS path/one.py path/two.ts
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any

CODEOWNERS_PATHS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")
SECTION_TITLE = "Who approves what"
MAX_TEAMS_TO_RESOLVE = 25


# ---------------------------------------------------------------------------
# Parsing & matching (GitHub CODEOWNERS rules)
# ---------------------------------------------------------------------------

def _split_line(line: str) -> list[str]:
    """Split on unescaped whitespace; `\\ ` keeps a space inside a pattern."""
    parts: list[str] = []
    cur: list[str] = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if ch.isspace():
            if cur:
                parts.append("".join(cur))
                cur = []
        else:
            cur.append(ch)
        i += 1
    if cur:
        parts.append("".join(cur))
    return parts


def _glob_to_regex(body: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(body):
        if body.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif body.startswith("**", i):
            out.append(".*")
            i += 2
        elif body[i] == "*":
            out.append("[^/]*")
            i += 1
        elif body[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(body[i]))
            i += 1
    return "".join(out)


def compile_pattern(pattern: str) -> dict[str, Any] | None:
    """Turn one CODEOWNERS pattern into a matcher.

    - A leading `/`, or a `/` anywhere but the end, anchors the pattern to the repo root.
    - A trailing `/` matches a directory and everything inside it.
    - A pattern whose last segment is a plain name (no `*` or `?`) also covers everything inside a
      directory of that name, like `/apps/github`; `docs/*` covers only files directly in `docs/`.
    """
    raw = pattern.strip()
    if not raw or raw.startswith("!") or "[" in raw:
        return None  # GitHub ignores negation and character ranges in CODEOWNERS
    dir_only = raw.endswith("/")
    body = raw.strip("/")
    if not body:
        return None
    anchored = raw.startswith("/") or "/" in body
    regex = _glob_to_regex(body)
    if not anchored:
        regex = "(?:.*/)?" + regex
    last = body.rsplit("/", 1)[-1]
    covers_children = dir_only or not any(c in last for c in "*?")
    return {"re": re.compile("^" + regex + "$"), "dir_only": dir_only, "covers_children": covers_children}


def parse_codeowners(text: str) -> list[dict[str, Any]]:
    """Rules in file order: {pattern, owners, line, matcher}. Lines with no owners clear ownership."""
    rules: list[dict[str, Any]] = []
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if " #" in line:
            line = line.split(" #", 1)[0].rstrip()
        parts = _split_line(line)
        if not parts:
            continue
        matcher = compile_pattern(parts[0])
        if matcher is None:
            continue
        owners = [p for p in parts[1:] if p.startswith("@") or "@" in p]
        rules.append({"pattern": parts[0], "owners": owners, "line": line_no, "matcher": matcher})
    return rules


def _matches(path: str, matcher: dict[str, Any]) -> bool:
    clean = path.strip("/")
    segs = clean.split("/")
    if not matcher["dir_only"] and matcher["re"].match(clean):
        return True
    if matcher["covers_children"]:
        for i in range(1, len(segs)):
            if matcher["re"].match("/".join(segs[:i])):
                return True
    return False


def owners_for(path: str, rules: list[dict[str, Any]]) -> tuple[list[str], int | None]:
    """The owners on the last matching line (GitHub: last match wins) and that line's number."""
    hit: dict[str, Any] | None = None
    for rule in rules:
        if _matches(path, rule["matcher"]):
            hit = rule
    if hit is None:
        return [], None
    return list(hit["owners"]), hit["line"]


def owner_label(owner: str) -> str:
    """`@acme/platform-team` -> `platform-team`; `@octocat` -> `octocat`."""
    name = owner.lstrip("@")
    return name.split("/", 1)[1] if "/" in name else name


def is_team(owner: str) -> bool:
    return owner.startswith("@") and "/" in owner


def teams_in(rules: list[dict[str, Any]], paths: list[str]) -> list[str]:
    """Teams (`org/slug`) that own at least one of these files, first-seen order."""
    seen: list[str] = []
    for p in paths:
        owners, _ = owners_for(p, rules)
        for o in owners:
            if is_team(o):
                t = o.lstrip("@")
                if t not in seen:
                    seen.append(t)
    return seen


# ---------------------------------------------------------------------------
# Approval model
# ---------------------------------------------------------------------------

def _owner_covers(owner: str, login: str, members: dict[str, list[str] | None]) -> bool | None:
    """True/False when known; None when the owner is a team whose members can't be read."""
    if not is_team(owner):
        return owner.lstrip("@").lower() == login.lower()
    team = members.get(owner.lstrip("@"))
    if team is None:
        return None
    return login.lower() in {m.lower() for m in team}


def build_approvals(paths: list[str], activity: dict[str, Any] | None) -> dict[str, Any] | None:
    """Group the changed files by owners and work out the approval state from the snapshot.

    `activity["owners"]` (written by `pr_activity.py`) holds `codeowners_path`,
    `codeowners_text`, `author` and `team_members` (`org/slug` -> logins, or null when unreadable).
    Returns None when there is no CODEOWNERS file to read.
    """
    info = (activity or {}).get("owners") if isinstance(activity, dict) else None
    if not isinstance(info, dict) or not str(info.get("codeowners_text") or "").strip():
        return None
    rules = parse_codeowners(str(info["codeowners_text"]))
    members_raw = info.get("team_members") or {}
    members: dict[str, list[str] | None] = {
        str(k): ([str(x) for x in v] if isinstance(v, list) else None) for k, v in members_raw.items()
    }
    author = str(info.get("author") or "")
    reviews = (activity or {}).get("reviews") or []
    approvers = [
        str(r.get("author"))
        for r in reviews
        if isinstance(r, dict) and str(r.get("state")).upper() == "APPROVED" and str(r.get("author")) != author
    ]

    groups: dict[tuple[str, ...], dict[str, Any]] = {}
    unowned: list[str] = []
    for path in sorted(dict.fromkeys(paths)):
        owners, line = owners_for(path, rules)
        if not owners:
            unowned.append(path)
            continue
        key = tuple(owners)
        grp = groups.setdefault(key, {"owners": list(owners), "files": [], "lines": set()})
        grp["files"].append(path)
        if line:
            grp["lines"].add(line)

    out_groups: list[dict[str, Any]] = []
    for grp in groups.values():
        approved_by: list[str] = []
        maybe_by: list[str] = []
        for login in approvers:
            answers = [_owner_covers(o, login, members) for o in grp["owners"]]
            if any(a is True for a in answers):
                approved_by.append(login)
            elif any(a is None for a in answers):
                maybe_by.append(login)
        author_inside = bool(author) and any(_owner_covers(o, author, members) for o in grp["owners"])
        status = "approved" if approved_by else ("maybe" if maybe_by else "waiting")
        out_groups.append(
            {
                "owners": grp["owners"],
                "labels": [owner_label(o) for o in grp["owners"]],
                "files": grp["files"],
                "lines": sorted(grp["lines"]),
                "status": status,
                "approved_by": approved_by,
                "maybe_by": maybe_by,
                "author_inside": author_inside,
            }
        )
    order = {"waiting": 0, "maybe": 1, "approved": 2}
    out_groups.sort(key=lambda g: (order[g["status"]], -len(g["files"]), g["labels"]))

    # Fewest owners covering every group that still needs an approval (greedy set cover).
    pending = [i for i, g in enumerate(out_groups) if g["status"] != "approved"]
    cover: list[str] = []
    left = set(pending)
    while left:
        best, best_hits = None, set()
        for i in left:
            for o in out_groups[i]["owners"]:
                hits = {j for j in left if o in out_groups[j]["owners"]}
                if len(hits) > len(best_hits) or (len(hits) == len(best_hits) and best and o < best):
                    best, best_hits = o, hits
        if not best:
            break
        cover.append(best)
        left -= best_hits

    return {
        "codeowners_path": str(info.get("codeowners_path") or ".github/CODEOWNERS"),
        "author": author,
        "groups": out_groups,
        "unowned": unowned,
        "cover": cover,
        "cover_labels": [owner_label(o) for o in cover],
        "approved_groups": sum(1 for g in out_groups if g["status"] == "approved"),
        "total_groups": len(out_groups),
        "unknown_teams": sorted(t for t, v in members.items() if v is None),
        "team_members": {
            t: v for t, v in members.items() if v is not None and any(f"@{t}" in g["owners"] for g in out_groups)
        },
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _tone(model: dict[str, Any]) -> str:
    if not model["total_groups"]:
        return "none"
    return "ok" if model["approved_groups"] == model["total_groups"] else "wait"


def _owners_text(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]


def render_topbar_chip_html(model: dict[str, Any], panel_index: int) -> str:
    """Always-visible chip in the top bar: approvals so far and who's still needed."""
    tone = _tone(model)
    if not model["total_groups"]:
        text, long = "No code owners", ""
    else:
        text = f'{model["approved_groups"]}/{model["total_groups"]} approvals'
        long = " · waiting on " + " + ".join(model["cover_labels"]) if model["cover_labels"] else " · all owners approved"
    ico = "✓" if tone == "ok" else "◷"
    return (
        f'<button type="button" class="appr-chip is-{tone}" data-goto-index="{panel_index}" '
        f'data-appr-chip aria-label="{_esc(text + long)}: open {SECTION_TITLE}">'
        f'<span class="appr-ico" aria-hidden="true">{ico}</span>'
        f'<span class="appr-text">{_esc(text)}</span>'
        f'<span class="appr-long">{_esc(long)}</span>'
        f"</button>"
    )


def render_sidebar_tab_html(model: dict[str, Any], panel_index: int) -> str:
    tone = _tone(model)
    count = f'{model["approved_groups"]}/{model["total_groups"]}' if model["total_groups"] else "—"
    return (
        f'<button type="button" class="arc-tab arc-tab-appr" data-panel-index="{panel_index}">'
        f'<span class="arc-ch-num" aria-hidden="true">✓</span>'
        f'<span class="arc-tab-label">{SECTION_TITLE}</span>'
        f'<span class="appr-count is-{tone}">{count}</span>'
        f"</button>"
    )


STATUS_TEXT = {"approved": "Approved", "maybe": "Maybe approved", "waiting": "Waiting"}


def render_section_body_html(model: dict[str, Any], file_steps: dict[str, list[tuple[str, str]]]) -> str:
    """The "Who approves what" page. `file_steps` maps a changed path to [(step_id, step label)]."""
    rows: list[str] = []
    for gi, grp in enumerate(model["groups"]):
        who = " or ".join(
            f'<span class="appr-owner" title="{_esc(o)}">{_esc(lbl)}</span>' for o, lbl in zip(grp["owners"], grp["labels"])
        )
        state = STATUS_TEXT[grp["status"]]
        if grp["approved_by"]:
            state += " by " + ", ".join(_esc(a) for a in grp["approved_by"])
        elif grp["maybe_by"]:
            state += " by " + ", ".join(_esc(a) for a in grp["maybe_by"]) + " (team list unreadable)"
        notes = []
        if grp["author_inside"]:
            notes.append("The author is in this group, but their own approval doesn't count.")
        files_html = "".join(
            f'<li><code>{_esc(p)}</code>'
            + "".join(
                f' <button type="button" class="inline-jump" data-goto-step="{_esc(sid)}">{_esc(lbl)}</button>'
                for sid, lbl in file_steps.get(p, [])[:2]
            )
            + "</li>"
            for p in grp["files"]
        )
        rows.append(
            f'<article class="appr-group is-{grp["status"]}" data-appr-group="{gi}">'
            f'<div class="appr-group-head">'
            f'<p class="appr-who"><span class="appr-k">Needs one approval from</span>{who}</p>'
            f'<span class="appr-state is-{grp["status"]}" data-appr-state>{state}</span>'
            f"</div>"
            + "".join(f'<p class="appr-note">{_esc(n)}</p>' for n in notes)
            + f'<details class="appr-files"><summary>{len(grp["files"])} file{"s" if len(grp["files"]) != 1 else ""}</summary>'
            f'<ul>{files_html}</ul></details>'
            f"</article>"
        )
    if model["unowned"]:
        rows.append(
            f'<article class="appr-group is-none">'
            f'<div class="appr-group-head"><p class="appr-who"><span class="appr-k">No code owner</span>'
            f"Any reviewer the repo's rules accept</p></div>"
            f'<details class="appr-files"><summary>{len(model["unowned"])} file{"s" if len(model["unowned"]) != 1 else ""}</summary>'
            f'<ul>{"".join(f"<li><code>{_esc(p)}</code></li>" for p in model["unowned"])}</ul></details>'
            f"</article>"
        )
    if model["cover_labels"]:
        summary = (
            f'<p class="lead-text">Fewest approvals that cover every waiting file: '
            f'<strong>{_esc(" + ".join(model["cover_labels"]))}</strong>.</p>'
        )
    elif model["total_groups"]:
        summary = '<p class="lead-text">Every group of code owners has approved.</p>'
    else:
        summary = '<p class="lead-text">No changed file has a code owner, so any reviewer the repo accepts can approve.</p>'
    unknown = ""
    if model["unknown_teams"]:
        unknown = (
            f'<p class="appr-foot">Couldn\'t read who is in {_esc(", ".join(model["unknown_teams"]))}, '
            f'so approvals from people outside the listed users show as "maybe".</p>'
        )
    return (
        f'<h2 id="heading-appr" class="step-title">{SECTION_TITLE}</h2>'
        f"{summary}"
        f'<div class="appr-list">{"".join(rows)}</div>'
        f'<p class="appr-foot">From <code>{_esc(model["codeowners_path"])}</code> at the PR\'s base: each changed file '
        f"needs one approval from an owner on its last matching line. GitHub's review status on the PR stays the final "
        f"word, since branch rules decide whether code-owner approval is required.</p>"
        f"{unknown}"
    )


def render_eyebrow_text(model: dict[str, Any]) -> str:
    if not model["total_groups"]:
        return "Approvals · no code owners"
    return f'Approvals · {model["approved_groups"]} of {model["total_groups"]} groups approved'


def file_owner_map(model: dict[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for grp in model["groups"]:
        for p in grp["files"]:
            out[p] = grp["labels"]
    return out


def render_data_script(model: dict[str, Any]) -> str:
    """Data for the live update script and the per-file owner tags (no file contents)."""
    payload = {
        "author": model["author"],
        "files": file_owner_map(model),
        "groups": [{"owners": g["owners"], "labels": g["labels"]} for g in model["groups"]],
        "members": model.get("team_members") or {},
    }
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/json" id="appr-data">{data}</script>'


def render_markdown(model: dict[str, Any]) -> list[str]:
    lines = [f"## {SECTION_TITLE}", ""]
    if model["cover_labels"]:
        lines += [f"Fewest approvals that cover every waiting file: **{' + '.join(model['cover_labels'])}**.", ""]
    lines += ["| Needs one approval from | Files | Status |", "| :--- | ---: | :--- |"]
    for g in model["groups"]:
        state = STATUS_TEXT[g["status"]] + (f" by {', '.join(g['approved_by'])}" if g["approved_by"] else "")
        lines.append(f"| {_owners_text(g['labels'])} | {len(g['files'])} | {state} |")
    if model["unowned"]:
        lines.append(f"| No code owner | {len(model['unowned'])} | Any reviewer |")
    lines += ["", f"_From `{model['codeowners_path']}`; GitHub's review status on the PR is the final word._", ""]
    return lines


APPR_CSS = r"""
    /* "Who approves what": CODEOWNERS groups, always-visible chip, per-file owner tags */
    .appr-chip {
      appearance: none;
      display: inline-flex;
      align-items: center;
      gap: 0.3rem;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      border-radius: 999px;
      padding: 0.16rem 0.62rem;
      font: 600 0.74rem/1.35 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      cursor: pointer;
      white-space: nowrap;
      max-inline-size: 26rem;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .appr-chip:hover { border-color: var(--text); }
    .appr-chip.is-ok { color: var(--add-fg); border-color: currentColor; }
    .appr-chip.is-wait { color: var(--warn-fg); border-color: currentColor; }
    .appr-long { font-weight: 500; overflow: hidden; text-overflow: ellipsis; }
    @media (max-width: 760px) { .appr-long { display: none; } }
    .arc-tab-appr { margin-top: 0.45rem; }
    .appr-count {
      flex-shrink: 0;
      font-family: ui-monospace, SFMono-Regular, monospace;
      font-size: 0.66rem;
      font-weight: 700;
      padding: 0.06rem 0.38rem;
      border-radius: 999px;
      background: var(--subtle);
      color: var(--muted);
    }
    .appr-count.is-ok { background: var(--add-bg); color: var(--add-fg); }
    .appr-count.is-wait { background: var(--warn-bg); color: var(--warn-fg); }
    .appr-list { display: flex; flex-direction: column; gap: 0.7rem; margin: 0.4rem 0 1rem; }
    .appr-group {
      padding: 0.75rem 0.95rem;
      border: 1px solid var(--border);
      border-inline-start: 3px solid var(--warn-fg);
      border-radius: 10px;
      background: var(--surface);
    }
    .appr-group.is-approved { border-inline-start-color: var(--add-fg); }
    .appr-group.is-maybe { border-inline-start-color: var(--accent); }
    .appr-group.is-none { border-inline-start-color: var(--muted); }
    .appr-group-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 0.3rem 0.8rem; }
    .appr-who { margin: 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: 0.25rem 0.4rem; font-size: 0.93rem; }
    .appr-k {
      font-size: 0.68rem;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      color: var(--muted);
      margin-right: 0.2rem;
    }
    .appr-owner { font-weight: 650; }
    .appr-state { font-size: 0.78rem; font-weight: 650; color: var(--warn-fg); }
    .appr-state.is-approved { color: var(--add-fg); }
    .appr-state.is-maybe { color: var(--accent); }
    .appr-note { margin: 0.35rem 0 0; font-size: 0.82rem; color: var(--muted); }
    .appr-files { margin-top: 0.4rem; }
    .appr-files > summary { cursor: pointer; font-size: 0.82rem; color: var(--muted); }
    .appr-files ul { margin: 0.35rem 0 0; padding-inline-start: 1.1rem; display: grid; gap: 0.2rem; font-size: 0.82rem; }
    .appr-files code { overflow-wrap: anywhere; }
    .appr-foot { margin: 0.4rem 0 0; font-size: 0.8rem; color: var(--muted); max-width: 80ch; }
    .appr-tag {
      font-size: 0.66rem;
      font-weight: 650;
      padding: 0.02rem 0.42rem;
      border-radius: 999px;
      border: 1px solid var(--border);
      color: var(--muted);
      white-space: nowrap;
    }
"""


def render_script() -> str:
    """Owner tags on file cards, and approval states that follow live reviews from the GitHub panel."""
    return r"""<script>(() => {
  const el = document.getElementById("appr-data");
  if (!el) return;
  let data; try { data = JSON.parse(el.textContent); } catch (_) { return; }
  document.querySelectorAll(".hunk-card[data-path]").forEach((card) => {
    const labels = data.files[card.dataset.path];
    const wrap = card.querySelector(".hunk-title-wrap");
    if (!labels || !wrap || wrap.querySelector(".appr-tag")) return;
    const tag = document.createElement("span");
    tag.className = "appr-tag";
    tag.textContent = "Owners: " + labels.join(" or ");
    tag.title = "Needs one approval from " + labels.join(" or ");
    wrap.appendChild(tag);
  });
  // Live reviews from the GitHub panel: recompute which groups an approval now covers.
  const covers = (owner, login) => {
    const name = owner.replace(/^@/, "");
    if (!name.includes("/")) return name.toLowerCase() === login.toLowerCase();
    const team = data.members[name];
    return Array.isArray(team) && team.some((m) => m.toLowerCase() === login.toLowerCase());
  };
  document.addEventListener("unmaze:gh-reviews", (ev) => {
    const reviews = (ev.detail && ev.detail.reviews) || [];
    const approvers = reviews.filter((r) => r && r.state === "APPROVED" && r.author !== data.author).map((r) => r.author);
    data.groups.forEach((g, i) => {
      const by = approvers.filter((a) => g.owners.some((o) => covers(o, a)));
      const card = document.querySelector('[data-appr-group="' + i + '"]');
      if (!card || !by.length) return;
      card.className = "appr-group is-approved";
      const st = card.querySelector("[data-appr-state]");
      if (st) { st.className = "appr-state is-approved"; st.textContent = "Approved by " + by.join(", "); }
    });
    const done = document.querySelectorAll(".appr-group.is-approved[data-appr-group]").length;
    const chip = document.querySelector("[data-appr-chip] .appr-text");
    if (chip && data.groups.length) chip.textContent = done + "/" + data.groups.length + " approvals";
  });
})();</script>"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Map changed files to their CODEOWNERS owners.")
    sub = parser.add_subparsers(dest="command", required=True)
    own = sub.add_parser("owners", help="Print each path's owners (last matching line wins)")
    own.add_argument("--codeowners", required=True, help="Path to a CODEOWNERS file")
    own.add_argument("paths", nargs="+")
    args = parser.parse_args(argv)
    rules = parse_codeowners(Path(args.codeowners).read_text(encoding="utf-8"))
    for p in args.paths:
        owners, line = owners_for(p, rules)
        print(f"{p}\t{' '.join(owners) or '(no owner)'}\t{('line ' + str(line)) if line else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
