"""Exercise the generated, standalone HTML with CHROME_BIN set to a Chromium executable."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support import REPO_ROOT, ReviewFixture

from unmaze.github.snapshot import build_github_config
from unmaze.owners.approvals import build_approvals
from unmaze.plan.validate import validate_and_normalize_plan
from unmaze.board.document import build_html_artifact


@unittest.skipUnless(os.environ.get("CHROME_BIN"), "set CHROME_BIN to run the browser test")
class BoardTemplateTests(ReviewFixture):
    def test_dynamic_board_views(self):
        manifest = self._build_sample_manifest()
        examples = REPO_ROOT / "examples"
        plan = validate_and_normalize_plan(manifest, self.sample_plan, search_dirs=[examples])
        activity = json.loads((examples / "sample-activity.json").read_text())
        activity.update(review_decision="REVIEW_REQUIRED", reviews=[])
        activity["owners"] = {"codeowners_path": "CODEOWNERS", "codeowners_text": "* @maya"}
        activity["threads"][0]["comments"][0]["body"] = "<b data-probe>literal markup</b>"
        approvals = build_approvals([f["path"] for f in manifest["files"]], activity)
        board = build_html_artifact(
            manifest, plan, search_dirs=[examples],
            github_cfg=build_github_config(manifest["meta"], activity), approvals=approvals,
        )
        probe = (REPO_ROOT / "tests/browser/board-templates.js").read_text()
        board = board.replace("</head>", "<script>" + probe + "</script></head>", 1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "board.html"
            page.write_text(board, encoding="utf-8")
            result = subprocess.run(
                [os.environ["CHROME_BIN"], "--headless", "--disable-gpu", "--disable-background-networking",
                 "--no-first-run", f"--user-data-dir={tmp}/profile", "--dump-dom", page.as_uri()],
                capture_output=True, text=True, timeout=30, check=True,
            )
        self.assertTrue('<pre id="result">PASS</pre>' in result.stdout, result.stdout[-1200:])
