"""Parse CODEOWNERS and match changed paths."""

from __future__ import annotations

import re
from typing import Any


CODEOWNERS_PATHS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")


MAX_TEAMS_TO_RESOLVE = 25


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
