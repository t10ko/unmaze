#!/usr/bin/env python3
"""Carry an existing unmaze plan over to a newer diff of the same PR or branch.

New commits renumber hunks (`H007` becomes `H009`) and shift line numbers, so a plan written for the
old diff no longer claims the right lines. This script matches every changed line of the old diff to
the new diff (per file, in order, by content) and rewrites `hunk_ids`, line slices and
`diff_highlights` so each step keeps exactly the lines it had.

New lines that land inside a hunk a step already owns join that step automatically. Lines in brand-new
hunks stay unclaimed: `build_artifact.py` will list them, and the reviewing agent places them.

Usage:
    python3 refresh_plan.py --old-manifest prev.json --new-manifest diff-manifest.json \
        --plan plan.json --out plan.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Also support callers loading this script directly by its file path.
script_dir = str(Path(__file__).resolve().parent)
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)

from unmaze.json_files import read_json, write_plan
from unmaze.plan.refresh import (
    Row,
    changed_rows_by_file,
    collapse_ranges,
    format_report,
    refresh_plan,
    row_key,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Carry an unmaze plan over to a newer diff.")
    parser.add_argument("--old-manifest", required=True, help="Manifest the plan was written for")
    parser.add_argument("--new-manifest", required=True, help="Freshly parsed manifest")
    parser.add_argument("--plan", required=True, help="Existing plan.json")
    parser.add_argument("--out", required=True, help="Where to write the refreshed plan.json")
    parser.add_argument("--report-json", help="Optional path for the machine-readable report")
    args = parser.parse_args(argv)

    old_manifest = read_json(Path(args.old_manifest))
    new_manifest = read_json(Path(args.new_manifest))
    plan = read_json(Path(args.plan))

    refreshed, report = refresh_plan(old_manifest, new_manifest, plan)
    write_plan(Path(args.out), refreshed)
    if args.report_json:
        Path(args.report_json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
