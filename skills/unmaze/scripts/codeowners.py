#!/usr/bin/env python3
"""Who must approve a PR: the CODEOWNERS owners of every changed file, grouped, with approval state.

GitHub asks for one approval from an owner of each changed file when the base branch requires
code-owner reviews. This module reads the repo's CODEOWNERS (at the PR's base commit), maps every
changed file to the owners on its last matching line, groups files that share the same owners,
and works out which groups an approval already covers and the fewest owners that would cover the
rest. The board shows this as an always-visible "Approvals" chip and a "Who approves what" page.

Everything here is best-effort: GitHub's own review status on the PR stays the final word (branch
rules are often unreadable without admin rights), and the page says so.

CLI (used by `pr_activity.py`, handy by hand too):
    codeowners.py owners --codeowners .github/CODEOWNERS path/one.py path/two.ts
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

# Keep the original Python imports available alongside this command.
from unmaze.owners.approvals import MAX_EXACT_COMBOS, build_approvals, plan_approvals
from unmaze.board.approvals.panel import (
    APPR_CSS,
    SECTION_TITLE,
    STATUS_TEXT,
    chip_text,
    file_owner_map,
    plan_text,
    render_data_script,
    render_eyebrow_text,
    render_markdown,
    render_script,
    render_section_body_html,
    render_sidebar_tab_html,
    render_topbar_chip_html,
    summary_sentences,
)
from unmaze.owners.rules import (
    CODEOWNERS_PATHS,
    MAX_TEAMS_TO_RESOLVE,
    compile_pattern,
    is_team,
    owner_label,
    owners_for,
    parse_codeowners,
    teams_in,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Map changed files to their CODEOWNERS owners.")
    sub = parser.add_subparsers(dest="command", required=True)
    own = sub.add_parser("owners", help="Print each path's owners (last matching line wins)")
    own.add_argument("--codeowners", required=True, help="Path to a CODEOWNERS file")
    own.add_argument("paths", nargs="+")
    args = parser.parse_args(argv)
    rules = parse_codeowners(Path(args.codeowners).read_text(encoding="utf-8"))
    for p in args.paths:
        owners, line = owners_for(p, rules)
        print(f"{p}\t{' '.join(owners) or '(no owner)'}\t{('line ' + str(line)) if line else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
