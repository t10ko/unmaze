"""Assign diff slices to surfaces and areas in the filter tree."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any


CANONICAL_SURFACE_ORDER = [
    "Frontend",
    "Backend & API",
    "Database & Contracts",
    "Tests & QA",
    "Infra & Config",
]

ACRONYM_WORDS = {"api", "sql", "ui", "ux", "db", "di", "http", "https", "qa", "id", "ids", "url", "jwt", "sso", "cli", "pr", "css", "dom", "html", "rpc"}

GENERIC_PATH_PARTS = {
    "src", "app", "apps", "packages", "lib", "internal", "pkg", "cmd",
    "server", "backend", "frontend", "web", "client", "ui", "api", "routes",
    "controllers", "handlers", "services", "components", "pages", "views",
    "hooks", "migrations", "db", "__tests__", "tests", "test", "config",
    "utils", "helpers", "common", "shared", "modules", "features",
}

STRIP_FILE_EXTS_RE = re.compile(
    r"(\.(test|spec|stories|d))?\.(tsx?|jsx?|mjs|cjs|vue|svelte|css|scss|less|py|go|rs|java|kt|rb|php|sql|prisma|graphql|proto|ya?ml|json|toml|lock|md|sh)$",
    re.IGNORECASE,
)


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-") or "general"


def _humanize_words(raw: str) -> str:
    s = re.sub(r"^\d{6,}[_-]?", "", raw.strip())
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    parts = [p for p in re.split(r"[\s_\-./]+", s) if p]
    if not parts:
        return "Core Module"
    out = []
    for w in parts:
        lw = w.lower()
        if lw in ACRONYM_WORDS:
            out.append(lw.upper() if lw != "ids" else "IDs")
        else:
            out.append(w[0].upper() + w[1:] if len(w) > 1 else w.upper())
    return " ".join(out)


def clean_area_label(raw_label: str) -> str:
    """Guarantee area labels represent semantic app parts and never exact filenames."""
    txt = str(raw_label or "").strip()
    if not txt:
        return "General"
    # If a path or filename with extension was passed, strip folder prefix and file extensions
    if "/" in txt or STRIP_FILE_EXTS_RE.search(txt):
        base = PurePosixPath(txt).name
        base = STRIP_FILE_EXTS_RE.sub("", base)
        return _humanize_words(base)
    return txt


def normalize_surface_label(raw_surface: str) -> str:
    low = str(raw_surface or "").strip().lower()
    if not low:
        return "Backend & API"
    if low in {"fe", "frontend", "ui", "web", "client"}:
        return "Frontend"
    if low in {"be", "backend", "api", "server", "service", "services", "backend & api"}:
        return "Backend & API"
    if low in {"db", "data", "database", "schema", "contracts", "database & contracts", "sql"}:
        return "Database & Contracts"
    if low in {"test", "tests", "qa", "verification", "testing", "tests & qa"}:
        return "Tests & QA"
    if low in {"infra", "config", "devops", "ci", "build", "boilerplate", "mechanical", "infra & config"}:
        return "Infra & Config"
    return str(raw_surface).strip()


def infer_file_scope(
    file_obj: dict[str, Any], *, is_mechanical: bool = False, step_layer: str = ""
) -> tuple[str, str]:
    """Infer `(surface_label, area_label)` without ever exposing raw filenames."""
    fpath = str(file_obj.get("path") or "")
    cat = str(file_obj.get("category") or "")
    p = PurePosixPath(fpath)
    parts_low = [seg.lower() for seg in p.parts[:-1]]
    name_low = p.name.lower()
    stem_clean = STRIP_FILE_EXTS_RE.sub("", p.name)

    if (
        is_mechanical
        or cat == "generated_or_lockfile"
        or name_low in {"index.ts", "index.js", "__init__.py", "package.json"}
        or name_low.endswith((".lock", "lock.yaml", "lock.json"))
        or (parts_low and parts_low[0] in {"config", ".github", "infra", "deploy", "scripts"})
    ):
        surface = "Infra & Config"
    elif (
        cat == "test"
        or any(seg in {"__tests__", "tests", "test", "e2e", "cypress"} for seg in parts_low)
        or ".test." in name_low
        or ".spec." in name_low
        or name_low.endswith("_test.go")
        or name_low.startswith("test_")
    ):
        surface = "Tests & QA"
    elif (
        name_low.endswith((".tsx", ".jsx", ".vue", ".svelte", ".css", ".scss", ".less"))
        or any(seg in {"frontend", "client", "web", "ui", "components", "pages", "views", "hooks", "drawers", "modals"} for seg in parts_low)
    ):
        surface = "Frontend"
    elif (
        name_low.endswith((".sql", ".prisma", ".graphql", ".proto"))
        or any(seg in {"migrations", "schema", "schemas", "db", "contracts"} for seg in parts_low)
        or stem_clean.lower() in {"types", "schema", "models", "contracts"}
        or step_layer == "contracts"
    ):
        surface = "Database & Contracts"
    else:
        surface = "Backend & API"

    # Pick semantic module/feature part (never a filename)
    specific_dirs = [seg for seg in p.parts[:-1] if seg.lower() not in GENERIC_PATH_PARTS]
    if specific_dirs:
        area = _humanize_words(specific_dirs[-1])
    elif surface == "Infra & Config":
        if "config" in parts_low or stem_clean.lower() in {"container", "di", "env"}:
            area = "App Wiring & Config"
        else:
            area = "Exports & Dependencies"
    elif surface == "Tests & QA":
        base_topic = re.sub(r"[_-]?(test|spec)s?$", "", stem_clean, flags=re.IGNORECASE)
        area = f"{_humanize_words(base_topic)} Tests" if base_topic else "Automated Tests"
    elif "routes" in parts_low or "controllers" in parts_low or "api" in parts_low:
        area = f"{_humanize_words(stem_clean)} API"
    elif "migrations" in parts_low or name_low.endswith(".sql"):
        area = f"{_humanize_words(stem_clean)} Schema"
    else:
        area = _humanize_words(stem_clean)

    return surface, area


def resolve_slice_scope(
    file_obj: dict[str, Any],
    *,
    plan_file_scopes: dict[str, Any],
    step_scope: dict[str, Any] | None,
    is_mechanical: bool = False,
    step_layer: str = "",
) -> tuple[str, str, str, str]:
    """Return `(surface_id, surface_label, area_id, area_label)`."""
    fpath = file_obj["path"]
    override = plan_file_scopes.get(fpath) if isinstance(plan_file_scopes, dict) else None
    if isinstance(override, dict) and (override.get("surface") or override.get("area")):
        surf_lbl = normalize_surface_label(override.get("surface") or "")
        area_lbl = clean_area_label(override.get("area") or surf_lbl)
    elif isinstance(step_scope, dict) and (step_scope.get("surface") or step_scope.get("area")):
        surf_lbl = normalize_surface_label(step_scope.get("surface") or "")
        area_lbl = clean_area_label(step_scope.get("area") or surf_lbl)
    else:
        surf_lbl, area_lbl = infer_file_scope(
            file_obj, is_mechanical=is_mechanical, step_layer=step_layer
        )
    surf_id = _slugify(surf_lbl)
    area_id = f"{surf_id}__{_slugify(area_lbl)}"
    return surf_id, surf_lbl, area_id, area_lbl


def assign_slice_scopes(
    plan: dict[str, Any], hunk_map: dict[str, dict], file_map: dict[str, dict],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Annotate step and appendix slices with area IDs and collect the filter tree."""
    steps = plan["steps"]
    mech_groups = (plan.get("mechanical") or {}).get("groups") or []
    plan_file_scopes: dict[str, Any] = plan.get("file_scopes") or {}
    surface_registry: dict[str, dict[str, Any]] = {}

    def register_scope_usage(
        surf_id: str, surf_lbl: str, area_id: str, area_lbl: str, main_step_idx: int | None
    ) -> None:
        s_node = surface_registry.setdefault(
            surf_id,
            {"id": surf_id, "label": surf_lbl, "step_indices": set(), "areas_map": {}},
        )
        a_node = s_node["areas_map"].setdefault(
            area_id,
            {"id": area_id, "label": area_lbl, "step_indices": set()},
        )
        if main_step_idx is not None:
            s_node["step_indices"].add(main_step_idx)
            a_node["step_indices"].add(main_step_idx)

    # Assign scopes to every slice in Steps 1..N and Mechanical groups
    for idx, st in enumerate(steps, start=1):
        st_scope = st.get("scope") if isinstance(st.get("scope"), dict) else None
        st_area_ids: list[str] = []
        for sl in st["_slices"]:
            h_obj = hunk_map[sl["hunk_id"]]
            f_obj = file_map[h_obj["file_path"]]
            surf_id, surf_lbl, area_id, area_lbl = resolve_slice_scope(
                f_obj,
                plan_file_scopes=plan_file_scopes,
                step_scope=st_scope,
                is_mechanical=False,
                step_layer=st["layer"],
            )
            sl["_area_id"] = area_id
            sl["_area_label"] = area_lbl
            if area_id not in st_area_ids:
                st_area_ids.append(area_id)
            register_scope_usage(surf_id, surf_lbl, area_id, area_lbl, idx)
        st["_area_ids"] = st_area_ids

    mech_area_ids: list[str] = []
    for grp in mech_groups:
        grp_scope = grp.get("scope") if isinstance(grp.get("scope"), dict) else None
        for sl in grp["_slices"]:
            h_obj = hunk_map[sl["hunk_id"]]
            f_obj = file_map[h_obj["file_path"]]
            surf_id, surf_lbl, area_id, area_lbl = resolve_slice_scope(
                f_obj,
                plan_file_scopes=plan_file_scopes,
                step_scope=grp_scope,
                is_mechanical=True,
                step_layer="",
            )
            sl["_area_id"] = area_id
            sl["_area_label"] = area_lbl
            if area_id not in mech_area_ids:
                mech_area_ids.append(area_id)
            register_scope_usage(surf_id, surf_lbl, area_id, area_lbl, None)

    def _surface_sort_key(item: dict[str, Any]) -> tuple[int, str]:
        lbl = item["label"]
        if lbl in CANONICAL_SURFACE_ORDER:
            return (CANONICAL_SURFACE_ORDER.index(lbl), lbl)
        # Custom surfaces appear right after Database & Contracts, ahead of Tests & Infra
        return (2, lbl)

    surfaces_tree: list[dict[str, Any]] = []
    for s_node in sorted(surface_registry.values(), key=_surface_sort_key):
        areas_sorted = sorted(
            s_node["areas_map"].values(),
            key=lambda a: (min(a["step_indices"]) if a["step_indices"] else 9999, a["label"]),
        )
        surfaces_tree.append(
            {
                "id": s_node["id"],
                "label": s_node["label"],
                "step_indices": s_node["step_indices"],
                "areas": areas_sorted,
            }
        )

    return surfaces_tree, mech_area_ids
