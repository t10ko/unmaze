#!/usr/bin/env python3
""""Tested end to end" board section: results of end-to-end checks someone ran on the PR.

Another tool writes a results file (format: `references/e2e-results.md`) and the build reads it
with `--e2e-results`. Every string in it is untrusted text and is HTML-escaped everywhere.

Step GIFs are never embedded: the published page is capped at 16 MB. They are uploaded to the
Artifact's asset store after the first publish, and `--asset-urls` maps each file's sha256 to its
uploaded URL, so an unchanged GIF is uploaded only once across refreshes. GIFs without a URL yet
render a placeholder and are listed on the build's `e2e-uploads=` stdout line.

CLI: `e2e_results.py record-urls --asset-urls <asset-urls.json> <file>=<url> ...` merges uploaded
URLs into that file, keyed by each file's sha256.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Keep the original Python imports available alongside this command.
from unmaze.board.e2e.panel import (
    COMPARE_TITLE,
    E2E_CSS,
    SECTION_TITLE,
    format_tested_at,
    render_compare_body_html,
    render_compare_eyebrow_text,
    render_compare_tab_html,
    render_eyebrow_text,
    render_markdown,
    render_overview_pill_html,
    render_player_script,
    render_script,
    render_section_body_html,
    render_sidebar_tab_html,
    stale_sentence,
)
from unmaze.e2e.results import (
    E2EResultsError,
    KIND_LABELS,
    STATUS_LABELS,
    is_safe_asset_url,
    load_asset_urls,
    load_results,
    prepare,
    record_urls,
    sha256_file,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Helpers for the board's \"Tested end to end\" section.")
    sub = parser.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("record-urls", help="Save uploaded GIF URLs into the asset-urls file, keyed by sha256")
    rec.add_argument("--asset-urls", required=True, help="Path to asset-urls.json (created if missing)")
    rec.add_argument("pairs", nargs="+", help="<file>=<url> for each uploaded file")
    args = parser.parse_args(argv)
    try:
        saved = record_urls(Path(args.asset_urls), args.pairs)
    except (E2EResultsError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"✓ {len(saved)} uploaded file URL(s) in {args.asset_urls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
