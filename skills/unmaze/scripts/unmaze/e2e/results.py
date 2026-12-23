"""Validate end-to-end run files and resolve their recorded media."""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from unmaze.e2e.mark_files import number_key
from unmaze.images import gif_dimensions
from unmaze.json_files import read_json


KIND_LABELS = {"browser": "In the browser", "api": "Through the API", "job": "Background job"}
STATUS_LABELS = {"pass": "Passed", "fail": "Failed", "skipped": "Skipped"}
_STATUS_ORDER = {"skipped": 0, "pass": 1}
_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")


class E2EResultsError(Exception):
    pass


def is_safe_asset_url(url: str) -> bool:
    return url.startswith("https://") or url.startswith("/_blob/")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _req_str(obj: dict[str, Any], key: str, where: str, errors: list[str]) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        errors.append(f"{where}: `{key}` is required (a non-empty string).")
        return ""
    return val.strip()


def _opt_str(obj: dict[str, Any], key: str, where: str, errors: list[str]) -> str:
    val = obj.get(key)
    if val is None:
        return ""
    if not isinstance(val, str):
        errors.append(f"{where}: `{key}` must be a string.")
        return ""
    return val.strip()


def _enum(obj: dict[str, Any], key: str, allowed: dict[str, str], where: str, errors: list[str]) -> str:
    val = obj.get(key)
    choices = ", ".join(allowed)
    if val is None or val == "":
        errors.append(f"{where}: `{key}` is required (one of {choices}).")
        return ""
    if val not in allowed:
        errors.append(f"{where}: `{key}` is {json.dumps(val)}; use one of {choices}.")
        return ""
    return str(val)


def _load_gif(rel: str, base_dir: Path, where: str, key: str, errors: list[str]) -> dict[str, Any] | None:
    if not rel:
        return None
    gif_path = (base_dir / rel).resolve()
    if not gif_path.is_file():
        errors.append(f"{where}: `{key}` file `{rel}` not found (paths are relative to the results file's folder).")
        return None
    data = gif_path.read_bytes()
    return {
        "path": str(gif_path),
        "name": gif_path.name,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": gif_dimensions(data),
        "key": number_key(gif_path),
    }


def compare_panes(
    size: tuple[int, int] | None, before: tuple[int, int] | None, after: tuple[int, int] | None
) -> list[tuple[int, int]] | None:
    """`(left edge, width)` of the before and after side inside a joined recording.

    `combine` scales both sides to one height and puts a 2px line between them; without the
    original sizes, the sides are taken to be equally wide.
    """
    if not size or size[0] < 4:
        return None
    total, height = size

    def scaled(dims: tuple[int, int]) -> int:
        return 2 * round(dims[0] * height / max(1, dims[1]) / 2)

    left = right = (total - 2) // 2
    if before and after and abs(scaled(before) + scaled(after) + 2 - total) <= 4:
        left, right = scaled(before), scaled(after)
    return [(0, left), (total - right, right)]


def shrunk_compare_gifs(model: dict[str, Any]) -> list[str]:
    """Joined recordings whose sides are clearly smaller than the recordings they were made from."""
    return [
        gif["name"]
        for sc in model["scenarios"]
        for gif in (st["compare_gif"] for st in sc["steps"])
        if gif and gif["panes"] and gif["source_width"] > 1.2 * max(w for _, w in gif["panes"])
    ]


def _gif_size(path: Path) -> tuple[int, int] | None:
    return gif_dimensions(path.read_bytes()) if path.is_file() else None


def _validate(raw: Any, base_dir: Path, errors: list[str]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        errors.append("the file must hold one JSON object.")
        return {}
    where = "top level"
    tested_sha = _req_str(raw, "tested_sha", where, errors)
    if tested_sha and not _SHA_RE.match(tested_sha):
        errors.append(f"{where}: `tested_sha` {json.dumps(tested_sha)} doesn't look like a commit sha (7-64 hex characters).")
    uncommitted = raw.get("uncommitted_changes", False)
    if not isinstance(uncommitted, bool):
        errors.append(f"{where}: `uncommitted_changes` must be true or false.")
        uncommitted = False
    results: dict[str, Any] = {
        "tested_sha": tested_sha.lower(),
        "uncommitted_changes": uncommitted,
        "tested_at": _opt_str(raw, "tested_at", where, errors),
        "environment": _opt_str(raw, "environment", where, errors),
        "summary": _req_str(raw, "summary", where, errors),
        "scenarios": [],
    }
    raw_scenarios = raw.get("scenarios")
    if not isinstance(raw_scenarios, list) or not raw_scenarios:
        errors.append(f"{where}: `scenarios` is required (a list with at least one scenario).")
        raw_scenarios = []

    seen_ids: set[str] = set()
    for s_idx, sc in enumerate(raw_scenarios):
        where = f"scenarios[{s_idx}]"
        if not isinstance(sc, dict):
            errors.append(f"{where}: must be an object.")
            continue
        sid = _req_str(sc, "id", where, errors)
        if sid:
            where = f"scenarios[{s_idx}] ({sid})"
            if sid in seen_ids:
                errors.append(f"{where}: duplicate scenario id `{sid}`.")
            seen_ids.add(sid)
        scenario: dict[str, Any] = {
            "id": sid,
            "title": _req_str(sc, "title", where, errors),
            "why": _req_str(sc, "why", where, errors),
            "kind": _enum(sc, "kind", KIND_LABELS, where, errors),
            "status": _enum(sc, "status", STATUS_LABELS, where, errors),
            "note": _opt_str(sc, "note", where, errors),
            "files": [],
            "steps": [],
            "compare": False,
        }
        compare = sc.get("compare", False)
        if not isinstance(compare, bool):
            errors.append(f"{where}: `compare` must be true or false.")
        else:
            scenario["compare"] = compare
        if scenario["status"] in ("fail", "skipped") and not scenario["note"]:
            errors.append(f"{where}: a `{scenario['status']}` scenario needs a `note` saying why.")
        raw_files = sc.get("files")
        if raw_files is not None:
            if not isinstance(raw_files, list) or not all(isinstance(f, str) for f in raw_files):
                errors.append(f"{where}: `files` must be a list of file paths.")
            else:
                scenario["files"] = [f.strip() for f in raw_files if f.strip()]

        raw_steps = sc.get("steps")
        if not isinstance(raw_steps, list) or not raw_steps:
            errors.append(f"{where}: `steps` needs at least one step.")
            raw_steps = []
        for st_idx, st in enumerate(raw_steps, start=1):
            st_where = f"{where} step {st_idx}"
            if not isinstance(st, dict):
                errors.append(f"{st_where}: must be an object.")
                continue
            step: dict[str, Any] = {
                "action": _req_str(st, "action", st_where, errors),
                "expected": _req_str(st, "expected", st_where, errors),
                "status": _enum(st, "status", STATUS_LABELS, st_where, errors),
                "request": _opt_str(st, "request", st_where, errors),
                "response": _opt_str(st, "response", st_where, errors),
                "look_at": _opt_str(st, "look_at", st_where, errors),
                "dont_miss": _opt_str(st, "dont_miss", st_where, errors),
                "before_note": _opt_str(st, "before_note", st_where, errors),
                "gif": _load_gif(_opt_str(st, "gif", st_where, errors), base_dir, st_where, "gif", errors),
                "before_gif": _load_gif(
                    _opt_str(st, "before_gif", st_where, errors), base_dir, st_where, "before_gif", errors
                ),
                "compare_gif": _load_gif(
                    _opt_str(st, "compare_gif", st_where, errors), base_dir, st_where, "compare_gif", errors
                ),
            }
            if step["compare_gif"]:
                stem = re.sub(r"-compare$", "", Path(step["compare_gif"]["path"]).stem)
                folder = Path(step["compare_gif"]["path"]).parent
                step["compare_gif"]["before_key"] = number_key(folder / f"{stem}-before.gif")
                step["compare_gif"]["key"] = number_key(folder / f"{stem}.gif")
                before_size = _gif_size(folder / f"{stem}-before.gif")
                after_size = _gif_size(folder / f"{stem}.gif")
                step["compare_gif"]["panes"] = compare_panes(step["compare_gif"]["size"], before_size, after_size)
                step["compare_gif"]["source_width"] = max((s[0] for s in (before_size, after_size) if s), default=0)
            if (step["before_gif"] or step["before_note"] or step["compare_gif"]) and not scenario["compare"]:
                errors.append(
                    f"{st_where}: `before_gif`/`before_note`/`compare_gif` need `\"compare\": true` on the scenario."
                )
            scenario["steps"].append(step)
        results["scenarios"].append(scenario)
    return results


def load_results(path: Path) -> dict[str, Any]:
    """Read and strictly validate a results file; each step GIF gets its absolute path and sha256."""
    try:
        raw = read_json(path)
    except FileNotFoundError:
        raise E2EResultsError("- the file doesn't exist.") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise E2EResultsError(f"- the file isn't valid JSON: {exc}") from None
    errors: list[str] = []
    results = _validate(raw, path.resolve().parent, errors)
    if errors:
        raise E2EResultsError("\n".join(f"- {e}" for e in errors))
    return results


def load_asset_urls(path: Path) -> dict[str, str]:
    """sha256 -> uploaded URL. A missing file means nothing is uploaded yet; unsafe URLs are dropped."""
    if not path.exists():
        return {}
    try:
        raw = read_json(path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise E2EResultsError(f"- the file isn't valid JSON: {exc}") from None
    if not isinstance(raw, dict):
        raise E2EResultsError("- the file must hold one JSON object mapping each file's sha256 to its uploaded URL.")
    return {
        str(k).strip().lower(): v.strip()
        for k, v in raw.items()
        if isinstance(v, str) and is_safe_asset_url(v.strip())
    }


def check_no_failures(results: dict[str, Any]) -> None:
    """Reject failing scenarios or steps: review boards only ship after failures are resolved."""
    failures: list[str] = []
    for sc in results.get("scenarios") or []:
        sid = sc.get("id") or "?"
        title = sc.get("title") or ""
        if sc.get("status") == "fail":
            note = f" ({sc['note']})" if sc.get("note") else ""
            failures.append(f"- {sid} ({title}): failed{note}.")
            continue
        for n, st in enumerate(sc.get("steps") or [], start=1):
            if st.get("status") == "fail":
                failures.append(f"- {sid} step {n}: failed.")
    if failures:
        failures.append(
            "- Review boards cannot include failing end-to-end checks; resolve every failure and rerun before building the board."
        )
        raise E2EResultsError("\n".join(failures))


def prepare(
    results: dict[str, Any], asset_urls: dict[str, str], head_sha: str | None, *, inline_gifs: bool = False
) -> dict[str, Any]:
    """Reject failures, order scenarios (skipped, passed), attach uploaded GIF URLs and count the results.

    `inline_gifs` embeds each GIF in the page instead, for a board opened from disk; such a page
    is never published, since embedded GIFs count toward the 16 MB page limit.
    """
    check_no_failures(results)
    model = copy.deepcopy(results)
    model["scenarios"].sort(key=lambda s: _STATUS_ORDER[s["status"]])
    uploads: list[str] = []
    has_gif = False
    pairs = 0
    for sc in model["scenarios"]:
        for st in sc["steps"]:
            if sc["compare"] and (st["compare_gif"] or st["before_gif"] or st["before_note"]):
                pairs += 1
            # When a frame-synced `compare_gif` is present, upload only that single combined GIF
            # (halving uploads for Compare: yes steps; it plays in both Tested end to end and Before vs after).
            active_gifs = (st["compare_gif"],) if st["compare_gif"] else (st["gif"], st["before_gif"])
            for gif in active_gifs:
                if not gif:
                    continue
                if inline_gifs:
                    data = base64.b64encode(Path(gif["path"]).read_bytes()).decode("ascii")
                    gif["url"] = f"data:image/gif;base64,{data}"
                    continue
                has_gif = True
                gif["url"] = asset_urls.get(gif["sha256"])
                if not gif["url"] and gif["path"] not in uploads:
                    uploads.append(gif["path"])
    head = str(head_sha or "").strip().lower()
    tested = model["tested_sha"]
    model.update(
        {
            "counts": {k: sum(1 for s in model["scenarios"] if s["status"] == k) for k in STATUS_LABELS},
            "total": len(model["scenarios"]),
            "has_gif": has_gif,
            "uploads": uploads,
            "compare_pairs": pairs,
            "head_sha": head or None,
            "stale": bool(head) and not (head.startswith(tested) or tested.startswith(head)),
        }
    )
    return model


def path_covers(changed_path: str, listed: str) -> bool:
    clean = listed[2:] if listed.startswith("./") else listed
    clean = clean.strip("/")
    return bool(clean) and (changed_path == clean or changed_path.startswith(clean + "/"))


def record_urls(asset_urls_path: Path, pairs: list[str]) -> dict[str, str]:
    """Merge `<file>=<url>` pairs into the asset-urls file, keyed by each file's sha256."""
    existing: dict[str, str] = {}
    if asset_urls_path.exists():
        raw = read_json(asset_urls_path)
        if not isinstance(raw, dict):
            raise E2EResultsError(f"`{asset_urls_path}` must hold one JSON object.")
        existing = {str(k): str(v) for k, v in raw.items()}
    for pair in pairs:
        file_part, sep, url = pair.rpartition("=")
        if not sep or not file_part or not is_safe_asset_url(url.strip()):
            raise E2EResultsError(f"`{pair}` must look like <file>=<https:// or /_blob/ url>.")
        path = Path(file_part)
        if not path.is_file():
            raise E2EResultsError(f"`{file_part}` not found.")
        existing[sha256_file(path)] = url.strip()
    asset_urls_path.parent.mkdir(parents=True, exist_ok=True)
    asset_urls_path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return existing
