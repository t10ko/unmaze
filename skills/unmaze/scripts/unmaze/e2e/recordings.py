"""Manage exported GIFs, freshness checks, reuse of base recordings, and synced composites."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import time
from typing import Any

from unmaze.e2e.mark_files import load_marks, marks_path, parse_marks
from unmaze.e2e.runs import run_dir
from unmaze.e2e.scenarios import load_plan
from unmaze.images import gif_dimensions, gif_duration_ms
from unmaze.json_files import read_json, write_json


# A joined before/after recording keeps each side at its recorded size, so the board can show one side alone.
MAX_PANE_WIDTH = 1600
SCAN_WIDTH = 800
SCAN_FRAMES = 60
# Fewer red pixels than this between two frames is noise, not a mark.
MARK_PIXELS = 60


def gif_names(sid: str, entry: dict[str, Any]) -> tuple[list[str], list[str]]:
    n = len(entry["steps"])
    after = [f"{sid}-step{i}.gif" for i in range(1, n + 1)]
    before = [f"{sid}-step{i}-before.gif" for i in range(1, n + 1)] if entry["compare"] else []
    return after, before


def compare_gif_names(sid: str, entry: dict[str, Any]) -> list[str]:
    if not entry.get("compare"):
        return []
    return [f"{sid}-step{i}-compare.gif" for i in range(1, len(entry["steps"]) + 1)]


def before_ledger(folder: Path) -> dict[str, Any]:
    try:
        data = read_json(folder / "before.json")
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def missing_gifs(repo: str, branch: str | None, ids: list[str]) -> dict[str, dict[str, list[str]]]:
    """Planned GIFs of these scenarios that are not in media/, or are older than the last preflight (a GIF left
    from an earlier run doesn't count for a scenario being run again). Reused "before" GIFs count as they are."""
    folder = run_dir(repo, branch)
    plan = load_plan(folder)
    try:
        pre = read_json(folder / "preflight.json")
    except (OSError, json.JSONDecodeError):
        pre = {}
    since = float(pre.get("started_at") or 0)
    reused = {r["id"]: set(r.get("before_gifs") or []) for r in pre.get("browser") or [] if r.get("before") == "reuse"}
    out = {}
    for sid in ids:
        entry = plan.get(sid)
        if not entry or entry["kind"] != "browser":
            continue
        after, before = gif_names(sid, entry)

        def fresh(name: str, ok_old: bool = False) -> bool:
            path = folder / "media" / name
            return path.is_file() and (ok_old or path.stat().st_mtime >= since)

        out[sid] = {
            "missing": [g for g in after if not fresh(g)],
            "missing_before": [g for g in before if not fresh(g, g in reused.get(sid, set()))],
        }
        unmarked = [g for g in after if fresh(g) and load_marks(folder / "media" / g) is None]
        if unmarked:
            out[sid]["without_marks"] = unmarked
    return out


def before_done(repo: str, branch: str | None, sid: str, base_sha: str) -> list[str]:
    folder = run_dir(repo, branch)
    entry = load_plan(folder).get(sid)
    if not entry or not entry["compare"]:
        return [f"{sid} is not a `Compare: yes` scenario in scenarios.md"]
    _, before = gif_names(sid, entry)
    have = [g for g in before if (folder / "media" / g).is_file()]
    if not have:
        return [f"{sid} has no before GIFs in media/"]
    ledger = before_ledger(folder)
    ledger[sid] = {"base_sha": base_sha, "plan_hash": entry["hash"], "gifs": have,
                   "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    write_json(folder / "before.json", ledger)
    return []


def take_gif(
    repo: str, branch: str | None, name: str, downloads: Path, max_age: float, marks: str | None = None
) -> Path:
    """Move the newest `<name>` (or a browser-renamed `<stem> (1).gif`) from Downloads into media/.

    `marks` is what `__unmazeMark` returned; it's saved next to the GIF so the guide knows where the marks are.
    """
    try:
        saved = parse_marks(marks) if marks is not None else None
    except ValueError as exc:
        raise SystemExit(f"Error: --marks: {exc}") from None
    stem = Path(name).stem
    now = time.time()
    candidates = [
        p for p in downloads.glob(f"{stem}*.gif")
        if p.is_file() and (p.name == name or p.name.startswith(f"{stem} (")) and now - p.stat().st_mtime <= max_age
    ]
    if not candidates:
        raise SystemExit(
            f"Error: no {name} in {downloads} from the last {int(max_age)} seconds; export the GIF again."
        )
    newest = max(candidates, key=lambda p: p.stat().st_mtime)
    media = run_dir(repo, branch) / "media"
    media.mkdir(parents=True, exist_ok=True)
    target = media / name
    shutil.move(str(newest), target)
    # Marks of an earlier take would point at the wrong places.
    marks_path(target).unlink(missing_ok=True)
    if saved is not None:
        write_json(marks_path(target), saved)
    return target


def combine_gif_pair(
    before_path: Path, after_path: Path, out_path: Path, *, max_panel_width: int = MAX_PANE_WIDTH
) -> dict[str, Any]:
    """Merge a before and after GIF into one frame-synced side-by-side GIF via optional ffmpeg."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "ffmpeg": False, "reason": "ffmpeg not found"}
    if not before_path.is_file() or not after_path.is_file():
        return {"ok": False, "ffmpeg": True, "reason": "both before and after GIF files must exist"}

    b_bytes = before_path.read_bytes()
    a_bytes = after_path.read_bytes()
    b_dims = gif_dimensions(b_bytes) or (max_panel_width, 360)
    a_dims = gif_dimensions(a_bytes) or b_dims
    b_dur = gif_duration_ms(b_bytes)
    a_dur = gif_duration_ms(a_bytes)

    # Fit both panels to a shared even height while capping each panel width.
    max_ratio = max(b_dims[0] / max(1, b_dims[1]), a_dims[0] / max(1, a_dims[1]))
    raw_h = min(max(b_dims[1], a_dims[1]), int(round(max_panel_width / max(0.2, max_ratio))))
    target_h = max(2, raw_h - (raw_h % 2))

    pad_before = max(0.0, (a_dur - b_dur) / 1000.0)
    pad_after = max(0.0, (b_dur - a_dur) / 1000.0)

    left_chain = [f"fps=10", f"scale=-2:{target_h}:flags=lanczos"]
    if pad_before >= 0.05:
        left_chain.append(f"tpad=stop_mode=clone:stop_duration={pad_before:.2f}")
    left_chain.append("pad=iw+2:ih:0:0:color=#30363d")

    right_chain = [f"fps=10", f"scale=-2:{target_h}:flags=lanczos"]
    if pad_after >= 0.05:
        right_chain.append(f"tpad=stop_mode=clone:stop_duration={pad_after:.2f}")

    graph = (
        f"[0:v]{','.join(left_chain)}[l];"
        f"[1:v]{','.join(right_chain)}[r];"
        f"[l][r]hstack=inputs=2,split[a][b];"
        f"[a]palettegen=max_colors=256:stats_mode=diff[p];"
        f"[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(before_path), "-i", str(after_path),
            "-filter_complex", graph, "-loop", "0", str(out_path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if res.returncode != 0 or not out_path.is_file():
        return {"ok": False, "ffmpeg": True, "reason": (res.stderr or "ffmpeg failed").strip()}
    out_bytes = out_path.read_bytes()
    return {
        "ok": True,
        "ffmpeg": True,
        "path": str(out_path),
        "size": list(gif_dimensions(out_bytes) or ()),
        "bytes": len(out_bytes),
    }


def combine_compare(repo: str, branch: str | None, ids: list[str] | None = None) -> dict[str, Any]:
    """Build frame-synced `*-compare.gif` files for Compare: yes scenarios in media/."""
    folder = run_dir(repo, branch)
    media = folder / "media"
    plan = load_plan(folder)
    ffmpeg = bool(shutil.which("ffmpeg"))
    if not ffmpeg:
        return {"ok": False, "ffmpeg": False, "reason": "ffmpeg not found; keep separate before_gif and gif", "combined": {}}
    combined: dict[str, list[str]] = {}
    errors: list[str] = []
    wanted = set(ids or [])
    for sid, entry in plan.items():
        if wanted and sid not in wanted:
            continue
        if entry.get("kind") != "browser" or not entry.get("compare"):
            continue
        after_list, before_list = gif_names(sid, entry)
        cmp_list = compare_gif_names(sid, entry)
        made: list[str] = []
        for before_name, after_name, cmp_name in zip(before_list, after_list, cmp_list):
            b_path, a_path = media / before_name, media / after_name
            if not b_path.is_file() or not a_path.is_file():
                continue
            out = combine_gif_pair(b_path, a_path, media / cmp_name)
            if out["ok"]:
                made.append(f"media/{cmp_name}")
            else:
                errors.append(f"{sid} ({cmp_name}): {out['reason']}")
        if made:
            combined[sid] = made
    return {"ok": not errors, "ffmpeg": True, "combined": combined, "errors": errors}


def _red_count(frame: bytes) -> int:
    """Clearly red pixels. A thin outline blends with the page when a recording is scaled down, so any red counts."""
    return sum(1 for r, g, b in zip(frame[0::3], frame[1::3], frame[2::3]) if r > 140 and r - g > 80 and r - b > 80)


def _changed_share(a: bytes, b: bytes) -> float:
    changed = sum(1 for p, q in zip(a[1::3], b[1::3]) if p - q > 40 or q - p > 40)
    return changed / max(1, len(a) // 3)


def clean_frame(ffmpeg: str, gif: Path) -> tuple[int, bool]:
    """The last frame before the red marks were drawn: `(frame index, found)`.

    `found` is false when no such frame shows the same screen; the index is then the last frame, marks and all.
    """
    dims = gif_dimensions(gif.read_bytes())
    if not dims:
        return -1, False
    width = min(SCAN_WIDTH, dims[0])
    height = max(1, round(dims[1] * width / dims[0]))
    # One output frame per GIF frame, however long each is shown; older ffmpeg only knows `-vsync`.
    for once in (["-fps_mode", "passthrough"], ["-vsync", "0"]):
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(gif),
             "-vf", f"scale={width}:{height}:flags=neighbor", *once,
             "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
            capture_output=True, timeout=60, check=False,
        )
        if res.returncode == 0:
            break
    size = width * height * 3
    count = len(res.stdout) // size
    if res.returncode != 0 or not count:
        return -1, False
    frames = [res.stdout[i * size : (i + 1) * size] for i in range(count)]
    last = frames[-1]
    red = _red_count(last)
    if red < MARK_PIXELS:
        return count - 1, True
    seen = {last}
    for i in range(count - 2, max(-1, count - 2 - SCAN_FRAMES), -1):
        if frames[i] in seen:
            continue
        seen.add(frames[i])
        if red - _red_count(frames[i]) >= MARK_PIXELS:
            # A frame from before the result showed up is clean too, but it's the wrong screen.
            return (i, True) if _changed_share(frames[i], last) < 0.06 else (count - 1, False)
    return count - 1, False


def extract_frames(
    repo: str, branch: str | None, out_dir: Path, ids: list[str] | None = None
) -> dict[str, Any]:
    """Export the resting frame of saved E2E before/after GIFs as PNGs for review-board reuse.

    Each picture is the frame before the red marks, with the marks' saved places as `annotations`, so
    the board draws them once. `marks_in_picture` is true when only a frame with the marks exists.
    """
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "ffmpeg": False, "reason": "ffmpeg not found", "frames": []}
    folder = run_dir(repo, branch)
    media = folder / "media"
    plan = load_plan(folder)
    out_dir.mkdir(parents=True, exist_ok=True)
    wanted = set(ids or [])
    frames: list[dict[str, Any]] = []
    errors: list[str] = []
    for sid, entry in plan.items():
        if wanted and sid not in wanted:
            continue
        if entry.get("kind") != "browser":
            continue
        after_list, before_list = gif_names(sid, entry)
        pairs = list(zip(after_list, before_list)) if before_list else [(a, None) for a in after_list]
        for step_idx, (after_name, before_name) in enumerate(pairs, start=1):
            for role, gif_name in (("before", before_name), ("after", after_name)):
                if not gif_name:
                    continue
                src = media / gif_name
                if not src.is_file():
                    continue
                dst = out_dir / f"{sid}-step{step_idx}-{role}.png"
                saved = load_marks(src)
                index, found = clean_frame(ffmpeg, src)
                # Nothing was marked (the element isn't there yet in the old version): the last frame is clean.
                found = found or (saved is not None and not saved["marks"])
                pick = ["-vf", f"select=eq(n\\,{index})", "-frames:v", "1"] if index >= 0 else []
                res = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), *pick, "-update", "1", str(dst)],
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                if res.returncode == 0 and dst.is_file():
                    frames.append({
                        "scenario": sid, "step": str(step_idx), "role": role, "png": str(dst),
                        "marks_in_picture": not found,
                        "annotations": saved["marks"] if saved and found else [],
                    })
                else:
                    errors.append(f"{gif_name}: {(res.stderr or 'ffmpeg failed').strip()}")
    return {"ok": not errors, "ffmpeg": True, "frames": frames, "errors": errors}
