"""Check diagram topology and ground nodes and calls in the diff."""

from __future__ import annotations

import re
from typing import Any

from unmaze.plan.budget import hunk_review_kind
from unmaze.plan.overview import build_change_footprint


# "How the parts connect" diagram: drawn only when the hard part of the PR is how parts call
# each other. Nodes are parts (services, apps, packages, modules, queues, tables, screens).
DIAGRAM_NODE_STATUSES = {"new", "changed", "unchanged", "planned"}
DIAGRAM_EDGE_STATUSES = {"new", "changed", "removed", "unchanged", "planned"}
DIAGRAM_CHANGE_EDGE_STATUSES = {"new", "changed", "removed"}
DIAGRAM_MAX_NODES = 6
DIAGRAM_MAX_EDGES = 8
DIAGRAM_MIN_REAL_NODES = 3
DIAGRAM_MIN_CHANGED_EDGES = 2
# PRs that change this many code parts must decide explicitly: draw a diagram or say why not.
DIAGRAM_DECISION_MIN_PARTS = 3
EVIDENCE_RE = re.compile(r"^(?P<path>[^:\s]+)(?::L?(?P<line>\d+))?$")


def validate_diagram(raw: Any, manifest: dict[str, Any], errors: list[str]) -> dict[str, Any] | None:
    """Validate `overview.diagram` and enforce the 'is a picture worth it?' gate."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        errors.append("`overview.diagram` must be an object with `nodes` and `edges`.")
        return None
    raw_nodes = raw.get("nodes")
    raw_edges = raw.get("edges")
    if not isinstance(raw_nodes, list) or not isinstance(raw_edges, list):
        errors.append("`overview.diagram` needs `nodes` and `edges` arrays.")
        return None
    if len(raw_nodes) > DIAGRAM_MAX_NODES or len(raw_edges) > DIAGRAM_MAX_EDGES:
        errors.append(
            f"Diagram Size Check FAILED — {len(raw_nodes)} parts and {len(raw_edges)} calls "
            f"(max {DIAGRAM_MAX_NODES} parts, {DIAGRAM_MAX_EDGES} calls). Keep only the parts this PR touches "
            f"plus what they directly call; if it still doesn't fit, drop the diagram and set "
            f"`overview.no_diagram_reason`—the footprint table reads better than a crowded picture."
        )
    file_paths = {f["path"] for f in manifest.get("files", [])}
    nodes: list[dict[str, str]] = []
    node_ids: set[str] = set()
    for n_idx, item in enumerate(raw_nodes):
        if not isinstance(item, dict):
            errors.append(f"`overview.diagram.nodes[{n_idx}]` must be an object.")
            continue
        nid = str(item.get("id") or "").strip()
        label = str(item.get("label") or "").strip()
        status = str(item.get("status") or "").strip().lower()
        if not nid or not label:
            errors.append(f"`overview.diagram.nodes[{n_idx}]` needs an `id` and a short `label`.")
            continue
        if nid in node_ids:
            errors.append(f"`overview.diagram` lists part `{nid}` twice.")
            continue
        if status not in DIAGRAM_NODE_STATUSES:
            errors.append(
                f"`overview.diagram.nodes[{n_idx}].status` must be one of: {', '.join(sorted(DIAGRAM_NODE_STATUSES))}."
            )
            continue
        node_ids.add(nid)
        nodes.append({"id": nid, "label": label[:32], "note": str(item.get("note") or "").strip()[:30], "status": status})

    edges: list[dict[str, Any]] = []
    for e_idx, item in enumerate(raw_edges):
        if not isinstance(item, dict):
            errors.append(f"`overview.diagram.edges[{e_idx}]` must be an object.")
            continue
        src = str(item.get("from") or "").strip()
        dst = str(item.get("to") or "").strip()
        status = str(item.get("status") or "").strip().lower()
        label = str(item.get("label") or "").strip()
        if src not in node_ids or dst not in node_ids:
            errors.append(f"`overview.diagram.edges[{e_idx}]` must connect two listed parts (`from`, `to`).")
            continue
        if status not in DIAGRAM_EDGE_STATUSES:
            errors.append(
                f"`overview.diagram.edges[{e_idx}].status` must be one of: {', '.join(sorted(DIAGRAM_EDGE_STATUSES))}."
            )
            continue
        if not label:
            errors.append(f"`overview.diagram.edges[{e_idx}].label` must name the call (route, event, job or function).")
            continue
        evidence_raw = str(item.get("evidence") or "").strip()
        evidence: dict[str, Any] | None = None
        if evidence_raw:
            m = EVIDENCE_RE.match(evidence_raw)
            if not m:
                errors.append(
                    f"`overview.diagram.edges[{e_idx}].evidence` must look like `path/to/file.py:42`."
                )
                continue
            evidence = {"path": m.group("path"), "line": int(m.group("line")) if m.group("line") else None}
        if status in DIAGRAM_CHANGE_EDGE_STATUSES:
            if not evidence:
                errors.append(
                    f"Diagram Grounding Check FAILED — call `{src} → {dst}` ({status}) has no `evidence`. "
                    f"Point it at the changed file and line that makes or removes the call, or drop the arrow."
                )
                continue
            if evidence["path"] not in file_paths:
                errors.append(
                    f"Diagram Grounding Check FAILED — evidence `{evidence_raw}` for `{src} → {dst}` is not a file "
                    f"this PR changes. New, changed and removed calls must point at a changed file."
                )
                continue
        edges.append(
            {
                "from": src,
                "to": dst,
                "status": status,
                "label": label[:70],
                "async": bool(item.get("async")),
                "evidence": evidence,
            }
        )

    real_nodes = [n for n in nodes if n["status"] != "planned"]
    change_edges = [e for e in edges if e["status"] in DIAGRAM_CHANGE_EDGE_STATUSES]
    worth_it = (
        len(real_nodes) >= DIAGRAM_MIN_REAL_NODES and len(change_edges) >= DIAGRAM_MIN_CHANGED_EDGES
    ) or any(e["async"] for e in change_edges)
    if nodes and not worth_it:
        errors.append(
            f"Diagram Worth-It Check FAILED — a picture only helps when the hard part is how parts call each other: "
            f"draw one for {DIAGRAM_MIN_REAL_NODES}+ parts with {DIAGRAM_MIN_CHANGED_EDGES}+ new, changed or removed "
            f"calls between them, or for a new/changed async link (`\"async\": true` job, queue, event, webhook). "
            f"This one has {len(real_nodes)} part(s) and {len(change_edges)} such call(s): remove `overview.diagram` "
            f"and set `overview.no_diagram_reason` instead (a sentence in the footprint says it better)."
        )
    mode = "plain" if real_nodes and all(n["status"] == "new" for n in real_nodes) else "diff"
    return {"nodes": nodes, "edges": edges, "mode": mode}


def count_code_parts(manifest: dict[str, Any], plan: dict[str, Any]) -> list[str]:
    """Footprint parts (excluding the repo root) that contain production code changes."""
    kind_by_path: dict[str, set[str]] = {}
    for h in manifest.get("hunks", []):
        kind_by_path.setdefault(h["file_path"], set()).add(hunk_review_kind(h))
    parts: list[str] = []
    for row in build_change_footprint(manifest, plan):
        if row["path"] == "(repo root)":
            continue
        if any("code" in kind_by_path.get(fp, set()) for fp in row["files"]):
            parts.append(row["path"])
    return parts


def check_diagram_decision(manifest: dict[str, Any], plan: dict[str, Any], errors: list[str]) -> None:
    """PRs touching several code parts must decide: draw the diagram, or say in one line why not."""
    overview = plan.get("overview") or {}
    if overview.get("diagram") is not None:
        return
    reason = str(overview.get("no_diagram_reason") or "").strip()
    parts = count_code_parts(manifest, plan)
    if len(parts) < DIAGRAM_DECISION_MIN_PARTS or len(reason) >= 15:
        return
    errors.append(
        f"Diagram Decision Check FAILED — this PR changes code in {len(parts)} parts "
        f"({', '.join(f'`{p}`' for p in parts[:6])}). Decide explicitly:\n"
        f"  - Add `overview.diagram` when {DIAGRAM_MIN_CHANGED_EDGES}+ calls between these parts are new, changed "
        f"or removed, or a new job/queue/event/webhook links them.\n"
        f"  - Otherwise set `overview.no_diagram_reason` to one sentence (e.g. \"Each part changes on its own; "
        f"no calls between them changed.\")."
    )
