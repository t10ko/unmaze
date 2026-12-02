"""Shared sample manifest, plan and end-to-end build fixtures."""

from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "unmaze" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import parse_diff


class ReviewFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.sample_patch = (REPO_ROOT / "examples" / "sample-hairball.patch").read_text(
            encoding="utf-8"
        )
        self.sample_plan = json.loads(
            (REPO_ROOT / "examples" / "sample-plan.json").read_text(encoding="utf-8")
        )

    def _build_sample_manifest(self, patch_text: str | None = None) -> dict:
        pr_url = "https://github.com/acme/payments/pull/142"
        files, hunks = parse_diff.parse_unified_diff(
            patch_text if patch_text is not None else self.sample_patch,
            repo_web_url="https://github.com/acme/payments",
            host_kind="github",
            pr_url=pr_url,
            head_ref="deadbeef",
        )
        hunk_by_id = {h["id"]: h for h in hunks}
        ctx_file = (
            REPO_ROOT / "examples" / "sample-context" / "api" / "routes" / "webhooks.ts"
        ).read_text(encoding="utf-8").splitlines()
        lookup = {"api/routes/webhooks.ts": ctx_file}
        for f in files:
            if f["status"] == "added":
                f["post_lines"] = [
                    ln["content"]
                    for hid in f["hunk_ids"]
                    for ln in hunk_by_id[hid]["lines"]
                    if ln["kind"] in {"add", "ctx"}
                ]
            elif f["path"] in lookup:
                f["post_lines"] = lookup[f["path"]]
        parse_diff.attach_surrounding_context(files, hunks, file_lines_lookup=lookup)
        return {
            "meta": {"title": "Test PR", "pr_url": pr_url},
            "stats": {
                "total_files": len(files),
                "total_hunks": len(hunks),
                "total_additions": sum(f["additions"] for f in files),
                "total_deletions": sum(f["deletions"] for f in files),
            },
            "files": files,
            "hunks": hunks,
        }

    TINY_GIF = (
        b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
        b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
    )

    TESTED_SHA = "0123456789abcdef0123456789abcdef01234567"

    def _e2e_results(self) -> dict:
        return {
            "tested_sha": self.TESTED_SHA,
            "tested_at": "2026-11-27T12:00:00Z",
            "environment": "Local app, Chrome",
            "summary": "We checked duplicate webhooks end to end; one API check failed.",
            "scenarios": [
                {
                    "id": "S1",
                    "title": "A retried webhook shows the deduplicated badge",
                    "why": "Support would see the same payment twice if this broke.",
                    "kind": "browser",
                    "status": "pass",
                    "files": ["services/idempotency/store.ts"],
                    "steps": [
                        {"action": "Open the payments page", "expected": "The page loads", "status": "pass",
                         "gif": "media/S1-step1.gif"},
                        {"action": "Send the same webhook twice", "expected": "One row with a badge", "status": "pass"},
                    ],
                },
                {
                    "id": "S2",
                    "title": "The webhook route answers duplicates with 200",
                    "why": "Stripe would retry forever on a 500.",
                    "kind": "api",
                    "status": "fail",
                    "note": "The second call returned 500.",
                    "steps": [
                        {"action": "Call POST /webhooks/stripe twice", "expected": "HTTP 200 both times", "status": "fail",
                         "request": "POST /webhooks/stripe\n{\"id\": \"evt_1\"}", "response": "HTTP 500\n{\"error\": \"boom\"}"},
                    ],
                },
                {
                    "id": "S3",
                    "title": "Expired claims get picked up again",
                    "why": "A crashed worker would block the event forever.",
                    "kind": "job",
                    "status": "skipped",
                    "note": "No worker runs locally.",
                    "steps": [{"action": "Wait 60 seconds", "expected": "The job retries", "status": "skipped"}],
                },
            ],
        }

    def _e2e_build(self, tmp_path: Path, results: dict | None, *, asset_urls: dict | None = None,
                   with_pr: bool = True, head_sha: str | None = None, gif: bool = True,
                   inline_gifs: bool = False) -> tuple[subprocess.CompletedProcess, Path]:
        work = tmp_path / "work"
        if not (work / "diff-manifest.json").exists():
            cmd = [sys.executable, str(SCRIPTS_DIR / "parse_diff.py"), "--patch", str(REPO_ROOT / "examples" / "sample-hairball.patch"),
                   "--context-dir", str(REPO_ROOT / "examples" / "sample-context"), "--out-dir", str(work)]
            if with_pr:
                cmd += ["--pr-url", "https://github.com/acme/payments/pull/142"]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr)
        manifest_path = work / "diff-manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["meta"]["head_sha"] = head_sha
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        cmd = [sys.executable, str(SCRIPTS_DIR / "build_artifact.py"), "--manifest", str(manifest_path),
               "--plan", str(REPO_ROOT / "examples" / "sample-plan.json"), "--assets-dir", str(REPO_ROOT / "examples"),
               "--out", str(work / "review.html"), "--markdown-out", str(work / "review.md")]
        if with_pr:
            cmd += ["--activity", str(REPO_ROOT / "examples" / "sample-activity.json")]
        if results is not None:
            res_dir = tmp_path / "e2e"
            (res_dir / "media").mkdir(parents=True, exist_ok=True)
            if gif:
                (res_dir / "media" / "S1-step1.gif").write_bytes(self.TINY_GIF)
            (res_dir / "results.json").write_text(json.dumps(results), encoding="utf-8")
            cmd += ["--e2e-results", str(res_dir / "results.json")]
        if asset_urls is not None:
            (tmp_path / "asset-urls.json").write_text(json.dumps(asset_urls), encoding="utf-8")
            cmd += ["--asset-urls", str(tmp_path / "asset-urls.json")]
        if inline_gifs:
            cmd += ["--inline-gifs"]
        return subprocess.run(cmd, capture_output=True, text=True, check=False), work

    @staticmethod
    def _stdout_capabilities(stdout: str) -> dict | None:
        lines = [ln for ln in stdout.splitlines() if "capabilities=" in ln]
        if not lines:
            return None
        return json.loads(re.search(r"capabilities=(\{.*\})", lines[0]).group(1))
