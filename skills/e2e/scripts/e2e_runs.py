#!/usr/bin/env python3
"""Where unmaze:e2e keeps a branch's end-to-end checks, and small helpers around them.

Everything lives inside the repository's git directory, so it is never committed, survives
across sessions, and is shared by every worktree of the same clone:

    <git-common-dir>/unmaze/e2e/<branch-slug>/scenarios.md    # the QA plan (only the QA subagent writes it)
    <git-common-dir>/unmaze/e2e/<branch-slug>/results.json    # the latest run (references/e2e-results.md)
    <git-common-dir>/unmaze/e2e/<branch-slug>/media/          # one GIF per browser step
    <git-common-dir>/unmaze/e2e/<branch-slug>/before.json     # which base commit each scenario's "before" GIFs show
    <git-common-dir>/unmaze/e2e/<branch-slug>/rerun.json      # the last rerun's run/keep decision and why

Commands:
    dir          print (and create) the branch's folder
    status       JSON: the folder, the results file if any, the commit it tested, and whether it's stale
    check        validate results.json, including "a passing browser step has its GIF"
    take-gif     move a GIF the browser just downloaded into media/
    affected     which saved scenarios exercise files changed since a commit (the rest can be carried over)
    blocks       print saved scenarios from scenarios.md word for word (for a rerun brief)
    triage       combine `affected` with the planner's "run again or keep" answer into rerun.json
    preflight    before any runner starts: the app answers from the right worktree, project checks pass,
                 and every browser step has its GIF name and its "before" plan (record, or reuse)
    gifs         which planned GIFs of some scenarios are not in media/ yet
    before-done     record that a scenario's "before" GIFs show a given base commit, so reruns reuse them
    combine         merge before and after GIFs of Compare: yes scenarios into frame-synced side-by-side GIFs
    extract-frames  export resting PNG frames from saved E2E GIFs so /unmaze can reuse them without re-opening Chrome
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

UNMAZE_SCRIPTS = Path(__file__).resolve().parents[2] / "unmaze" / "scripts"
sys.path.insert(0, str(UNMAZE_SCRIPTS))

# Keep the original importable helpers available from the command.
from unmaze.e2e.preflight import preflight
from unmaze.e2e.recordings import before_done, combine_compare, extract_frames, missing_gifs, take_gif
from unmaze.e2e.rerun import affected, parse_decisions, triage
from unmaze.e2e.runs import check, run_dir, status
from unmaze.e2e.scenarios import load_plan, planned_scenarios, scenario_blocks, scenario_steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=os.getcwd(), help="Any path inside the repository (default: cwd)")
    common.add_argument("--branch", default=None, help="Branch name (default: the checked-out branch)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dir", parents=[common], help="Print (and create) the branch's folder")
    p_status = sub.add_parser("status", parents=[common], help="Show the branch's saved checks as JSON")
    p_status.add_argument("--sha", default=None, help="Commit to compare with (default: HEAD), e.g. the PR's head")
    sub.add_parser("check", parents=[common], help="Validate results.json")
    p_gif = sub.add_parser("take-gif", parents=[common], help="Move a just-downloaded GIF into media/")
    p_gif.add_argument("name", help="File name the GIF was exported as, e.g. S1-step2.gif")
    p_gif.add_argument("--marks", default=None, help="What __unmazeMark returned (`-` reads it from standard input)")
    p_gif.add_argument("--downloads", default=str(Path.home() / "Downloads"))
    p_gif.add_argument("--max-age", type=float, default=300, help="Ignore files older than this many seconds")
    p_aff = sub.add_parser("affected", parents=[common], help="Which saved scenarios to run again after new commits")
    p_aff.add_argument("--since", required=True, help="The commit the saved run tested (tested_sha)")
    p_blocks = sub.add_parser("blocks", parents=[common], help="Print saved scenarios word for word")
    p_blocks.add_argument("ids", nargs="+", help="Scenario ids, e.g. S1 S3")
    p_tri = sub.add_parser("triage", parents=[common], help="Decide which saved scenarios to run again")
    p_tri.add_argument("--since", required=True, help="The commit the saved run tested (tested_sha)")
    p_tri.add_argument("--answer", required=True, help="File with the planner's answer (its `## Run again or keep`)")
    p_pre = sub.add_parser("preflight", parents=[common], help="Check everything a run needs before it starts")
    p_pre.add_argument("--url", required=True, help="The app with this change, as the browser opens it")
    p_pre.add_argument("--base-url", default=None, help="The version before the change, for before/after GIFs")
    p_pre.add_argument("--base-sha", default=None, help="The commit the base version runs (default: read from its worktree)")
    p_pre.add_argument("--check", action="append", default=[], metavar="NAME=COMMAND",
                       help="A project check that must exit 0 (seed loaded, test user exists); repeatable")
    p_pre.add_argument("--ids", nargs="*", default=[], help="Only these scenarios (default: all)")
    p_pre.add_argument("--downloads", default=str(Path.home() / "Downloads"))
    p_gifs = sub.add_parser("gifs", parents=[common], help="Planned GIFs of some scenarios that are missing")
    p_gifs.add_argument("ids", nargs="+")
    p_bd = sub.add_parser("before-done", parents=[common], help="Record the base commit a scenario's before GIFs show")
    p_bd.add_argument("id")
    p_bd.add_argument("--base-sha", required=True)
    p_cmb = sub.add_parser("combine", parents=[common], help="Merge before and after GIFs into frame-synced compare GIFs")
    p_cmb.add_argument("ids", nargs="*", default=[], help="Optional scenario ids (default: all Compare: yes)")
    p_ext = sub.add_parser("extract-frames", parents=[common], help="Extract resting PNG frames from saved E2E GIFs")
    p_ext.add_argument("--out-dir", required=True, help="Directory to write extracted PNG files into")
    p_ext.add_argument("ids", nargs="*", default=[], help="Optional scenario ids (default: all browser scenarios)")
    args = parser.parse_args(argv)

    if args.cmd == "dir":
        folder = run_dir(args.repo, args.branch)
        (folder / "media").mkdir(parents=True, exist_ok=True)
        print(folder)
        return 0
    if args.cmd == "status":
        print(json.dumps(status(args.repo, args.branch, args.sha), indent=2))
        return 0
    if args.cmd == "check":
        problems = check(args.repo, args.branch)
        if problems:
            print("results.json needs fixing:\n" + "\n".join(problems), file=sys.stderr)
            return 2
        info = status(args.repo, args.branch)
        counts = info["counts"] or {}
        print(
            f"✓ results.json is valid: {counts.get('pass', 0)} passed, {counts.get('fail', 0)} failed, "
            f"{counts.get('skipped', 0)} skipped."
        )
        if info.get("has_failures"):
            print("⚠ Not ready for a review board: resolve every failing check and rerun before building.")
        return 0
    if args.cmd == "affected":
        print(json.dumps(affected(args.repo, args.branch, args.since), indent=2))
        return 0
    if args.cmd == "take-gif":
        marks = sys.stdin.read() if args.marks == "-" else args.marks
        print(take_gif(args.repo, args.branch, args.name, Path(args.downloads), args.max_age, marks))
        return 0
    if args.cmd == "blocks":
        blocks = scenario_blocks((run_dir(args.repo, args.branch) / "scenarios.md").read_text(encoding="utf-8"))
        missing = [i for i in args.ids if i not in blocks]
        if missing:
            print(f"Not in scenarios.md: {', '.join(missing)}", file=sys.stderr)
            return 2
        print("\n".join(blocks[i] for i in args.ids), end="")
        return 0
    if args.cmd == "triage":
        print(json.dumps(triage(args.repo, args.branch, args.since, Path(args.answer).read_text(encoding="utf-8")), indent=2))
        return 0
    if args.cmd == "preflight":
        out = preflight(args.repo, args.branch, args.url, args.base_url, args.base_sha, args.check, args.ids,
                        Path(args.downloads))
        print(json.dumps(out, indent=2))
        if not out["ok"]:
            print("Fix these before any runner starts:\n" + "\n".join(out["problems"]), file=sys.stderr)
            return 2
        return 0
    if args.cmd == "gifs":
        out = missing_gifs(args.repo, args.branch, args.ids)
        print(json.dumps(out, indent=2))
        return 2 if any(v["missing"] for v in out.values()) else 0
    if args.cmd == "before-done":
        problems = before_done(args.repo, args.branch, args.id, args.base_sha)
        if problems:
            print(f"{args.id}: " + "; ".join(problems), file=sys.stderr)
            return 2
        print(f"✓ {args.cmd} {args.id}")
        return 0
    if args.cmd == "combine":
        out = combine_compare(args.repo, args.branch, args.ids)
        print(json.dumps(out, indent=2))
        return 2 if out.get("errors") else 0
    if args.cmd == "extract-frames":
        out = extract_frames(args.repo, args.branch, Path(args.out_dir), args.ids)
        print(json.dumps(out, indent=2))
        return 2 if out.get("errors") else 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
