"""Compute approval groups and the fewest remaining approvals."""

from __future__ import annotations

import itertools
import math
from typing import Any

from unmaze.owners.rules import is_team, owner_label, owners_for, parse_codeowners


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
