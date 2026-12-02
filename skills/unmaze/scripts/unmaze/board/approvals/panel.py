"""Render the approval chip, file ownership and approval groups."""

from __future__ import annotations

from typing import Any

from unmaze.board.assets import read_asset, render_template
from unmaze.markup import esc, json_script


SECTION_TITLE = "Who approves what"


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
    return ", plus ".join(f"<strong>{esc(' or '.join(c['labels']))}</strong>" for c in plan)


def render_topbar_chip_html(model: dict[str, Any], panel_index: int) -> str:
    """Always-visible chip in the top bar: who is still needed; details in the tooltip and the page."""
    tone = _tone(model)
    text = chip_text(model)
    tip = " ".join(summary_sentences(model))
    ico = "✓" if tone == "ok" else "◷"
    return (
        f'<button type="button" class="appr-chip is-{tone}" data-goto-index="{panel_index}" '
        f'data-appr-chip title="{esc(tip)}" aria-label="{esc(text)}: open {SECTION_TITLE}">'
        f'<span class="appr-ico" aria-hidden="true">{ico}</span>'
        f'<span class="appr-text">{esc(text)}</span>'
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
        f'<span class="appr-count is-{tone}" title="{esc(tip)}" aria-label="{esc(tip)}">{count}</span>'
        f"</button>"
    )


STATUS_TEXT = {"approved": "Approved", "maybe": "Maybe approved", "waiting": "Waiting"}


def render_section_body_html(model: dict[str, Any], file_steps: dict[str, list[tuple[str, str]]]) -> str:
    """The "Who approves what" page. `file_steps` maps a changed path to [(step_id, step label)]."""
    rows: list[str] = []
    for gi, grp in enumerate(model["groups"]):
        who = " or ".join(
            f'<span class="appr-owner" title="{esc(o)}">{esc(lbl)}</span>' for o, lbl in zip(grp["owners"], grp["labels"])
        )
        state = STATUS_TEXT[grp["status"]]
        if grp["approved_by"]:
            state += " by " + ", ".join(esc(a) for a in grp["approved_by"])
        elif grp["maybe_by"]:
            state += " by " + ", ".join(esc(a) for a in grp["maybe_by"]) + " (team list unreadable)"
        notes = []
        if grp["author_inside"]:
            notes.append("The author is in this group, but their own approval doesn't count.")
        files_html = "".join(
            f'<li><code>{esc(p)}</code>'
            + "".join(
                f' <button type="button" class="inline-jump" data-goto-step="{esc(sid)}">{esc(lbl)}</button>'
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
            + "".join(f'<p class="appr-note">{esc(n)}</p>' for n in notes)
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
            f'<ul>{"".join(f"<li><code>{esc(p)}</code></li>" for p in model["unowned"])}</ul></details>'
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
                f'<p class="appr-alt">Without {esc(_owners_text(model["catch_all_labels"]))}: '
                f'{_plan_html(model["alt_plan"])}.</p>'
            )
    else:
        summary = f'<p class="lead-text">{esc(summary_sentences(model)[0])}</p>'
    summary = f"<div data-appr-summary>{summary}</div>"
    unknown = ""
    if model["unknown_teams"]:
        unknown = (
            f'<p class="appr-foot">Couldn\'t read who is in {esc(", ".join(model["unknown_teams"]))}, '
            f'so approvals from people outside the listed users show as "maybe".</p>'
        )
    return render_template(
        "approvals/panel.html",
        title=SECTION_TITLE,
        summary=summary,
        groups=''.join(rows),
        path=esc(model['codeowners_path']),
        unknown=unknown,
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
    return json_script("appr-data", payload)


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


APPR_CSS = read_asset("approvals/approvals.css")


def render_script() -> str:
    """Owner tags on file cards, and approvals that follow newer reviews (live connector or snapshot doc).

    The plan logic mirrors `plan_approvals` so the chip, badge and page agree with the build.
    """
    return "<script>" + read_asset("approvals/approvals.js") + "</script>"
