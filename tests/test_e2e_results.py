"""E2EResults regression tests."""

from __future__ import annotations

import copy
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from tests.support import ReviewFixture, REPO_ROOT, SCRIPTS_DIR

import build_artifact


class E2EResultsTests(ReviewFixture):
    def test_e2e_results_render_section_sidebar_pill_and_uploaded_gif(self) -> None:
        gif_sha = hashlib.sha256(self.TINY_GIF).hexdigest()
        gif_url = "https://claude.ai/_blob/s1-step1.gif"
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), self._e2e_results(), asset_urls={gif_sha: gif_url})
            self.assertEqual(res.returncode, 0, res.stderr)
            html_out = (work / "review.html").read_text(encoding="utf-8")
            md = (work / "review.md").read_text(encoding="utf-8")

        # Sidebar: after the chapters, before the Appendix, with a pass count badge.
        e2e_tab = re.search(r'<button type="button" class="arc-tab arc-tab-e2e" data-panel-index="(\d+)">(.*?)</button>', html_out, re.S)
        self.assertIsNotNone(e2e_tab)
        self.assertEqual(e2e_tab.group(1), "6", "5 steps, then the checks, then the Appendix")
        self.assertIn("Tested end to end", e2e_tab.group(2))
        self.assertIn(">2/3<", e2e_tab.group(2))
        self.assertLess(html_out.index("arc-tab-e2e"), html_out.index('<span class="arc-tab-label">Appendix'))
        self.assertIn('id="step-e2e" data-step-id="step-e2e" data-panel-index="6"', html_out)
        self.assertIn('id="step-mechanical" data-step-id="step-mechanical" data-panel-index="7"', html_out)
        self.assertLess(html_out.index('id="step-e2e"'), html_out.index('id="step-mechanical"'))
        # The last step leads into the checks, the checks lead into the Appendix.
        self.assertIn('data-default-label="Tested end to end →" data-goto-index="6"', html_out)
        self.assertIn('data-default-label="Appendix (2) →" data-goto-index="7"', html_out)

        # Overview pill links to the section; skipped gray, no fail badge on review boards.
        pill = re.search(r'<button type="button" class="e2e-pill[^"]*" data-goto-index="6">(.*?)</button>', html_out, re.S)
        self.assertIsNotNone(pill)
        self.assertIn("Tested end to end: 2 of 3 passed", re.sub(r"<[^>]+>", "", pill.group(1)))
        self.assertNotIn("e2e-pill-fail", html_out)
        self.assertIn('class="e2e-pill-skip">1 skipped', pill.group(1))
        self.assertLess(html_out.index("e2e-pill"), html_out.index('class="this-pr-block"'))

        # Header, cards (skipped first, then passed), kinds in plain words.
        self.assertIn("We checked duplicate webhooks end to end; 2 checks passed and the worker check was skipped.", html_out)
        self.assertIn("Local app, Chrome", html_out)
        self.assertIn("Tested on commit <code>0123456</code> · Nov 27, 2026 12:00 UTC", html_out)
        self.assertNotIn("older commit", html_out, "no head commit known, so no warning")
        order = [html_out.index(f'id="e2e-{sid}"') for sid in ("S3", "S1", "S2")]
        self.assertEqual(order, sorted(order))
        for kind in ("In the browser", "Through the API", "Background job"):
            self.assertIn(kind, html_out)
        self.assertIn("No worker runs locally.", html_out)

        # Step GIF from --asset-urls, opening in the existing zoom; API step request/response collapsed.
        self.assertRegex(html_out, r'<img src="' + re.escape(gif_url) + r'" loading="lazy" alt="[^"]+" width="1" height="1">')
        gif_card = html_out[html_out.index('class="visual-card e2e-gif"'):]
        self.assertIn('class="vis-zoom-btn e2e-gif-open"', gif_card[:400])
        self.assertNotIn("GIF appears after upload", html_out)
        self.assertRegex(html_out, r'<details class="e2e-io">\s*<summary>Request and response</summary>')
        self.assertIn("HTTP 200", html_out)

        # "Proves the code in" links to the steps whose diff covers the listed files.
        proves = re.search(r'<p class="e2e-proves">(.*?)</p>', html_out, re.S).group(1)
        self.assertIn('data-goto-step="step-2"', proves)
        self.assertIn('data-goto-step="step-3"', proves)
        self.assertNotIn('data-goto-step="step-1"', proves)
        self.assertEqual(html_out.count('class="e2e-proves"'), 1, "omitted for scenarios without matching files")

        # stdout: nothing left to upload; capabilities keeps GitHub and adds assets.
        self.assertNotIn("e2e-uploads=", res.stdout)
        caps = self._stdout_capabilities(res.stdout)
        self.assertEqual(caps["assets"], {})
        self.assertEqual(caps["mcp"]["servers"][0]["server"], "GitHub")

        # Markdown summary
        self.assertIn("## Tested end to end", md)
        self.assertIn("We checked duplicate webhooks end to end; 2 checks passed and the worker check was skipped.", md)
        self.assertIn("Tested on commit `0123456`", md)
        self.assertIn("| Scenario | How | Result |", md)
        self.assertIn(f"[step 1]({gif_url})", md)
        self.assertIn("| The webhook route answers duplicates with 200 | Through the API | Passed |", md)
        self.assertIn("| Expired claims get picked up again | Background job | Skipped: No worker runs locally. |", md)
        self.assertLess(md.index("## Tested end to end"), md.index("## Appendix"))

    def test_e2e_gif_without_url_gets_placeholder_and_upload_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gif_sha = hashlib.sha256(self.TINY_GIF).hexdigest()
            res, work = self._e2e_build(Path(tmp), self._e2e_results(), with_pr=False,
                                        asset_urls={gif_sha: "javascript:alert(1)", "f" * 64: "https://claude.ai/_blob/x"})
            self.assertEqual(res.returncode, 0, res.stderr)
            html_out = (work / "review.html").read_text(encoding="utf-8")
            gif_path = str((Path(tmp) / "e2e" / "media" / "S1-step1.gif").resolve())

        self.assertIn("GIF appears after upload", html_out)
        self.assertNotIn("javascript:alert(1)", html_out, "only https:// and /_blob/ URLs are used")
        upload_lines = [ln for ln in res.stdout.splitlines() if ln.startswith("e2e-uploads=")]
        self.assertEqual(len(upload_lines), 1)
        self.assertEqual(json.loads(upload_lines[0].removeprefix("e2e-uploads=")), [gif_path])
        self.assertEqual(self._stdout_capabilities(res.stdout), {"assets": {}}, "printed even without a GitHub PR")

        # A /_blob/ path counts as uploaded.
        with tempfile.TemporaryDirectory() as tmp:
            res2, work2 = self._e2e_build(Path(tmp), self._e2e_results(), with_pr=False,
                                          asset_urls={gif_sha: "/_blob/abc"})
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertIn('<img src="/_blob/abc" loading="lazy"', (work2 / "review.html").read_text(encoding="utf-8"))
            self.assertNotIn("e2e-uploads=", res2.stdout)

        # No GIF at all: no upload line and no assets capability.
        results = self._e2e_results()
        del results["scenarios"][0]["steps"][0]["gif"]
        with tempfile.TemporaryDirectory() as tmp:
            res3, _ = self._e2e_build(Path(tmp), results, with_pr=False, gif=False)
            self.assertEqual(res3.returncode, 0, res3.stderr)
            self.assertNotIn("e2e-uploads=", res3.stdout)
            self.assertNotIn("capabilities=", res3.stdout)

    def test_e2e_inline_gifs_embed_for_a_board_opened_from_disk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), self._e2e_results(), with_pr=False, inline_gifs=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            html_out = (work / "review.html").read_text(encoding="utf-8")

        data_uri = "data:image/gif;base64," + base64.b64encode(self.TINY_GIF).decode("ascii")
        self.assertIn(f'<img src="{data_uri}" loading="lazy"', html_out)
        self.assertNotIn("GIF appears after upload", html_out)
        self.assertNotIn("e2e-uploads=", res.stdout, "nothing to upload")
        self.assertNotIn("capabilities=", res.stdout, "an embedded GIF needs no asset store")

    def test_e2e_record_urls_merges_by_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            gif = tmp_path / "a.gif"
            gif.write_bytes(self.TINY_GIF)
            urls = tmp_path / "asset-urls.json"
            urls.write_text(json.dumps({"f" * 64: "https://claude.ai/_blob/old"}), encoding="utf-8")
            script = str(SCRIPTS_DIR / "e2e_results.py")
            res = subprocess.run([sys.executable, script, "record-urls", "--asset-urls", str(urls), f"{gif}=/_blob/new"],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(json.loads(urls.read_text(encoding="utf-8")),
                             {"f" * 64: "https://claude.ai/_blob/old", hashlib.sha256(self.TINY_GIF).hexdigest(): "/_blob/new"})
            bad = subprocess.run([sys.executable, script, "record-urls", "--asset-urls", str(urls), f"{gif}=http://x/y"],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(bad.returncode, 2)

    def test_e2e_stale_commit_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), self._e2e_results(), head_sha="fedcba9876543210fedcba9876543210fedcba98")
            self.assertEqual(res.returncode, 0, res.stderr)
            html_out = (work / "review.html").read_text(encoding="utf-8")
            md = (work / "review.md").read_text(encoding="utf-8")
        self.assertIn("These checks ran on an older commit (0123456), not the latest one (fedcba9).", html_out)
        self.assertIn("These checks ran on an older commit (0123456), not the latest one (fedcba9).", md)

        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), self._e2e_results(), head_sha=self.TESTED_SHA)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("older commit", (work / "review.html").read_text(encoding="utf-8"))

    def test_e2e_results_validation_failures_exit_2(self) -> None:
        def broken(mutate) -> dict:
            results = self._e2e_results()
            mutate(results)
            return results

        def dup_ids(r: dict) -> None:
            r["scenarios"][1]["id"] = "S1"

        def pop(path: list, key: str):
            def _m(r: dict) -> None:
                target = r
                for part in path:
                    target = target[part]
                del target[key]
            return _m

        def setv(path: list, key: str, value):
            def _m(r: dict) -> None:
                target = r
                for part in path:
                    target = target[part]
                target[key] = value
            return _m

        cases = [
            (pop([], "tested_sha"), "tested_sha"),
            (pop([], "summary"), "summary"),
            (pop([], "scenarios"), "scenarios"),
            (setv([], "scenarios", []), "scenarios"),
            (pop(["scenarios", 0], "id"), "`id`"),
            (pop(["scenarios", 0], "title"), "`title`"),
            (pop(["scenarios", 0], "why"), "`why`"),
            (pop(["scenarios", 0], "kind"), "`kind`"),
            (pop(["scenarios", 0], "status"), "`status`"),
            (setv(["scenarios", 0], "steps", []), "at least one step"),
            (pop(["scenarios", 0, "steps", 1], "action"), "`action`"),
            (pop(["scenarios", 0, "steps", 1], "expected"), "`expected`"),
            (pop(["scenarios", 0, "steps", 1], "status"), "`status`"),
            (setv(["scenarios", 0], "kind", "desktop"), "browser, api, job"),
            (setv(["scenarios", 0], "status", "passed"), "pass, fail, skipped"),
            (setv(["scenarios", 0, "steps", 0], "status", "ok"), "pass, fail, skipped"),
            (dup_ids, "duplicate scenario id `S1`"),
            (setv(["scenarios", 1], "status", "fail"), "needs a `note`"),
            (pop(["scenarios", 2], "note"), "needs a `note`"),
            (setv(["scenarios", 0, "steps", 0], "gif", "media/missing.gif"), "media/missing.gif"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for mutate, expected in cases:
                res, _ = self._e2e_build(Path(tmp), broken(mutate))
                self.assertEqual(res.returncode, 2, f"{expected}: {res.stdout}{res.stderr}")
                self.assertIn("E2E results error", res.stderr)
                self.assertIn(expected, res.stderr)
            (Path(tmp) / "e2e" / "results.json").write_text("{not json", encoding="utf-8")
            res = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "build_artifact.py"), "--manifest", str(Path(tmp) / "work" / "diff-manifest.json"),
                 "--plan", str(REPO_ROOT / "examples" / "sample-plan.json"), "--assets-dir", str(REPO_ROOT / "examples"),
                 "--out", str(Path(tmp) / "x.html"), "--e2e-results", str(Path(tmp) / "e2e" / "results.json")],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 2)
            self.assertIn("E2E results error", res.stderr)

    def test_e2e_results_strings_are_escaped(self) -> None:
        evil = "<script>e2e()</script>"
        results = self._e2e_results()
        results["summary"] = f"Summary {evil}"
        results["environment"] = f"Env <img src=x onerror=alert(1)>"
        sc = results["scenarios"][1]
        sc.update({"id": "S2\"><b>", "title": f"T {evil}", "why": f"W {evil}", "note": f"N {evil}", "files": [f"x{evil}.ts"]})
        sc["steps"][0].update({"action": f"A {evil}", "expected": f"E {evil}", "request": f"R {evil}", "response": f"P {evil}"})
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), results)
            self.assertEqual(res.returncode, 0, res.stderr)
            html_out = (work / "review.html").read_text(encoding="utf-8")
        self.assertNotIn(evil, html_out)
        self.assertNotIn("<img src=x onerror=alert(1)>", html_out)
        self.assertNotIn('S2"><b>', html_out)
        self.assertIn("T &lt;script&gt;e2e()&lt;/script&gt;", html_out)
        self.assertIn("P &lt;script&gt;e2e()&lt;/script&gt;", html_out)

    def test_e2e_uncommitted_changes_are_shown_and_validated(self) -> None:
        results = self._e2e_results()
        results["uncommitted_changes"] = True
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), results, with_pr=False, inline_gifs=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("Tested on commit <code>0123456</code> plus uncommitted changes", (work / "review.html").read_text(encoding="utf-8"))
        results["uncommitted_changes"] = "yes"
        with tempfile.TemporaryDirectory() as tmp:
            res, _ = self._e2e_build(Path(tmp), results, with_pr=False)
            self.assertEqual(res.returncode, 2)
            self.assertIn("`uncommitted_changes` must be true or false", res.stderr)

    def test_board_without_e2e_results_is_unchanged(self) -> None:
        # The sample snapshot has a check named "e2e-webhooks", so match the section's own markup.
        markers = ("Tested end to end", ".e2e-", 'class="e2e', "arc-tab-e2e", "step-e2e")
        for with_pr in (True, False):
            with tempfile.TemporaryDirectory() as tmp:
                res, work = self._e2e_build(Path(tmp), None, with_pr=with_pr)
                self.assertEqual(res.returncode, 0, res.stderr)
                html_out = (work / "review.html").read_text(encoding="utf-8")
                md = (work / "review.md").read_text(encoding="utf-8")
            for marker in markers:
                self.assertNotIn(marker, html_out)
                self.assertNotIn(marker, md)
            self.assertNotIn("e2e-uploads=", res.stdout)
            stdout_lines = [ln.split(" ")[1] if ln.startswith("✓") else ln for ln in res.stdout.splitlines()]
            self.assertEqual(stdout_lines, ["Verified", "Interactive"] + (["GitHub"] if with_pr else []) + ["Companion"])
            if with_pr:
                self.assertNotIn("assets", self._stdout_capabilities(res.stdout))
            else:
                self.assertIsNone(self._stdout_capabilities(res.stdout))

        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan), search_dirs=[REPO_ROOT / "examples"]
        )
        self.assertEqual(build_artifact.build_html_artifact(manifest, validated),
                         build_artifact.build_html_artifact(manifest, validated, e2e=None))

    def test_e2e_steps_show_where_to_look_and_before_vs_after_page(self) -> None:
        results = self._e2e_results()
        s1 = results["scenarios"][0]
        s1["compare"] = True
        s1["steps"][0].update({"look_at": "The badge next to the payment", "dont_miss": "Only one row shows",
                               "before_gif": "media/S1-step1.gif"})
        s1["steps"][1]["before_note"] = "The old app has no duplicate badge to show."
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), results, inline_gifs=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            html_out = (work / "review.html").read_text(encoding="utf-8")
            md = (work / "review.md").read_text(encoding="utf-8")
        # One row per check; the first one opens; steps say where to look and what not to miss.
        self.assertEqual(html_out.count('name="e2e-checks" open'), 1)
        self.assertIn('<span class="e2e-k">Where to look</span>The badge next to the payment', html_out)
        self.assertIn("Don't miss</span>Only one row shows", html_out)
        # One step open at a time: the first step with a recording; the others fold to their "Do" line.
        self.assertIn('data-e2e-pick="1" role="button" tabindex="0" aria-expanded="true"', html_out)
        self.assertIn('data-e2e-pick="2" role="button" tabindex="0" aria-expanded="false"', html_out)
        self.assertIn('class="e2e-player"', html_out)
        # The player sticks below the top bar's measured height, which grows when the bar wraps.
        self.assertIn('setProperty("--e2e-top"', html_out)
        self.assertIn("top: calc(var(--e2e-top, 3.35rem) + 0.75rem)", html_out)
        # Before vs after: its own page after the checks, before the Appendix.
        self.assertIn('id="step-cmp" data-step-id="step-cmp" data-panel-index="7"', html_out)
        self.assertIn('id="step-mechanical" data-step-id="step-mechanical" data-panel-index="8"', html_out)
        self.assertIn('data-default-label="Before vs after →" data-goto-index="7"', html_out)
        cmp_html = html_out[html_out.index('id="step-cmp"'):html_out.index('id="step-mechanical"')]
        self.assertIn('<span class="e2e-gif-label">Before</span>', cmp_html)
        self.assertIn('<span class="e2e-gif-label">After</span>', cmp_html)
        self.assertIn("The old app has no duplicate badge to show.", cmp_html)
        self.assertNotIn("The webhook route answers duplicates", cmp_html, "only compared checks")
        self.assertIn("Before vs after: 2 step(s)", md)

    def test_e2e_before_gif_needs_compare(self) -> None:
        results = self._e2e_results()
        results["scenarios"][0]["steps"][0]["before_gif"] = "media/S1-step1.gif"
        with tempfile.TemporaryDirectory() as tmp:
            res, _ = self._e2e_build(Path(tmp), results)
        self.assertEqual(res.returncode, 2)
        self.assertIn('need `"compare": true`', res.stderr)

    def test_e2e_failing_checks_are_rejected_from_board_and_blurb(self) -> None:
        # A failing scenario cannot be compiled into a review board.
        failing = self._e2e_results()
        failing["scenarios"][1].update({"status": "fail", "note": "The second call returned 500."})
        failing["scenarios"][1]["steps"][0]["status"] = "fail"
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), failing)
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
            self.assertIn("E2E results error", res.stderr)
            self.assertIn("S2", res.stderr)
            self.assertIn("The second call returned 500.", res.stderr)
            self.assertIn("Review boards cannot include failing end-to-end checks", res.stderr)
            self.assertFalse((work / "review.html").exists())

            # share-blurb enforces the same no-failure gate.
            (work / "plan.json").write_text(json.dumps(self.sample_plan), encoding="utf-8")
            blurb_fail = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "share-blurb",
                 "--work-dir", str(work), "--url", "https://claude.ai/code/artifact/demo",
                 "--e2e-results", str(Path(tmp) / "e2e" / "results.json")],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(blurb_fail.returncode, 2)
            self.assertIn("Review boards cannot include failing end-to-end checks", blurb_fail.stderr)

        # Even a scenario marked pass/skipped with a failing step is rejected.
        failing_step = self._e2e_results()
        failing_step["scenarios"][0]["steps"][1]["status"] = "fail"
        with tempfile.TemporaryDirectory() as tmp:
            res, _ = self._e2e_build(Path(tmp), failing_step)
            self.assertEqual(res.returncode, 2)
            self.assertIn("S1 step 2: failed.", res.stderr)

        # A passing + documented-skipped run builds cleanly and renders pass counts in share-blurb.
        with tempfile.TemporaryDirectory() as tmp:
            res, work = self._e2e_build(Path(tmp), self._e2e_results())
            self.assertEqual(res.returncode, 0, res.stderr)
            (work / "plan.json").write_text(json.dumps(self.sample_plan), encoding="utf-8")
            blurb_ok = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "board_registry.py"), "share-blurb",
                 "--work-dir", str(work), "--url", "https://claude.ai/code/artifact/demo",
                 "--e2e-results", str(Path(tmp) / "e2e" / "results.json")],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(blurb_ok.returncode, 0, blurb_ok.stderr)
            self.assertIn("2/3 checks passed", blurb_ok.stdout)

    def test_e2e_compare_gif_halves_uploads_and_renders_synced_compare(self) -> None:
        # Without compare: true, compare_gif is rejected.
        bad = self._e2e_results()
        bad["scenarios"][0]["steps"][0]["compare_gif"] = "media/S1-step1.gif"
        with tempfile.TemporaryDirectory() as tmp:
            res, _ = self._e2e_build(Path(tmp), bad)
            self.assertEqual(res.returncode, 2)
            self.assertIn('need `"compare": true`', res.stderr)

        # With compare_gif set alongside gif and before_gif, only the single combined GIF is uploaded.
        synced = self._e2e_results()
        s1 = synced["scenarios"][0]
        s1["compare"] = True
        s1["steps"][0].update({
            "before_gif": "media/S1-step1.gif",
            "compare_gif": "media/S1-step1-compare.gif",
        })
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            media = tmp_path / "e2e" / "media"
            media.mkdir(parents=True, exist_ok=True)
            # 202x50: two 100px sides with a 2px line between them.
            cmp_bytes = self.TINY_GIF[:6] + (202).to_bytes(2, "little") + (50).to_bytes(2, "little") + self.TINY_GIF[10:]
            (media / "S1-step1-compare.gif").write_bytes(cmp_bytes)
            res, work = self._e2e_build(Path(tmp), synced, with_pr=False)
            self.assertEqual(res.returncode, 0, res.stderr)
            upload_lines = [ln for ln in res.stdout.splitlines() if ln.startswith("e2e-uploads=")]
            self.assertEqual(len(upload_lines), 1)
            uploads = json.loads(upload_lines[0].removeprefix("e2e-uploads="))
            self.assertEqual(uploads, [str((media / "S1-step1-compare.gif").resolve())],
                             "only the combined compare_gif is uploaded, halving uploads")

            # After upload (or inline), both Tested end to end and Before vs after render the synced composite GIF.
            res2, work2 = self._e2e_build(Path(tmp), synced, with_pr=False, inline_gifs=True)
            self.assertEqual(res2.returncode, 0, res2.stderr)
            html_out = (work2 / "review.html").read_text(encoding="utf-8")
            e2e_html = html_out[html_out.index('id="step-e2e"'):html_out.index('id="step-cmp"')]
            cmp_html = html_out[html_out.index('id="step-cmp"'):html_out.index('id="step-mechanical"')]
            self.assertIn("Before vs after (synced)", e2e_html)
            for section in (e2e_html, cmp_html):
                # Each side is a crop of the same file, so it can be shown alone at its own size.
                self.assertIn('class="visual-card vis-compare-card e2e-cmp-card" data-compare-mode="slider"', section)
                self.assertIn("--vis-ar: 2.0000; --vis-w: 100; --crop-w: 202.0000%; --crop-x: 0.0000%", section)
                self.assertIn("--vis-ar: 2.0000; --vis-w: 100; --crop-w: 202.0000%; --crop-x: -102.0000%", section)
                for mode in ("slider", "split", "before", "after"):
                    self.assertIn(f'data-set-mode="{mode}"', section)

        # Fallback: separate before_gif + gif without compare_gif render in a unified interactive compare card.
        fallback = self._e2e_results()
        fallback["scenarios"][0]["compare"] = True
        fallback["scenarios"][0]["steps"][0]["before_gif"] = "media/S1-step1.gif"
        with tempfile.TemporaryDirectory() as tmp:
            res3, work3 = self._e2e_build(Path(tmp), fallback, with_pr=False, inline_gifs=True)
            self.assertEqual(res3.returncode, 0, res3.stderr)
            html3 = (work3 / "review.html").read_text(encoding="utf-8")
            cmp_html3 = html3[html3.index('id="step-cmp"'):html3.index('id="step-mechanical"')]
            self.assertIn("vis-compare-card e2e-cmp-card", cmp_html3)
            self.assertIn('class="vis-cmp-range"', cmp_html3)
            self.assertIn('class="vis-cmp-zoom"', cmp_html3)

    def test_compare_layouts_start_large_and_shrunk_joins_are_reported(self) -> None:
        from unmaze.board.visuals.panel import compare_mode
        from unmaze.e2e.results import compare_panes, shrunk_compare_gifs

        # Wide screens never start side by side, where each would get half the card.
        self.assertEqual(compare_mode((1568, 759), (1568, 759)), "slider")
        self.assertEqual(compare_mode((1568, 759), (1568, 759), in_sync=False), "after")
        self.assertEqual(compare_mode((1568, 759), (1568, 1600)), "after")
        self.assertEqual(compare_mode((760, 456), (760, 456), in_sync=False), "split")

        self.assertEqual(compare_panes((3138, 758), (1568, 758), (1568, 758)), [(0, 1568), (1570, 1568)])
        self.assertEqual(compare_panes((1002, 400), (1600, 800), (400, 800)), [(0, 800), (802, 200)])
        self.assertEqual(compare_panes((1282, 310), None, None), [(0, 640), (642, 640)])
        self.assertIsNone(compare_panes((1, 1), None, None))

        def model(joined: int, source: int) -> dict:
            gif = {"name": "S1-step1-compare.gif", "panes": [(0, joined), (joined + 2, joined)], "source_width": source}
            return {"scenarios": [{"steps": [{"compare_gif": gif}, {"compare_gif": None}]}]}

        self.assertEqual(shrunk_compare_gifs(model(640, 1568)), ["S1-step1-compare.gif"])
        self.assertEqual(shrunk_compare_gifs(model(1568, 1568)), [])
