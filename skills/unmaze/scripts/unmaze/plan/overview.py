"""Validate source links and ship facts, and group the changed files."""

from __future__ import annotations

from typing import Any

from unmaze.markup import safe_http_url


# "Ship facts": every review states each operational fact explicitly, including "none".
SHIP_FACT_FIELDS: list[tuple[str, str]] = [
    ("schema_migrations", "Schema migrations"),
    ("data_backfills", "Data backfills or one-off scripts"),
    ("config_and_secrets", "Config, env vars or secrets"),
    ("feature_flags", "Feature flags"),
    ("dependencies", "New or upgraded dependencies"),
    ("api_contracts", "API, event or contract changes"),
    ("deploy_order", "Deploy order or rollout steps"),
]
SHIP_FACT_NONE_VALUES = {"none", "no", "n/a", "na", "nothing", "-", "—"}
SHIP_FACT_UNKNOWN_VALUES = {"unknown", "not checked", "unchecked", "unsure"}

VALID_LINK_KINDS = {
    "ticket": "Ticket",
    "design": "Design",
    "spec": "Spec",
    "docs": "Docs",
    "other": "Link",
}
MAX_OVERVIEW_LINKS = 6

# Top-level folders that hold several deployable units (`apps/analytics`, `packages/ui`, ...).
MONOREPO_CONTAINER_DIRS = {
    "apps", "packages", "services", "libs", "modules", "crates", "plugins", "projects", "cmd",
}
MAX_FOOTPRINT_ROWS = 8


def classify_ship_fact(value: str) -> str:
    """Return `none`, `unknown`, or `present` for one ship-fact answer."""
    norm = value.strip().rstrip(".").strip().lower()
    if norm in SHIP_FACT_NONE_VALUES:
        return "none"
    if norm in SHIP_FACT_UNKNOWN_VALUES:
        return "unknown"
    return "present"


def validate_ship_facts(raw: Any, errors: list[str]) -> list[dict[str, str]]:
    """Every review must answer each ship fact explicitly (`"none"` is a valid, useful answer)."""
    example = ", ".join(f'"{key}": "none"' for key, _ in SHIP_FACT_FIELDS[:2])
    if not isinstance(raw, dict):
        errors.append(
            "Ship Facts Check FAILED — `overview.ship_facts` is required so reviewers see what ships besides code.\n"
            f"  Answer every key with a short sentence, or `\"none\"` / `\"unknown\"`: "
            f"{', '.join(key for key, _ in SHIP_FACT_FIELDS)}.\n"
            f"  Example: {{{example}, ...}}"
        )
        return []
    known = {key for key, _ in SHIP_FACT_FIELDS}
    for key in raw:
        if key not in known:
            errors.append(
                f"`overview.ship_facts.{key}` is not a known ship fact. "
                f"Use only: {', '.join(key for key, _ in SHIP_FACT_FIELDS)}."
            )
    facts: list[dict[str, str]] = []
    missing: list[str] = []
    for key, label in SHIP_FACT_FIELDS:
        value = raw.get(key)
        if not isinstance(value, str) or not value.strip():
            missing.append(key)
            continue
        facts.append({"key": key, "label": label, "value": value.strip(), "status": classify_ship_fact(value)})
    if missing:
        errors.append(
            f"Ship Facts Check FAILED — `overview.ship_facts` is missing {', '.join(f'`{m}`' for m in missing)}. "
            f"Answer each one with a short sentence, or `\"none\"` when the PR has none (say it out loud), "
            f"or `\"unknown\"` when you couldn't check."
        )
    return facts


def validate_overview_links(raw: Any, errors: list[str]) -> list[dict[str, str]]:
    """Validate the ticket / design / spec links row shown under the Overview title."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        errors.append("`overview.links` must be an array of `{kind, label, url}` objects.")
        return []
    if len(raw) > MAX_OVERVIEW_LINKS:
        errors.append(
            f"`overview.links` has {len(raw)} links; keep at most {MAX_OVERVIEW_LINKS} "
            f"(the main ticket, design file and spec matter most)."
        )
    links: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for l_idx, item in enumerate(raw):
        if not isinstance(item, dict):
            errors.append(f"`overview.links[{l_idx}]` must be an object.")
            continue
        kind = str(item.get("kind") or "other").strip().lower()
        if kind not in VALID_LINK_KINDS:
            errors.append(
                f"`overview.links[{l_idx}].kind` must be one of: {', '.join(VALID_LINK_KINDS)}."
            )
            continue
        url = safe_http_url(item.get("url"))
        if not url:
            errors.append(f"`overview.links[{l_idx}].url` must be an absolute http(s) URL.")
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        label = str(item.get("label") or "").strip() or VALID_LINK_KINDS[kind]
        links.append({"kind": kind, "label": label, "url": url})
    return links


def collect_overview_links(plan: dict[str, Any]) -> list[dict[str, str]]:
    """Declared links plus any Figma file a screenshot points at (when no design link covers it)."""
    overview = plan.get("overview") or {}
    links = list(overview.get("_links") or [])
    seen = {lk["url"] for lk in links}
    design_count = sum(1 for lk in links if lk["kind"] == "design")
    visual_lists = [overview.get("visuals") or []] + [st.get("visuals") or [] for st in plan.get("steps") or []]
    for visuals in visual_lists:
        for vis in visuals:
            if not isinstance(vis, dict):
                continue
            figma_url = safe_http_url(vis.get("figma_url"))
            if not figma_url or figma_url in seen or design_count >= 2:
                continue
            seen.add(figma_url)
            design_count += 1
            links.append({"kind": "design", "label": "Figma", "url": figma_url})
    return links


def detect_deployable_unit(path: str) -> str:
    """Best-effort deployable unit for a file path: `apps/analytics`, `docs`, or `(repo root)`."""
    parts = [p for p in path.split("/") if p]
    if len(parts) <= 1:
        return "(repo root)"
    if parts[0] in MONOREPO_CONTAINER_DIRS and len(parts) > 2:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def _path_under(path: str, prefix: str) -> bool:
    clean = prefix.strip().strip("/")
    return path == clean or path.startswith(clean + "/")


def validate_footprint_decl(raw: Any, manifest: dict[str, Any], errors: list[str]) -> list[dict[str, Any]]:
    """Optional `overview.footprint` notes: `[{path, label?, change, entry_points?}]`, each matching files."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        errors.append("`overview.footprint` must be an array of `{path, label, change, entry_points}` objects.")
        return []
    file_paths = [f["path"] for f in manifest.get("files", [])]
    decls: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for f_idx, item in enumerate(raw):
        if not isinstance(item, dict):
            errors.append(f"`overview.footprint[{f_idx}]` must be an object.")
            continue
        prefix = str(item.get("path") or "").strip().strip("/")
        if not prefix:
            errors.append(f"`overview.footprint[{f_idx}].path` must name a folder or file the PR touches.")
            continue
        if prefix in seen_paths:
            errors.append(f"`overview.footprint` lists `{prefix}` twice.")
            continue
        seen_paths.add(prefix)
        if not any(_path_under(fp, prefix) for fp in file_paths):
            errors.append(
                f"`overview.footprint[{f_idx}].path` (`{prefix}`) matches zero changed files. "
                f"Use a folder prefix such as `{detect_deployable_unit(file_paths[0]) if file_paths else 'src'}`."
            )
            continue
        change = str(item.get("change") or "").strip()
        if not change:
            errors.append(f"`overview.footprint[{f_idx}].change` must say in one short sentence what changed there.")
        entry_points = item.get("entry_points") or []
        if not isinstance(entry_points, list) or not all(isinstance(e, str) for e in entry_points):
            errors.append(f"`overview.footprint[{f_idx}].entry_points` must be an array of strings.")
            entry_points = []
        decls.append(
            {
                "path": prefix,
                "label": str(item.get("label") or "").strip(),
                "change": change,
                "entry_points": [e.strip() for e in entry_points if e.strip()][:5],
            }
        )
    return decls


def build_change_footprint(manifest: dict[str, Any], plan: dict[str, Any]) -> list[dict[str, Any]]:
    """Group every changed file into a deployable unit (declared prefixes first, then auto-detected)."""
    decls: list[dict[str, Any]] = list((plan.get("overview") or {}).get("_footprint_decl") or [])
    rows: dict[str, dict[str, Any]] = {}
    for decl in decls:
        rows[decl["path"]] = {**decl, "declared": True, "files": [], "additions": 0, "deletions": 0}
    for f in manifest.get("files", []):
        path = f["path"]
        matches = [d["path"] for d in decls if _path_under(path, d["path"])]
        key = max(matches, key=len) if matches else detect_deployable_unit(path)
        row = rows.setdefault(
            key,
            {
                "path": key,
                "label": "",
                "change": "",
                "entry_points": [],
                "declared": False,
                "files": [],
                "additions": 0,
                "deletions": 0,
            },
        )
        row["files"].append(path)
        row["additions"] += int(f.get("additions") or 0)
        row["deletions"] += int(f.get("deletions") or 0)
    declared_rows = [rows[d["path"]] for d in decls]
    auto_rows = sorted(
        (r for r in rows.values() if not r["declared"]),
        key=lambda r: (-(r["additions"] + r["deletions"]), r["path"]),
    )
    return declared_rows + auto_rows
