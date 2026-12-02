"""Lay out diagrams and render their HTML and Markdown versions."""

from __future__ import annotations

import re
from typing import Any

from unmaze.board.assets import render_template
from unmaze.diff.links import compute_row_pr_url
from unmaze.markup import esc


DIAGRAM_STATUS_LABELS = {
    "new": "new",
    "changed": "changed",
    "unchanged": "unchanged",
    "removed": "removed",
    "planned": "not built yet",
}


def layout_diagram(diagram: dict[str, Any]) -> dict[str, Any]:
    """Left-to-right layered layout: columns by call depth, edges routed orthogonally in the gaps."""
    nodes = diagram["nodes"]
    edges = diagram["edges"]
    ids = [n["id"] for n in nodes]
    n_count = len(ids)

    # 1. Find back edges (calls that close a loop) with a DFS, so loops can't stretch the columns.
    adjacency: dict[str, list[int]] = {nid: [] for nid in ids}
    for i, e in enumerate(edges):
        adjacency[e["from"]].append(i)
    back_edges: set[int] = set()
    state: dict[str, int] = {}

    def visit(nid: str) -> None:
        state[nid] = 1
        for i in adjacency[nid]:
            nxt = edges[i]["to"]
            if state.get(nxt) == 1:
                back_edges.add(i)
            elif nxt not in state:
                visit(nxt)
        state[nid] = 2

    incoming = {e["to"] for e in edges if e["from"] != e["to"]}
    for nid in [n for n in ids if n not in incoming] + ids:
        if nid not in state:
            visit(nid)

    # 2. Column = longest call depth from a source, using only loop-free edges.
    layer = {nid: 0 for nid in ids}
    for _ in range(n_count):
        for i, e in enumerate(edges):
            if i in back_edges or e["from"] == e["to"]:
                continue
            want = min(layer[e["from"]] + 1, n_count - 1)
            if layer[e["to"]] < want:
                layer[e["to"]] = want
    used_layers = sorted(set(layer.values()))
    layer = {nid: used_layers.index(v) for nid, v in layer.items()}
    columns: list[list[str]] = [[] for _ in used_layers]
    for nid in ids:
        columns[layer[nid]].append(nid)

    # 3. Order each column by the average row of its callers (one barycenter pass).
    row_of = {nid: i for col in columns for i, nid in enumerate(col)}
    for c_idx in range(1, len(columns)):
        def bary(nid: str) -> float:
            srcs = [row_of[e["from"]] for e in edges if e["to"] == nid and layer[e["from"]] < c_idx]
            return sum(srcs) / len(srcs) if srcs else float(row_of[nid])
        columns[c_idx].sort(key=bary)
        for i, nid in enumerate(columns[c_idx]):
            row_of[nid] = i

    # 4. Box sizes from text length; columns share the widest box.
    by_id = {n["id"]: n for n in nodes}
    size: dict[str, tuple[float, float]] = {}
    for n in nodes:
        w = max(len(n["label"]) * 7.8, len(n["note"]) * 6.6) + 28
        size[n["id"]] = (max(124.0, min(230.0, w)), 54.0 if n["note"] else 40.0)
    margin, col_gap, row_gap = 16.0, 76.0, 22.0
    col_w = [max(size[nid][0] for nid in col) for col in columns]
    col_h = [sum(size[nid][1] for nid in col) + row_gap * (len(col) - 1) for col in columns]
    body_h = max(col_h)
    pos: dict[str, tuple[float, float, float, float]] = {}
    x = margin
    for c_idx, col in enumerate(columns):
        y = margin + (body_h - col_h[c_idx]) / 2
        for nid in col:
            w, h = size[nid]
            pos[nid] = (x + (col_w[c_idx] - w) / 2, y, w, h)
            y += h + row_gap
        x += col_w[c_idx] + col_gap
    width = x - col_gap + margin
    bottom = margin + body_h

    # 5. Spread several arrows leaving (or entering) one box over its height.
    def spread(count: int, h: float) -> list[float]:
        if count <= 1:
            return [h / 2]
        step = min(14.0, (h - 16) / (count - 1))
        mid = h / 2
        return [mid + (i - (count - 1) / 2) * step for i in range(count)]

    forward = {i for i, e in enumerate(edges) if layer[e["to"]] > layer[e["from"]]}
    out_slots: dict[int, float] = {}
    in_slots: dict[int, float] = {}
    for nid in ids:
        outs = sorted((i for i, e in enumerate(edges) if i in forward and e["from"] == nid), key=lambda i: pos[edges[i]["to"]][1])
        for k, y_off in zip(outs, spread(len(outs), pos[nid][3])):
            out_slots[k] = pos[nid][1] + y_off
        ins = sorted((i for i, e in enumerate(edges) if i in forward and e["to"] == nid), key=lambda i: pos[edges[i]["from"]][1])
        for k, y_off in zip(ins, spread(len(ins), pos[nid][3])):
            in_slots[k] = pos[nid][1] + y_off

    # Vertical segments in the same gap get their own x so they never overlap.
    gap_users: dict[int, list[int]] = {}
    for i, e in enumerate(edges):
        if i in forward:
            gap_users.setdefault(layer[e["to"]] - 1, []).append(i)
    lane = 0
    paths: list[dict[str, Any]] = []
    for i, e in enumerate(edges):
        sx, sy, sw, sh = pos[e["from"]]
        tx, ty, tw, th = pos[e["to"]]
        if i in forward:
            users = gap_users[layer[e["to"]] - 1]
            j = users.index(i)
            gap_left = tx - col_gap
            xm = gap_left + col_gap / 2 + (j - (len(users) - 1) / 2) * 9
            y1, y2 = out_slots[i], in_slots[i]
            x1, x2 = sx + sw, tx - 3
            if layer[e["to"]] - layer[e["from"]] == 1:
                d = f"M{x1:.1f} {y1:.1f} L{xm:.1f} {y1:.1f} L{xm:.1f} {y2:.1f} L{x2:.1f} {y2:.1f}"
            else:
                lane_y = bottom + 14 + lane * 12
                lane += 1
                xa = sx + sw + col_gap / 2
                d = (
                    f"M{x1:.1f} {y1:.1f} L{xa:.1f} {y1:.1f} L{xa:.1f} {lane_y:.1f} "
                    f"L{xm:.1f} {lane_y:.1f} L{xm:.1f} {y2:.1f} L{x2:.1f} {y2:.1f}"
                )
        else:
            lane_y = bottom + 14 + lane * 12
            lane += 1
            x1, x2 = sx + sw / 2, tx + tw / 2 + (8 if e["from"] == e["to"] else 0)
            d = f"M{x1:.1f} {sy + sh:.1f} L{x1:.1f} {lane_y:.1f} L{x2:.1f} {lane_y:.1f} L{x2:.1f} {ty + th + 3:.1f}"
        paths.append({"edge": e, "d": d})
    height = bottom + margin + (lane * 12 + 8 if lane else 0)
    return {"pos": pos, "paths": paths, "width": width, "height": height, "by_id": by_id}


def _evidence_link(evidence: dict[str, Any] | None, status: str, manifest: dict[str, Any]) -> str | None:
    if not evidence or not evidence.get("line"):
        return None
    hunk = next((h for h in manifest.get("hunks", []) if h["file_path"] == evidence["path"]), None)
    if not hunk:
        return None
    line = int(evidence["line"])
    if status == "removed":
        return compute_row_pr_url(hunk.get("deep_link"), pr_old_line=line, pr_new_line=None, prefer_side="left")
    return compute_row_pr_url(hunk.get("deep_link"), pr_old_line=None, pr_new_line=line)


def render_diagram_html(diagram: dict[str, Any] | None, manifest: dict[str, Any]) -> str:
    """Render the 'How the parts connect' SVG plus a readable list of every call it draws."""
    if not diagram or not diagram.get("nodes"):
        return ""
    lay = layout_diagram(diagram)
    mode = diagram["mode"]
    shapes: list[str] = []
    for n in diagram["nodes"]:
        x, y, w, h = lay["pos"][n["id"]]
        status = n["status"] if mode == "diff" or n["status"] == "planned" else "plain"
        cx = x + w / 2
        title_y = y + (h / 2 - 8 if n["note"] else h / 2)
        shapes.append(
            f'<g class="dg-node dg-node-{status}">'
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8"/>'
            f'<text class="dg-title" x="{cx:.1f}" y="{title_y:.1f}" text-anchor="middle" dominant-baseline="central">{esc(n["label"])}</text>'
            + (
                f'<text class="dg-note" x="{cx:.1f}" y="{y + h / 2 + 9:.1f}" text-anchor="middle" dominant-baseline="central">{esc(n["note"])}</text>'
                if n["note"]
                else ""
            )
            + "</g>"
        )
    lines: list[str] = []
    for item in lay["paths"]:
        e = item["edge"]
        status = e["status"] if mode == "diff" or e["status"] == "planned" else "plain"
        lines.append(
            f'<path class="dg-edge dg-edge-{status}" d="{item["d"]}" fill="none" marker-end="url(#dg-arrow-{status})"/>'
        )
    markers = "".join(
        f'<marker id="dg-arrow-{st}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path class="dg-head dg-head-{st}" d="M1 1L9 5L1 9z"/></marker>'
        for st in ("new", "changed", "removed", "unchanged", "planned", "plain")
    )
    by_id = lay["by_id"]
    summary = "; ".join(
        f'{by_id[e["from"]]["label"]} to {by_id[e["to"]]["label"]} ({DIAGRAM_STATUS_LABELS[e["status"]]}): {e["label"]}'
        for e in diagram["edges"]
    )
    svg = (
        f'<svg class="dg-svg" viewBox="0 0 {lay["width"]:.0f} {lay["height"]:.0f}" '
        f'style="max-width: {lay["width"]:.0f}px" role="img" aria-labelledby="dg-title dg-desc">'
        f'<title id="dg-title">How the parts connect</title><desc id="dg-desc">{esc(summary)}</desc>'
        f"<defs>{markers}</defs>{''.join(lines)}{''.join(shapes)}</svg>"
    )

    legend = ""
    if mode == "diff":
        present = {n["status"] for n in diagram["nodes"]} | {e["status"] for e in diagram["edges"]}
        chips = "".join(
            f'<span class="dg-key dg-key-{st}"><span class="dg-swatch"></span>{esc(DIAGRAM_STATUS_LABELS[st])}</span>'
            for st in ("new", "changed", "removed", "unchanged", "planned")
            if st in present
        )
        legend = f'<div class="dg-legend" aria-label="Diagram key">{chips}</div>'

    calls: list[str] = []
    for e in diagram["edges"]:
        ev = e.get("evidence")
        ev_txt = f'{ev["path"]}:{ev["line"]}' if ev and ev.get("line") else (ev["path"] if ev else "")
        link = _evidence_link(ev, e["status"], manifest)
        ev_html = (
            f'<a class="dg-evidence" href="{esc(link)}" target="_blank" rel="noopener noreferrer">{esc(ev_txt)} ↗</a>'
            if link
            else (f'<code class="dg-evidence">{esc(ev_txt)}</code>' if ev_txt else "")
        )
        badge = (
            f'<span class="dg-badge dg-badge-{e["status"]}">{esc(DIAGRAM_STATUS_LABELS[e["status"]])}</span>'
            if mode == "diff" or e["status"] == "planned"
            else ""
        )
        label_cls = "dg-call-label is-removed" if e["status"] == "removed" else "dg-call-label"
        calls.append(
            f'<li class="dg-call">{badge}<span class="dg-call-path">{esc(by_id[e["from"]]["label"])} → '
            f'{esc(by_id[e["to"]]["label"])}</span><code class="{label_cls}">{esc(e["label"])}</code>{ev_html}</li>'
        )
    return render_template(
        "diagram/panel.html",
        svg=svg,
        legend=legend,
        calls=''.join(calls),
    )


def render_diagram_mermaid(diagram: dict[str, Any] | None) -> list[str]:
    """Mermaid flowchart for the Markdown summary (GitHub renders it in PR descriptions)."""
    if not diagram or not diagram.get("nodes"):
        return []

    def q(text: str) -> str:
        return re.sub(r"[\"<>`|\[\]{}]", "", text)

    out = ["```mermaid", "flowchart LR"]
    for n in diagram["nodes"]:
        note = f"<br/>{q(n['note'])}" if n["note"] else ""
        out.append(f'  {q(n["id"]).replace(" ", "_")}["{q(n["label"])}{note}"]')
    arrow = {"removed": "-.->", "planned": "-.->"}
    for e in diagram["edges"]:
        status_txt = "" if diagram["mode"] == "plain" else f"{DIAGRAM_STATUS_LABELS[e['status']]}: "
        out.append(
            f'  {q(e["from"]).replace(" ", "_")} {arrow.get(e["status"], "-->")}|"{status_txt}{q(e["label"])}"| '
            f'{q(e["to"]).replace(" ", "_")}'
        )
    if diagram["mode"] == "diff":
        out.extend(
            [
                "  classDef new fill:#e6ffec,stroke:#1a7f37,color:#1a7f37",
                "  classDef changed fill:#fff8c5,stroke:#9a6700,color:#9a6700",
                "  classDef planned stroke-dasharray:4 4",
            ]
        )
        for st in ("new", "changed", "planned"):
            ids = [q(n["id"]).replace(" ", "_") for n in diagram["nodes"] if n["status"] == st]
            if ids:
                out.append(f"  class {','.join(ids)} {st}")
    out.append("```")
    return out
