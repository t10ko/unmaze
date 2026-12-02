"""Refresh regression tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from tests.support import ReviewFixture, SCRIPTS_DIR

import board_registry
import build_artifact
import refresh_plan


class RefreshTests(ReviewFixture):
    def _edited_sample_patch(self) -> str:
        """Sample PR after a follow-up push: one line inserted in the store, one brand-new docs file."""
        patch = self.sample_patch
        patch = patch.replace(
            "@@ -0,0 +1,52 @@\n+import type { ClaimDecision",
            "@@ -0,0 +1,53 @@\n+import type { ClaimDecision",
        )
        patch = patch.replace(
            "+    this.leaseTtlMs = options.leaseTtlMs ?? 60_000;\n",
            "+    this.leaseTtlMs = options.leaseTtlMs ?? 60_000;\n"
            "+    this.leaseTtlMs = Math.max(this.leaseTtlMs, 1_000);\n",
        )
        docs = (
            "diff --git a/docs/dedup.md b/docs/dedup.md\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            "+++ b/docs/dedup.md\n"
            "@@ -0,0 +1,2 @@\n"
            "+# Webhook dedup\n"
            "+Retries within 60s are skipped.\n"
        )
        return patch.replace("diff --git a/index.ts b/index.ts", docs + "diff --git a/index.ts b/index.ts", 1)

    def test_refresh_plan_carries_steps_over_to_a_newer_diff(self) -> None:
        old_manifest = self._build_sample_manifest()
        new_manifest = self._build_sample_manifest(self._edited_sample_patch())
        new_ids = {h["file_path"]: h["id"] for h in new_manifest["hunks"]}
        self.assertEqual(new_ids["docs/dedup.md"], "H004")
        self.assertEqual(new_ids["services/idempotency/store.ts"], "H008")

        refreshed, report = refresh_plan.refresh_plan(old_manifest, new_manifest, self.sample_plan)
        by_id = {st["id"]: st for st in refreshed["steps"]}

        # Renumbered hunks follow their lines; the inserted line shifts later slices by one.
        self.assertEqual(by_id["step-1"]["hunk_ids"], ["H006", "H009"])
        self.assertEqual(by_id["step-2"]["hunk_ids"], ["H008:1-35,53"])
        self.assertEqual(by_id["step-3"]["hunk_ids"], ["H008:36-52"])
        self.assertEqual(by_id["step-4"]["hunk_ids"], ["H003", "H002"])
        self.assertEqual(refreshed["mechanical"]["groups"][0]["hunk_ids"], ["H005", "H007"])
        self.assertEqual(
            [(h["hunk_id"], h["lines"]) for h in by_id["step-2"]["diff_highlights"]],
            [("H008", "15"), ("H008", "17-26"), ("H008", "27-30"), ("H008", "31-34")],
        )
        self.assertEqual(report["auto_assigned"], {"step-2": 1})
        self.assertEqual(report["dropped_lines"], 0)
        self.assertEqual([u["hunk_id"] for u in report["unclaimed_hunks"]], ["H004"])
        self.assertIn("step-2", report["steps_to_reread"])
        self.assertNotIn("step-4", report["steps_to_reread"])
        # The original plan object is untouched.
        self.assertEqual(self.sample_plan["steps"][1]["hunk_ids"], ["H007:1-34,52"])

        # The builder then flags only the brand-new docs hunk...
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_new:
            build_artifact.validate_and_normalize_plan(new_manifest, copy.deepcopy(refreshed))
        self.assertIn("H004", str(ctx_new.exception))
        self.assertNotIn("H008", str(ctx_new.exception))

        # ...and passes once the agent places it.
        refreshed["mechanical"]["groups"][0]["hunk_ids"].append("H004")
        validated = build_artifact.validate_and_normalize_plan(new_manifest, refreshed)
        self.assertEqual(len(validated["steps"]), 5)

    def test_board_registry_records_boards_and_hook_nudges_once_per_push(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()

            def git(*args: str) -> str:
                return subprocess.run(
                    ["git", *args], cwd=repo, check=True, capture_output=True, text=True
                ).stdout.strip()

            git("init", "-q", "-b", "main")
            git("config", "user.email", "t@example.com")
            git("config", "user.name", "T")
            (repo / "a.txt").write_text("one\n")
            git("add", ".")
            git("commit", "-q", "-m", "one")
            git("checkout", "-q", "-b", "feat/board")
            built_sha = git("rev-parse", "HEAD")

            out = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "work-dir", "--repo", str(repo), "--key", "pr-7"],
                capture_output=True, text=True, check=True,
            ).stdout.strip()
            work_dir = Path(out)
            self.assertTrue(work_dir.is_dir())
            self.assertIn(str(Path(".git") / "unmaze" / "boards" / "pr-7"), out)
            (work_dir / "diff-manifest.json").write_text(json.dumps({
                "meta": {"head_branch": "feat/board", "head_sha": built_sha,
                         "refresh_args": ["--pr", "https://github.com/o/r/pull/7"],
                         "pr_url": "https://github.com/o/r/pull/7"}
            }))
            subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "record", "--repo", str(repo),
                 "--work-dir", str(work_dir), "--url", "https://claude.ai/artifact/abc"],
                capture_output=True, text=True, check=True,
            )

            def run_hook(payload: dict) -> str:
                return subprocess.run(
                    [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "hook"],
                    input=json.dumps({"cwd": str(repo), **payload}),
                    capture_output=True, text=True, check=True,
                ).stdout.strip()

            push = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": "git push -u origin feat/board"}}
            # Board is fresh -> no nudge.
            self.assertEqual(run_hook(push), "")

            (repo / "a.txt").write_text("two\n")
            git("commit", "-q", "-am", "two")
            # Non-push commands never nudge.
            self.assertEqual(run_hook({**push, "tool_input": {"command": "git status"}}), "")
            nudge = json.loads(run_hook(push))
            ctx = nudge["hookSpecificOutput"]["additionalContext"]
            self.assertEqual(nudge["hookSpecificOutput"]["hookEventName"], "PostToolUse")
            self.assertIn("https://claude.ai/artifact/abc", ctx)
            self.assertIn("--refresh", ctx)
            self.assertIn("1 new commit", ctx)
            # Pushing the same commit again doesn't nudge twice...
            self.assertEqual(run_hook(push), "")
            # ...but a new session (or a compacted one) that lost the nudge is reminded again.
            self.assertIn("1 new commit", run_hook({"hook_event_name": "SessionStart"}))

            # Pausing stops nudges for later commits.
            subprocess.run([sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "pause", "--repo", str(repo)],
                           capture_output=True, text=True, check=True)
            (repo / "a.txt").write_text("three\n")
            git("commit", "-q", "-am", "three")
            self.assertEqual(run_hook(push), "")
            subprocess.run([sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "resume", "--repo", str(repo)],
                           capture_output=True, text=True, check=True)
            self.assertIn("2 new commits", run_hook({"hook_event_name": "SessionStart"}))

            # Outside any git repo the hook stays silent.
            self.assertEqual(
                subprocess.run(
                    [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "hook"],
                    input=json.dumps({"cwd": tmp, **push}), capture_output=True, text=True, check=True,
                ).stdout.strip(),
                "",
            )

    def test_push_detection_handles_quoted_git_options(self) -> None:
        pushes = [
            'git -c credential.helper= -c "credential.helper=!f() { echo username=x-access-token; '
            'echo \\"password=$(gh auth token)\\"; }; f" -c lfs.url=https://github.com/o/r.git/info/lfs '
            "push --force-with-lease=feat:abc1234 https://github.com/o/r.git HEAD:feat",
            "git -c user.name='T A' push",
            'git -c http.extraHeader="Authorization: Bearer x" push origin feat',
            'GIT_SSH_COMMAND="ssh -i ~/.ssh/k -o IdentitiesOnly=yes" git push -u origin feat',
        ]
        for command in pushes:
            self.assertTrue(board_registry.PUSH_CMD_RE.search(command), command)
        for command in ['git -c "alias.x=push y" status', 'git log --grep "push it"']:
            self.assertFalse(board_registry.PUSH_CMD_RE.search(command), command)

    def test_board_registry_follows_pushes_to_a_url(self) -> None:
        # `git push <url> HEAD:<branch>` updates the remote but not the remote-tracking ref, so
        # `@{upstream}` keeps pointing at the commit the board was first built from.
        with tempfile.TemporaryDirectory() as tmp:
            remote = Path(tmp) / "remote.git"
            repo = Path(tmp) / "repo"
            subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
            repo.mkdir()

            def git(*args: str) -> str:
                return subprocess.run(
                    ["git", *args], cwd=repo, check=True, capture_output=True, text=True
                ).stdout.strip()

            def registry(*args: str) -> str:
                return subprocess.run(
                    [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), *args, "--repo", str(repo)],
                    capture_output=True, text=True, check=True,
                ).stdout.strip()

            def record(head_sha: str) -> None:
                (work_dir / "diff-manifest.json").write_text(json.dumps({
                    "meta": {"head_branch": "feat", "head_sha": head_sha,
                             "refresh_args": ["--pr", "https://github.com/o/r/pull/7"]}
                }))
                registry("record", "--work-dir", str(work_dir), "--url", "https://claude.ai/artifact/abc")

            def run_hook(payload: dict) -> str:
                return subprocess.run(
                    [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "hook"],
                    input=json.dumps({"cwd": str(repo), **payload}),
                    capture_output=True, text=True, check=True,
                ).stdout.strip()

            git("init", "-q", "-b", "feat")
            git("config", "user.email", "t@example.com")
            git("config", "user.name", "T")
            (repo / "a.txt").write_text("one\n")
            git("add", ".")
            git("commit", "-q", "-m", "one")
            git("remote", "add", "origin", str(remote))
            git("push", "-q", "-u", "origin", "feat")
            work_dir = Path(registry("work-dir", "--key", "pr-7"))
            record(git("rev-parse", "HEAD"))

            # The same repository under a URL that differs from origin's, like an HTTPS push to a
            # remote configured over SSH: git then leaves origin's tracking ref alone.
            other_url = Path(tmp) / "same-remote.git"
            other_url.symlink_to(remote)

            def push_to_url() -> dict:
                command = (
                    'git -c credential.helper= -c "credential.helper=!f() { echo username=x; '
                    f'echo \\"password=y\\"; }}; f" push -q {other_url} HEAD:feat'
                )
                subprocess.run(command, shell=True, cwd=repo, check=True, capture_output=True)
                return {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": {"command": command}}

            (repo / "a.txt").write_text("two\n")
            git("commit", "-q", "-am", "two")
            push = push_to_url()
            self.assertNotEqual(git("rev-parse", "@{upstream}"), git("rev-parse", "HEAD"))
            self.assertIn("1 new commit", run_hook(push))

            # The board is refreshed and recorded at the pushed commit: nothing is stale anymore,
            # even though the remote-tracking ref still points at the first commit.
            record(git("rev-parse", "HEAD"))
            self.assertFalse(json.loads(registry("status"))["stale"])
            self.assertEqual(run_hook({"hook_event_name": "SessionStart"}), "")

            # A nudge the session never acted on is repeated at the next session start.
            (repo / "a.txt").write_text("three\n")
            git("commit", "-q", "-am", "three")
            self.assertIn("1 new commit", run_hook(push_to_url()))
            self.assertIn("1 new commit", run_hook({"hook_event_name": "SessionStart"}))

    def test_refresh_hook_only_counts_real_pushes_in_the_pushed_repo(self) -> None:
        cwd = "/work/app"
        self.assertEqual(board_registry.push_dir("git push", cwd), cwd)
        self.assertEqual(board_registry.push_dir("cd /work/plugin && git push -u origin main", cwd), "/work/plugin")
        self.assertEqual(board_registry.push_dir("git -C ../lib push", cwd), "/work/lib")
        self.assertEqual(board_registry.push_dir('cd "/a b" && git push', cwd), "/a b")
        pushed = {"tool_response": {"stdout": "", "stderr": "To github.com:o/r.git\n   1a..2b  feat -> feat"}}
        self.assertTrue(board_registry.push_happened(pushed))
        self.assertTrue(board_registry.push_happened({"tool_response": {"stderr": "Everything up-to-date"}}))
        grep_only = {"tool_response": {"stdout": "32:# `git push`, `git push -u origin x`", "stderr": ""}}
        self.assertFalse(board_registry.push_happened(grep_only), "a command that only mentions git push")
        self.assertTrue(board_registry.push_happened({}), "harnesses that send no output still count")
