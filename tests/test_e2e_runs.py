"""SavedRun regression tests."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from tests.support import ReviewFixture, REPO_ROOT


class SavedRunTests(ReviewFixture):
    def test_e2e_skill_keeps_checks_per_branch_and_moves_gifs(self) -> None:
        script = REPO_ROOT / "skills" / "e2e" / "scripts" / "e2e_runs.py"

        def runs(repo: Path, *args: str) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, str(script), *args, "--repo", str(repo)],
                                  capture_output=True, text=True, check=False)

        def git(repo: Path, *args: str) -> str:
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo,
                                  capture_output=True, text=True, check=True).stdout.strip()

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "shop"
            repo.mkdir()
            git(repo, "init", "-q", "-b", "main")
            (repo / "cart.ts").write_text("export const MIN = 5000;\n")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "cart")
            git(repo, "checkout", "-q", "-b", "feat/cart-banner")
            head = git(repo, "rev-parse", "HEAD")

            # The folder sits in the git directory, keyed by branch.
            res = runs(repo, "dir")
            self.assertEqual(res.returncode, 0, res.stderr)
            folder = Path(res.stdout.strip())
            self.assertEqual(folder, (repo / ".git" / "unmaze" / "e2e" / "feat-cart-banner").resolve())
            self.assertTrue((folder / "media").is_dir())
            status = json.loads(runs(repo, "status").stdout)
            self.assertIsNone(status["results"])
            self.assertFalse(status["stale"])

            # A valid run on HEAD is current; its passing browser step has its GIF.
            (folder / "media" / "S1-step1.gif").write_bytes(self.TINY_GIF)
            results = {
                "tested_sha": head, "summary": "Clicked through the cart.",
                "scenarios": [{"id": "S1", "title": "Banner", "why": "Shoppers see the goal.", "kind": "browser",
                               "status": "pass", "steps": [{"action": "Open the cart", "expected": "Banner",
                                                            "status": "pass", "gif": "media/S1-step1.gif"}]}],
            }
            (folder / "results.json").write_text(json.dumps(results))
            res = runs(repo, "check")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("1 passed, 0 failed, 0 skipped", res.stdout)
            status = json.loads(runs(repo, "status").stdout)
            self.assertEqual(status["results"], str(folder / "results.json"))
            self.assertEqual(status["tested_sha"], head)
            self.assertFalse(status["stale"])
            self.assertEqual(status["counts"], {"pass": 1, "fail": 0, "skipped": 0})
            self.assertFalse(status["has_failures"])

            # A local run with a failed scenario still passes structural check, but warns it is not board-ready.
            results["scenarios"][0]["status"] = "fail"
            results["scenarios"][0]["note"] = "Banner showed the wrong amount."
            results["scenarios"][0]["steps"][0]["status"] = "fail"
            (folder / "results.json").write_text(json.dumps(results))
            res = runs(repo, "check")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("0 passed, 1 failed, 0 skipped", res.stdout)
            self.assertIn("Not ready for a review board", res.stdout)
            self.assertTrue(json.loads(runs(repo, "status").stdout)["has_failures"])
            results["scenarios"][0]["status"] = "pass"
            results["scenarios"][0]["note"] = ""
            results["scenarios"][0]["steps"][0]["status"] = "pass"
            (folder / "results.json").write_text(json.dumps(results))

            # check holds the run to the plan and to its own claims.
            (folder / "scenarios.md").write_text(
                "## Scenarios\n### S1 — Banner\n- Kind: browser\n- Steps:\n  1. Open → Expected: banner\n"
                "### S2 — Quote API\n- Kind: api\n\n## Variants the code branches on\n- none\n")
            res = runs(repo, "check")
            self.assertEqual(res.returncode, 2)
            self.assertIn("S2 is in scenarios.md but not in results.json", res.stderr)
            api = {"id": "S2", "title": "Quote", "why": "Checkout uses it.", "kind": "browser", "status": "pass",
                   "steps": [{"action": "Call the quote API", "expected": "200", "status": "pass"}]}
            results["scenarios"].append(api)
            (folder / "results.json").write_text(json.dumps(results))
            self.assertIn("S2 is a api scenario in scenarios.md but `browser` in results.json", runs(repo, "check").stderr)
            api["kind"] = "api"
            (folder / "results.json").write_text(json.dumps(results))
            self.assertIn("S2 step 1: a passing api step needs the `response` it got", runs(repo, "check").stderr)
            api["steps"][0]["response"] = "HTTP 200"
            results["scenarios"][0]["steps"].append({"action": "Reload", "expected": "Same banner", "status": "skipped"})
            (folder / "results.json").write_text(json.dumps(results))
            self.assertIn("S1 is marked pass, but not every step passed", runs(repo, "check").stderr)
            results["scenarios"][0]["steps"].pop()
            del results["scenarios"][0]["steps"][0]["gif"]
            (folder / "results.json").write_text(json.dumps(results))
            res = runs(repo, "check")
            self.assertEqual(res.returncode, 2)
            self.assertIn("S1 step 1: a passing browser step needs its GIF", res.stderr)
            results["scenarios"][0]["steps"][0]["gif"] = "media/S1-step1.gif"

            # Uncommitted changes are reported but never make a run stale (a rerun on a dirty
            # tree would only be dirty again); a newer commit does.
            results["uncommitted_changes"] = True
            (folder / "results.json").write_text(json.dumps(results))
            self.assertEqual(runs(repo, "check").returncode, 0)
            status = json.loads(runs(repo, "status").stdout)
            self.assertFalse(status["stale"])
            self.assertTrue(status["uncommitted_changes"])
            results["uncommitted_changes"] = False
            (folder / "results.json").write_text(json.dumps(results))
            (repo / "cart.ts").write_text("export const MIN = 4000;\n")
            git(repo, "commit", "-q", "-am", "lower the bar")
            status = json.loads(runs(repo, "status").stdout)
            self.assertTrue(status["stale"])
            self.assertEqual(status["stale_reason"], "older_commit")
            self.assertFalse(json.loads(runs(repo, "status", "--sha", head).stdout)["stale"], "--sha picks the commit to compare with")
            self.assertIn("record the commit you tested", runs(repo, "check").stderr)

            # take-gif moves the newest export (browsers rename repeats to "name (1).gif").
            downloads = Path(tmp) / "Downloads"
            downloads.mkdir()
            old = downloads / "S1-step2.gif"
            old.write_bytes(b"old")
            stale_time = old.stat().st_mtime - 3600
            import os
            os.utime(old, (stale_time, stale_time))
            (downloads / "S1-step2 (1).gif").write_bytes(self.TINY_GIF)
            (downloads / "S1-step20.gif").write_bytes(b"other step")
            res = runs(repo, "take-gif", "S1-step2.gif", "--downloads", str(downloads))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual((folder / "media" / "S1-step2.gif").read_bytes(), self.TINY_GIF)
            self.assertTrue(old.exists(), "an export older than --max-age is left alone")
            self.assertTrue((downloads / "S1-step20.gif").exists(), "a different step's file is never taken")
            res = runs(repo, "take-gif", "S1-step3.gif", "--downloads", str(downloads))
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("export the GIF again", res.stderr)

            # A detached HEAD needs the branch named.
            git(repo, "checkout", "-q", "--detach")
            res = runs(repo, "dir")
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("--branch", res.stderr)
            res = runs(repo, "dir", "--branch", "feat/cart-banner")
            self.assertEqual(Path(res.stdout.strip()), folder)

    def test_e2e_affected_reruns_only_checks_whose_files_changed(self) -> None:
        e2e_runs = self._e2e_runs_module()
        with tempfile.TemporaryDirectory() as tmp:
            repo, git = self._e2e_repo(tmp)
            first = git(repo, "rev-parse", "HEAD")
            folder = e2e_runs.run_dir(str(repo), None)
            folder.mkdir(parents=True)
            (folder / "results.json").write_text(json.dumps({"tested_sha": first, "scenarios": [
                {"id": "S1", "status": "pass", "files": ["cart"]},
                {"id": "S2", "status": "pass", "files": ["admin/b.ts"]},
                {"id": "S3", "status": "pass"},
                {"id": "S4", "status": "fail", "files": ["admin/b.ts"]},
            ]}))
            (repo / "docs").mkdir()
            (repo / "docs" / "notes.md").write_text("x\n")
            git(repo, "add", ".")
            git(repo, "commit", "-q", "-m", "docs")
            out = e2e_runs.affected(str(repo), None, first)
            self.assertTrue(out["only_tests_or_docs"])
            self.assertEqual(out["failed"], ["S4"])
            self.assertEqual(out["rerun"], ["S4"], "a previously failed scenario always reruns, even on docs-only changes")
            (repo / "cart" / "a.ts").write_text("2\n")
            out = e2e_runs.affected(str(repo), None, first)
            self.assertFalse(out["only_tests_or_docs"])
            self.assertEqual(out["rerun"], ["S1", "S3", "S4"], "S3 lists no files and S4 previously failed")
            self.assertEqual(out["keep"], ["S2"])

    E2E_PLAN = """## Scenarios

### S1 — The banner says how much is left
- Why: shoppers see the goal.
- Kind: browser
- Files: cart
- Setup: Seed A:
  1. Insert the cart rows.
- Compare: yes
- Steps:
  1. Open the cart. → Look at: the banner → Expected: "Add $12.50 more" → Don't miss: none
  2. Remove the mug. → Look at: the banner
     → Expected: "Add $27.50 more" → Don't miss: none
- Check the truth: none needed

### S2 — Admin totals
- Why: admins see totals.
- Kind: browser
- Files: admin
- Compare: no
- Steps:
  1. Open admin. → Expected: totals

### S3 — The quote API answers
- Why: the app reads it.
- Kind: api
- Files: cart
- Steps:
  1. Call the quote API → Expected: 200

## Variants the code branches on
- none

## Better suited to unit or component tests
- Exact threshold math — already covered in tests/shipping.test.ts
"""

    def _e2e_runs_module(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("e2e_runs_mod", REPO_ROOT / "skills" / "e2e" / "scripts" / "e2e_runs.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def _e2e_repo(self, tmp: str):
        def git(repo: Path, *args: str) -> str:
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo,
                                  capture_output=True, text=True, check=True).stdout.strip()
        repo = Path(tmp) / "shop"
        (repo / "cart").mkdir(parents=True)
        (repo / "admin").mkdir()
        git(repo, "init", "-q", "-b", "feat")
        (repo / "cart" / "a.ts").write_text("1\n")
        (repo / "admin" / "b.ts").write_text("1\n")
        git(repo, "add", ".")
        git(repo, "commit", "-q", "-m", "one")
        return repo, git

    def test_e2e_plan_parsing_reads_steps_kind_and_compare(self) -> None:
        e2e_runs = self._e2e_runs_module()
        blocks = e2e_runs.scenario_blocks(self.E2E_PLAN)
        self.assertEqual(list(blocks), ["S1", "S2", "S3"])
        self.assertNotIn("## Variants", blocks["S3"])
        steps = e2e_runs.scenario_steps(blocks["S1"])
        self.assertEqual(len(steps), 2, "the Setup's numbered list is not a step")
        self.assertIn('Expected: "Add $27.50 more"', steps[1], "a wrapped step keeps its continuation line")
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "scenarios.md").write_text(self.E2E_PLAN)
            plan = e2e_runs.load_plan(Path(tmp))
            (Path(tmp) / "scenarios.md").write_text(self.E2E_PLAN.replace("- Why: shoppers see the goal.", "- Why:  shoppers\n  see the goal."))
            rewrapped = e2e_runs.load_plan(Path(tmp))
        self.assertEqual((plan["S1"]["kind"], plan["S1"]["compare"]), ("browser", True))
        self.assertEqual((plan["S2"]["compare"], plan["S3"]["kind"]), (False, "api"))
        self.assertEqual(plan["S1"]["hash"], rewrapped["S1"]["hash"], "re-wrapping a line keeps the plan hash")

    def test_e2e_triage_keeps_only_what_the_planner_explains(self) -> None:
        e2e_runs = self._e2e_runs_module()
        with tempfile.TemporaryDirectory() as tmp:
            repo, git = self._e2e_repo(tmp)
            first = git(repo, "rev-parse", "HEAD")
            folder = e2e_runs.run_dir(str(repo), None)
            folder.mkdir(parents=True)
            plan = self.E2E_PLAN.replace(
                "## Variants",
                "### S4 — Failed check\n- Kind: api\n- Files: admin\n- Steps:\n  1. Call API → Expected: 200\n\n"
                "### S5 — New check\n- Kind: browser\n- Steps:\n  1. Open it. → Look at: x → Expected: y\n\n## Variants",
            )
            (folder / "scenarios.md").write_text(plan)
            (folder / "results.json").write_text(json.dumps({"tested_sha": first, "scenarios": [
                {"id": "S1", "status": "pass", "files": ["cart"]},
                {"id": "S2", "status": "pass", "files": ["admin"]},
                {"id": "S3", "status": "pass", "files": ["cart"]},
                {"id": "S4", "status": "fail", "files": ["admin"]},
            ]}))
            (repo / "cart" / "a.ts").write_text("2\n")
            answer = ("## Scenarios\n### S5 — New check\n\n## Run again or keep\n"
                      "- S1 — keep — the change only renames a local variable the banner never shows\n"
                      "- S3 - keep -\n"
                      "- S4 — keep — admin files did not change\n")
            out = e2e_runs.triage(str(repo), None, first, answer)
            self.assertEqual(out["files_would_rerun"], ["S1", "S3", "S4"])
            self.assertEqual(out["run"], ["S3", "S4", "S5"], "empty reason, prior failure, and new scenario all run")
            self.assertEqual([(k["id"], k["by"]) for k in out["keep"]], [("S2", "files"), ("S1", "behavior")])
            self.assertIn("S1 (the change only renames", out["carried_note"])
            self.assertEqual(json.loads((folder / "rerun.json").read_text())["run"], ["S3", "S4", "S5"])
            self.assertEqual(e2e_runs.triage(str(repo), None, first, "no decisions at all")["undecided"], ["S1", "S3"])

    def test_e2e_preflight_gif_plan_and_before_reuse(self) -> None:
        e2e_runs = self._e2e_runs_module()
        with tempfile.TemporaryDirectory() as tmp:
            repo, git = self._e2e_repo(tmp)
            head = git(repo, "rev-parse", "HEAD")
            folder = e2e_runs.run_dir(str(repo), None)
            (folder / "media").mkdir(parents=True)
            (folder / "scenarios.md").write_text(self.E2E_PLAN)
            downloads = Path(tmp) / "dl"
            downloads.mkdir()
            out = e2e_runs.preflight(str(repo), None, "http://127.0.0.1:9", None, None,
                                     ["seed=true", "user=exit 3"], [], downloads)
            self.assertFalse(out["ok"])
            self.assertTrue(any("does not answer" in p for p in out["problems"]))
            self.assertTrue(any("Check `user` failed" in p for p in out["problems"]))
            self.assertEqual([c["ok"] for c in out["checks"]], [True, False])
            rows = {r["id"]: r for r in out["browser"]}
            self.assertEqual(out["other"], ["S3"])
            self.assertEqual(rows["S1"]["gifs"], ["S1-step1.gif", "S1-step2.gif"])
            self.assertEqual(rows["S1"]["before"], "record")
            self.assertNotIn("before", rows["S2"], "no before GIFs without Compare: yes")
            self.assertTrue(any("S2 step 1 names no 'Look at'" in w for w in out["warnings"]))

            # "Before" GIFs are reused only for the same base commit and the same plan.
            for name in ("S1-step1-before.gif", "S1-step2-before.gif"):
                (folder / "media" / name).write_bytes(self.TINY_GIF)
            self.assertEqual(e2e_runs.before_done(str(repo), None, "S1", "abc1234"), [])
            rows = {r["id"]: r for r in e2e_runs.preflight(str(repo), None, "http://127.0.0.1:9", None, "abc1234", [], [], downloads)["browser"]}
            self.assertEqual(rows["S1"]["before"], "reuse")
            rows = {r["id"]: r for r in e2e_runs.preflight(str(repo), None, "http://127.0.0.1:9", None, "def5678", [], [], downloads)["browser"]}
            self.assertEqual(rows["S1"]["before"], "record", "a new base commit needs new before GIFs")
            (folder / "scenarios.md").write_text(self.E2E_PLAN.replace("Open the cart.", "Open the cart page."))
            rows = {r["id"]: r for r in e2e_runs.preflight(str(repo), None, "http://127.0.0.1:9", None, "abc1234", [], [], downloads)["browser"]}
            self.assertEqual(rows["S1"]["before"], "record", "a changed step needs new before GIFs")

            # GIFs older than the preflight don't count for a scenario being run again; reused before GIFs do.
            (folder / "scenarios.md").write_text(self.E2E_PLAN)
            e2e_runs.preflight(str(repo), None, "http://127.0.0.1:9", None, "abc1234", [], [], downloads)
            pre = json.loads((folder / "preflight.json").read_text())
            pre["started_at"] = time.time() + 5
            (folder / "preflight.json").write_text(json.dumps(pre))
            (folder / "media" / "S1-step1.gif").write_bytes(self.TINY_GIF)
            gifs = e2e_runs.missing_gifs(str(repo), None, ["S1"])
            self.assertEqual(gifs["S1"], {"missing": ["S1-step1.gif", "S1-step2.gif"], "missing_before": []})

    def test_e2e_combine_and_extract_frames(self) -> None:
        import shutil
        from unittest import mock
        from unmaze.images import gif_dimensions, gif_duration_ms, parse_image_dimensions

        e2e_runs = self._e2e_runs_module()
        example_media = REPO_ROOT / "examples" / "free-shipping" / "e2e" / "media"
        self.assertGreater(gif_duration_ms((example_media / "S1-step1.gif").read_bytes()), 0)

        with tempfile.TemporaryDirectory() as tmp:
            repo, git = self._e2e_repo(tmp)
            head = git(repo, "rev-parse", "HEAD")
            folder = e2e_runs.run_dir(str(repo), None)
            media = folder / "media"
            media.mkdir(parents=True)
            (folder / "scenarios.md").write_text(self.E2E_PLAN)
            shutil.copy2(example_media / "S1-step1-before.gif", media / "S1-step1-before.gif")
            shutil.copy2(example_media / "S1-step2.gif", media / "S1-step1.gif")

            # Graceful fallback when ffmpeg is not installed.
            with mock.patch("shutil.which", return_value=None):
                no_ff = e2e_runs.combine_compare(str(repo), None)
                self.assertFalse(no_ff["ffmpeg"])
                self.assertEqual(no_ff["combined"], {})
                no_ext = e2e_runs.extract_frames(str(repo), None, Path(tmp) / "frames-none")
                self.assertFalse(no_ext["ffmpeg"])

            if not shutil.which("ffmpeg"):
                return

            # Real ffmpeg merges uneven durations into one frame-synced side-by-side GIF.
            res = e2e_runs.combine_compare(str(repo), None)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["combined"], {"S1": ["media/S1-step1-compare.gif"]})
            cmp_path = media / "S1-step1-compare.gif"
            self.assertTrue(cmp_path.is_file())
            cmp_bytes = cmp_path.read_bytes()
            w, h = gif_dimensions(cmp_bytes)
            bw, bh = gif_dimensions((media / "S1-step1-before.gif").read_bytes())
            self.assertEqual((w, h), (bw * 2 + 2, bh), "each side keeps its recorded size")
            expected_dur = max(
                gif_duration_ms((media / "S1-step1-before.gif").read_bytes()),
                gif_duration_ms((media / "S1-step1.gif").read_bytes()),
            )
            self.assertEqual(gif_duration_ms(cmp_bytes), expected_dur, "shorter clip is padded so loops stay synced")

            # A passing browser step with compare_gif alone satisfies e2e_runs.check().
            results = {
                "tested_sha": head,
                "summary": "Synced compare run.",
                "scenarios": [
                    {
                        "id": "S1", "title": "Banner", "why": "Shoppers see it.", "kind": "browser",
                        "status": "pass", "compare": True,
                        "steps": [{"action": "Open cart", "expected": "Banner", "status": "pass",
                                   "compare_gif": "media/S1-step1-compare.gif"}],
                    },
                    {"id": "S2", "title": "Admin", "why": "Totals.", "kind": "browser", "status": "skipped",
                     "note": "No admin locally.", "steps": [{"action": "Open admin", "expected": "Totals", "status": "skipped"}]},
                    {"id": "S3", "title": "Quote API", "why": "API.", "kind": "api", "status": "pass",
                     "steps": [{"action": "GET /quote", "expected": "200", "status": "pass", "response": "HTTP 200"}]},
                ],
            }
            (folder / "results.json").write_text(json.dumps(results))
            self.assertEqual(e2e_runs.check(str(repo), None), [])

            # extract-frames exports resting before/after PNGs so /unmaze can reuse them without Chrome.
            frames_dir = Path(tmp) / "visuals"
            ext = e2e_runs.extract_frames(str(repo), None, frames_dir, ["S1"])
            self.assertTrue(ext["ok"], ext)
            roles = {f["role"]: Path(f["png"]) for f in ext["frames"]}
            self.assertEqual(set(roles), {"before", "after"})
            for png in roles.values():
                self.assertTrue(png.is_file())
                self.assertIsNotNone(parse_image_dimensions(png.read_bytes(), "image/png"))
