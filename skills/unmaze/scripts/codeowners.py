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
import itertools
import json
import math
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


MAX_EXACT_COMBOS = 200_000


def _owner_classes(
    groups_owners: list[list[str]], pending: list[int], exclude: set[str]
) -> list[dict[str, Any]] | None:
    """Owners of the pending groups, merged when they cover the same groups ("platform or platform-fifth").

    Ordered by groups covered (most first), then first appearance. None when some pending group
    has no owner left after `exclude`.
    """
    hits: dict[str, set[int]] = {}
    for i in pending:
        usable = [o for o in groups_owners[i] if o not in exclude]
        if not usable:
            return None
        for o in usable:
            hits.setdefault(o, set()).add(i)
    classes: dict[frozenset[int], dict[str, Any]] = {}
    for o, covered in hits.items():
        classes.setdefault(frozenset(covered), {"owners": [], "hits": frozenset(covered)})["owners"].append(o)
    return sorted(classes.values(), key=lambda c: -len(c["hits"]))


def _min_cover(classes: list[dict[str, Any]], pending: list[int]) -> list[dict[str, Any]]:
    """Exact fewest classes covering every pending group; greedy once the search would get too big."""
    need = set(pending)
    tried = 0
    for k in range(1, len(classes) + 1):
        tried += math.comb(len(classes), k)
        if tried > MAX_EXACT_COMBOS:
            break
        for combo in itertools.combinations(classes, k):
            if need <= set().union(*(c["hits"] for c in combo)):
                return list(combo)
    left, picked = set(need), []
    while left:
        best = max(classes, key=lambda c: len(c["hits"] & left))
        picked.append(best)
        left -= best["hits"]
    return picked


def _short_owner(owners: list[str], members: dict[str, list[str] | None], author: str = "") -> str:
    """The owner of a class to name in the short chip.

    The author's own team comes first when someone else in it can approve, since teammates are
    usually the quickest approvers; otherwise the most specific owner (a person, else the smallest
    known team). Among several of the author's teams, the smallest wins.
    """

    def size(o: str) -> float:
        if not is_team(o):
            return 1
        team = members.get(o.lstrip("@"))
        return len(team) if team is not None else float("inf")

    def authors_team(o: str) -> bool:
        team = members.get(o.lstrip("@")) if is_team(o) else None
        if not author or not team:
            return False
        logins = {m.lower() for m in team}
        return author.lower() in logins and len(logins) > 1

    def only_author(o: str) -> bool:
        if not author:
            return False
        if not is_team(o):
            return o.lstrip("@").lower() == author.lower()
        team = members.get(o.lstrip("@"))
        return team is not None and {m.lower() for m in team} == {author.lower()}

    mine = [o for o in owners if authors_team(o)]
    others = [o for o in owners if not only_author(o)]
    return owner_label(min(mine or others or owners, key=size))


def _plan_out(
    cover: list[dict[str, Any]], members: dict[str, list[str] | None], author: str = ""
) -> list[dict[str, Any]]:
    return [
        {
            "owners": c["owners"],
            "labels": [owner_label(o) for o in c["owners"]],
            "short": _short_owner(c["owners"], members, author),
        }
        for c in cover
    ]


def plan_approvals(
    groups_owners: list[list[str]], pending: list[int], members: dict[str, list[str] | None], author: str = ""
) -> dict[str, Any]:
    """The fewest approvals that cover every pending group, and the best plan without catch-all owners.

    A catch-all owner is listed on every pending group (like an admins team), so one approval
    from them covers everything; `alt_plan` says what it takes without them (None when it can't
    be done or there is no catch-all).
    """
    if not pending:
        return {"needed": 0, "plan": [], "catch_all": [], "catch_all_labels": [], "alt_plan": None}
    classes = _owner_classes(groups_owners, pending, set()) or []
    plan = _min_cover(classes, pending)
    catch_all = [o for c in classes if len(pending) > 1 and len(c["hits"]) == len(pending) for o in c["owners"]]
    alt = None
    if catch_all:
        alt_classes = _owner_classes(groups_owners, pending, set(catch_all))
        alt = _plan_out(_min_cover(alt_classes, pending), members, author) if alt_classes else None
    return {
        "needed": len(plan),
        "plan": _plan_out(plan, members, author),
        "catch_all": catch_all,
        "catch_all_labels": [owner_label(o) for o in catch_all],
        "alt_plan": alt,
    }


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

    pending = [i for i, g in enumerate(out_groups) if g["status"] != "approved"]
    plans = plan_approvals([g["owners"] for g in out_groups], pending, members, author)

    return {
        "codeowners_path": str(info.get("codeowners_path") or ".github/CODEOWNERS"),
        "author": author,
        "groups": out_groups,
        "unowned": unowned,
        **plans,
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
    return "wait" if model["needed"] else "ok"


def _owners_text(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " or " + labels[-1]


def plan_text(plan: list[dict[str, Any]]) -> str:
    """`platform or platform-fifth, plus dev`: one approval from each part."""
    return ", plus ".join(" or ".join(c["labels"]) for c in plan)


def chip_text(model: dict[str, Any]) -> str:
    """The top-bar chip: who is still needed, in at most two names."""
    if not model["total_groups"]:
        return "No code owners"
    if not model["needed"]:
        return "Owners approved"
    if model["needed"] <= 2:
        return "Needs " + " + ".join(c["short"] for c in model["plan"])
    return f'Needs {model["needed"]} approvals'


def summary_sentences(model: dict[str, Any]) -> list[str]:
    """Plain-text lead for the page, the chip's tooltip and the Markdown summary."""
    if not model["total_groups"]:
        return ["No changed file has a code owner, so any reviewer the repo accepts can approve."]
    if not model["needed"]:
        return ["Every group of code owners has approved."]
    rest = " left" if model["approved_groups"] else ""
    if model["needed"] == 1:
        out = [f"One approval covers everything{rest}: {plan_text(model['plan'])}."]
    else:
        out = [f"Fewest approvals that cover everything{rest}: {model['needed']} — {plan_text(model['plan'])}."]
    if model.get("alt_plan"):
        out.append(f"Without {_owners_text(model['catch_all_labels'])}: {plan_text(model['alt_plan'])}.")
    return out


def _plan_html(plan: list[dict[str, Any]]) -> str:
    return ", plus ".join(f"<strong>{_esc(' or '.join(c['labels']))}</strong>" for c in plan)


def render_topbar_chip_html(model: dict[str, Any], panel_index: int) -> str:
    """Always-visible chip in the top bar: who is still needed; details in the tooltip and the page."""
    tone = _tone(model)
    text = chip_text(model)
    tip = " ".join(summary_sentences(model))
    ico = "✓" if tone == "ok" else "◷"
    return (
        f'<button type="button" class="appr-chip is-{tone}" data-goto-index="{panel_index}" '
        f'data-appr-chip title="{_esc(tip)}" aria-label="{_esc(text)}: open {SECTION_TITLE}">'
        f'<span class="appr-ico" aria-hidden="true">{ico}</span>'
        f'<span class="appr-text">{_esc(text)}</span>'
        f"</button>"
    )


def _badge(model: dict[str, Any]) -> tuple[str, str]:
    if not model["total_groups"]:
        return "—", "No code owners"
    if not model["needed"]:
        return "✓", "All code owners approved"
    n = model["needed"]
    return str(n), f"{n} approval{'s' if n != 1 else ''} still needed"


def render_sidebar_tab_html(model: dict[str, Any], panel_index: int) -> str:
    tone = _tone(model)
    count, tip = _badge(model)
    return (
        f'<button type="button" class="arc-tab arc-tab-appr" data-panel-index="{panel_index}">'
        f'<span class="arc-ch-num" aria-hidden="true">✓</span>'
        f'<span class="arc-tab-label">{SECTION_TITLE}</span>'
        f'<span class="appr-count is-{tone}" title="{_esc(tip)}" aria-label="{_esc(tip)}">{count}</span>'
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
    if model["needed"]:
        rest = " left" if model["approved_groups"] else ""
        lead = (
            f"One approval covers everything{rest}: {_plan_html(model['plan'])}."
            if model["needed"] == 1
            else f"Fewest approvals that cover everything{rest}: {model['needed']} — {_plan_html(model['plan'])}."
        )
        summary = f'<p class="lead-text">{lead}</p>'
        if model.get("alt_plan"):
            summary += (
                f'<p class="appr-alt">Without {_esc(_owners_text(model["catch_all_labels"]))}: '
                f'{_plan_html(model["alt_plan"])}.</p>'
            )
    else:
        summary = f'<p class="lead-text">{_esc(summary_sentences(model)[0])}</p>'
    summary = f"<div data-appr-summary>{summary}</div>"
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
    if not model["needed"]:
        return "Approvals · all owners approved"
    n = model["needed"]
    return f"Approvals · {n} still needed"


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
        "groups": [{"owners": g["owners"], "status": g["status"]} for g in model["groups"]],
        "members": model.get("team_members") or {},
    }
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/json" id="appr-data">{data}</script>'


def render_markdown(model: dict[str, Any]) -> list[str]:
    lines = [f"## {SECTION_TITLE}", "", " ".join(summary_sentences(model)), ""]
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
    .appr-alt { margin: 0.1rem 0 0.6rem; color: var(--muted); }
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
    """Owner tags on file cards, and approvals that follow newer reviews (live connector or snapshot doc).

    The plan logic mirrors `plan_approvals` so the chip, badge and page agree with the build.
    """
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
  const name = (o) => o.replace(/^@/, "");
  const label = (o) => { const n = name(o); return n.includes("/") ? n.slice(n.indexOf("/") + 1) : n; };
  // true / false, or null when the owner is a team whose members can't be read.
  const covers = (owner, login) => {
    const n = name(owner);
    if (!n.includes("/")) return n.toLowerCase() === login.toLowerCase();
    const team = data.members[n];
    return Array.isArray(team) ? team.some((m) => m.toLowerCase() === login.toLowerCase()) : null;
  };
  const size = (o) => { const n = name(o); if (!n.includes("/")) return 1; const t = data.members[n]; return Array.isArray(t) ? t.length : Infinity; };
  // The author's own team first when someone else in it can approve; else the most specific owner.
  const authorsTeam = (o) => {
    const n = name(o); const t = n.includes("/") ? data.members[n] : null;
    if (!data.author || !Array.isArray(t)) return false;
    const logins = new Set(t.map((m) => String(m).toLowerCase()));
    return logins.has(String(data.author).toLowerCase()) && logins.size > 1;
  };
  const onlyAuthor = (o) => {
    const n = name(o); const a = String(data.author || "").toLowerCase();
    if (!a) return false;
    if (!n.includes("/")) return n.toLowerCase() === a;
    const t = data.members[n];
    return Array.isArray(t) && t.length > 0 && t.every((m) => String(m).toLowerCase() === a);
  };
  const shortOf = (owners) => {
    const mine = owners.filter(authorsTeam);
    const others = owners.filter((o) => !onlyAuthor(o));
    const pool = mine.length ? mine : others.length ? others : owners;
    return label(pool.reduce((best, o) => (size(o) < size(best) ? o : best)));
  };
  function classes(pending, exclude) {
    const hits = new Map();
    for (const i of pending) {
      const usable = data.groups[i].owners.filter((o) => !exclude.has(o));
      if (!usable.length) return null;
      usable.forEach((o) => { if (!hits.has(o)) hits.set(o, new Set()); hits.get(o).add(i); });
    }
    const byKey = new Map();
    hits.forEach((set, o) => {
      const key = [...set].sort((a, b) => a - b).join(",");
      if (!byKey.has(key)) byKey.set(key, { owners: [], hits: set });
      byKey.get(key).owners.push(o);
    });
    return [...byKey.values()].sort((a, b) => b.hits.size - a.hits.size);
  }
  function minCover(list, pending) {
    const full = (combo) => pending.every((i) => combo.some((c) => c.hits.has(i)));
    let budget = 200000, found = null;
    const pickFrom = (start, k, combo) => {
      if (found || budget <= 0) return;
      if (combo.length === k) { budget -= 1; if (full(combo)) found = combo.slice(); return; }
      for (let j = start; j < list.length && !found; j++) { combo.push(list[j]); pickFrom(j + 1, k, combo); combo.pop(); }
    };
    for (let k = 1; k <= list.length && !found && budget > 0; k++) pickFrom(0, k, []);
    if (found) return found;
    const left = new Set(pending), picked = [];
    while (left.size) {
      const best = list.reduce((a, b) => ([...b.hits].filter((i) => left.has(i)).length > [...a.hits].filter((i) => left.has(i)).length ? b : a));
      picked.push(best); best.hits.forEach((i) => left.delete(i));
    }
    return picked;
  }
  const out = (cover) => cover.map((c) => ({ labels: c.owners.map(label), short: shortOf(c.owners) }));
  function plan(pending) {
    if (!pending.length) return { needed: 0, plan: [], catchAll: [], alt: null };
    const list = classes(pending, new Set()) || [];
    const best = minCover(list, pending);
    const catchAll = pending.length > 1 ? list.filter((c) => c.hits.size === pending.length).flatMap((c) => c.owners) : [];
    let alt = null;
    if (catchAll.length) { const rest = classes(pending, new Set(catchAll)); alt = rest ? out(minCover(rest, pending)) : null; }
    return { needed: best.length, plan: out(best), catchAll: catchAll.map(label), alt };
  }
  const orText = (labels) => labels.length === 1 ? labels[0] : labels.slice(0, -1).join(", ") + " or " + labels[labels.length - 1];
  const planText = (p) => p.map((c) => c.labels.join(" or ")).join(", plus ");
  function strongPlan(parent, p) {
    p.forEach((c, i) => {
      if (i) parent.appendChild(document.createTextNode(", plus "));
      const s = document.createElement("strong"); s.textContent = c.labels.join(" or "); parent.appendChild(s);
    });
  }
  function apply(reviews) {
    const approvers = reviews.filter((r) => r && r.state === "APPROVED" && r.author !== data.author).map((r) => String(r.author));
    data.groups.forEach((g, i) => {
      const by = [], maybe = [];
      approvers.forEach((a) => {
        const answers = g.owners.map((o) => covers(o, a));
        if (answers.includes(true)) by.push(a); else if (answers.includes(null)) maybe.push(a);
      });
      g.status = by.length ? "approved" : maybe.length ? "maybe" : "waiting";
      const card = document.querySelector('[data-appr-group="' + i + '"]');
      if (!card) return;
      card.className = "appr-group is-" + g.status;
      const st = card.querySelector("[data-appr-state]");
      if (!st) return;
      st.className = "appr-state is-" + g.status;
      st.textContent = by.length ? "Approved by " + by.join(", ")
        : maybe.length ? "Maybe approved by " + maybe.join(", ") + " (team list unreadable)" : "Waiting";
    });
    if (!data.groups.length) return;
    const pending = data.groups.map((g, i) => (g.status === "approved" ? -1 : i)).filter((i) => i >= 0);
    const anyDone = pending.length < data.groups.length;
    const p = plan(pending);
    const rest = anyDone ? " left" : "";
    const lead = p.needed === 0 ? "Every group of code owners has approved."
      : p.needed === 1 ? "One approval covers everything" + rest + ": " + planText(p.plan) + "."
      : "Fewest approvals that cover everything" + rest + ": " + p.needed + " — " + planText(p.plan) + ".";
    const altText = p.alt ? "Without " + orText(p.catchAll) + ": " + planText(p.alt) + "." : "";
    const box = document.querySelector("[data-appr-summary]");
    if (box) {
      const lp = document.createElement("p"); lp.className = "lead-text";
      if (p.needed === 0) lp.textContent = lead;
      else {
        lp.appendChild(document.createTextNode(p.needed === 1 ? "One approval covers everything" + rest + ": "
          : "Fewest approvals that cover everything" + rest + ": " + p.needed + " — "));
        strongPlan(lp, p.plan); lp.appendChild(document.createTextNode("."));
      }
      const nodes = [lp];
      if (p.alt) {
        const ap = document.createElement("p"); ap.className = "appr-alt";
        ap.appendChild(document.createTextNode("Without " + orText(p.catchAll) + ": "));
        strongPlan(ap, p.alt); ap.appendChild(document.createTextNode("."));
        nodes.push(ap);
      }
      box.replaceChildren(...nodes);
    }
    const tone = p.needed ? "wait" : "ok";
    const text = !p.needed ? "Owners approved" : p.needed <= 2 ? "Needs " + p.plan.map((c) => c.short).join(" + ") : "Needs " + p.needed + " approvals";
    const chip = document.querySelector("[data-appr-chip]");
    if (chip) {
      chip.className = "appr-chip is-" + tone;
      chip.title = lead + (altText ? " " + altText : "");
      chip.setAttribute("aria-label", text + ": open Who approves what");
      const ico = chip.querySelector(".appr-ico"); if (ico) ico.textContent = p.needed ? "◷" : "✓";
      const t = chip.querySelector(".appr-text"); if (t) t.textContent = text;
    }
    const badge = document.querySelector(".arc-tab-appr .appr-count");
    if (badge) {
      const tip = p.needed ? p.needed + " approval" + (p.needed === 1 ? "" : "s") + " still needed" : "All code owners approved";
      badge.className = "appr-count is-" + tone;
      badge.textContent = p.needed ? String(p.needed) : "✓";
      badge.title = tip; badge.setAttribute("aria-label", tip);
    }
    const eyebrow = document.querySelector("#step-appr .eyebrow");
    if (eyebrow) eyebrow.textContent = p.needed ? "Approvals · " + p.needed + " still needed" : "Approvals · all owners approved";
  }
  // Newer reviews arrive from the GitHub panel (live connector or a fresher snapshot doc).
  document.addEventListener("unmaze:gh-reviews", (ev) => apply((ev.detail && ev.detail.reviews) || []));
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
