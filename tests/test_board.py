"""Board regression tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from tests.support import ReviewFixture, REPO_ROOT, SCRIPTS_DIR

import build_artifact
import github_panel


class BoardTests(ReviewFixture):
    def test_arc_sidebar_concept_modals_visuals_and_xss_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            evil_patch = (
                "diff --git a/xss.ts b/xss.ts\n"
                "new file mode 100644\n"
                "--- /dev/null\n"
                "+++ b/xss.ts\n"
                "@@ -0,0 +1,2 @@\n"
                "+const payload = '<script>alert(\"pwned\")</script>';\n"
                "+export default payload;\n"
            )
            patch_file = tmp_path / "evil.patch"
            patch_file.write_text(evil_patch, encoding="utf-8")

            out_dir = tmp_path / "out"
            res_parse = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "parse_diff.py"),
                    "--patch",
                    str(patch_file),
                    "--pr-url",
                    "javascript:alert(1)",
                    "--out-dir",
                    str(out_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_parse.returncode, 0, res_parse.stderr)

            evil_plan = {
                "title": "<img src=x onerror=alert(1)>",
                "concept_candidates_extracted": True,
                "concept_sweep_completed": True,
                "overview": {
                    "tldr": "Touches `AuthCore` and <script>evil()</script>.",
                    "before_state": "before",
                    "after_state": "after",
                    "links": [
                        {"kind": "ticket", "label": "<script>tix()</script>", "url": "https://example.com/browse/X-1"}
                    ],
                    "footprint": [
                        {
                            "path": "xss.ts",
                            "label": "<script>fp()</script>",
                            "change": "Adds <script>chg()</script>.",
                            "entry_points": ["<img src=y onerror=alert(2)>"],
                        }
                    ],
                    "ship_facts": {
                        "schema_migrations": "none",
                        "data_backfills": "none",
                        "config_and_secrets": "Adds <script>ship()</script>.",
                        "feature_flags": "none",
                        "dependencies": "none",
                        "api_contracts": "unknown",
                        "deploy_order": "none",
                    },
                },
                "concepts": [
                    {
                        "id": "auth-core",
                        "term": "AuthCore",
                        "file": "src/auth.ts",
                        "what_it_is": "Handles tokens <script>bad()</script>.",
                        "how_it_works": ["**Sync:** Checks headers."],
                        "related_steps": ["step-1"],
                    }
                ],
                "chapters": [
                    {"id": "ch-1", "title": "Core Chapter", "step_ids": ["step-1"]}
                ],
                "steps": [
                    {
                        "id": "step-1",
                        "layer": "core",
                        "title": "Check `AuthCore` & XSS",
                        "explanation": "Updates `AuthCore` safely.",
                        "table": {
                            "headers": ["Case", "Result"],
                            "rows": [["Valid", "Calls `AuthCore`"]],
                        },
                        "visuals": [
                            {
                                "src": str(REPO_ROOT / "examples" / "sample-webhook-ui.png"),
                                "figma_url": "https://www.figma.com/design/abc/Spec",
                                "caption": "UI caption",
                                "annotations": [
                                    {"kind": "circle", "x": 86, "y": 42, "r": 7, "label": "Badge <xss>"},
                                    {"kind": "arrow", "from_x": 50, "from_y": 25, "to_x": 75, "to_y": 40},
                                ],
                            }
                        ],
                        "hunk_ids": ["H001"],
                    }
                ],
            }
            plan_file = out_dir / "plan.json"
            plan_file.write_text(json.dumps(evil_plan), encoding="utf-8")

            html_out = out_dir / "review.html"
            res_build = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "build_artifact.py"),
                    "--manifest",
                    str(out_dir / "diff-manifest.json"),
                    "--plan",
                    str(plan_file),
                    "--out",
                    str(html_out),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_build.returncode, 0, res_build.stderr)
            rendered = html_out.read_text(encoding="utf-8")

            # XSS safety
            self.assertNotIn('<script>alert("pwned")</script>', rendered)
            self.assertNotIn("<script>evil()</script>", rendered)
            self.assertNotIn("<script>bad()</script>", rendered)
            self.assertNotIn("<img src=x onerror=alert(1)>", rendered)
            self.assertNotIn("javascript:alert(1)", rendered)
            for payload in ("<script>tix()</script>", "<script>fp()</script>", "<script>chg()</script>",
                            "<img src=y onerror=alert(2)>", "<script>ship()</script>"):
                self.assertNotIn(payload, rendered)

            # Arc sidebar + Concept Modal + Single-spaced diff + SVG overlay
            self.assertIn('class="arc-sidebar"', rendered)
            self.assertIn('data-concept="auth-core"', rendered)
            self.assertIn('id="concept-tpl-auth-core"', rendered)
            self.assertIn('<span class="tok-kw">const</span>', rendered)
            code_match = re.search(r'<code class="diff-code">(.*?)</code>', rendered, re.DOTALL)
            self.assertIsNotNone(code_match)
            self.assertNotIn('</span>\n<span class="dl', code_match.group(1))

    def test_chapters_naming_overview_no_zero_pronounced_pr_and_two_level_scope_filter(self) -> None:
        manifest = self._build_sample_manifest()
        plan = copy.deepcopy(self.sample_plan)
        # Even if an agent accidentally writes a raw filename in `area`, build_artifact strips extensions!
        plan["file_scopes"]["api/routes/webhooks.ts"] = {
            "surface": "Backend & API",
            "area": "api/routes/webhooks.ts",
        }
        validated = build_artifact.validate_and_normalize_plan(manifest, plan)
        rendered = build_artifact.build_html_artifact(
            manifest, validated, search_dirs=[REPO_ROOT / "examples"]
        )

        # 1. Overview has NO `0` badge
        self.assertNotIn('<span class="arc-ch-num">0</span>', rendered)

        # 2. Chapters are labeled `Chapter 1`, `Chapter 2` (NOT `PR 1`, `PR 2`)
        self.assertIn('<span class="arc-ch-num">Chapter 1</span>', rendered)
        self.assertIn('<span class="arc-ch-num">Chapter 2</span>', rendered)
        self.assertNotIn('<span class="arc-ch-num">PR 1</span>', rendered)
        self.assertIn("Start Chapter 1:", rendered)

        # 3. Pronounced Pull Request CTA in global sticky header (and NO duplicate PR button in sidebar)
        self.assertIn('class="app-topbar"', rendered)
        self.assertLess(rendered.index('class="app-topbar"'), rendered.index('class="canvas-wrap"'))
        self.assertIn('class="pr-cta-btn"', rendered)
        self.assertNotIn('class="pr-rail-pill"', rendered)
        self.assertIn("Open Pull Request", rendered)
        self.assertIn('class="hunk-pr-btn"', rendered)

        # 4. Pronounced 2-level Scope Filter in top bar with zero raw filenames
        self.assertIn('id="scope-filter-btn"', rendered)
        self.assertIn('id="scope-filter-popover"', rendered)
        self.assertIn('data-surface-label="Backend &amp; API"', rendered)
        self.assertIn('data-area-label="Idempotency Store"', rendered)
        # Raw filename `api/routes/webhooks.ts` was cleaned to `"Webhooks"` (no `.ts` in area labels!)
        area_labels = re.findall(r'data-area-label="([^"]+)"', rendered)
        self.assertGreaterEqual(len(area_labels), 4)
        for lbl in area_labels:
            self.assertNotIn(".ts", lbl)
            self.assertNotIn(".sql", lbl)
            self.assertNotIn("/", lbl)

    def test_top_bar_dark_theme_and_click_to_zoom(self) -> None:
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan)
        )
        rendered = build_artifact.build_html_artifact(
            manifest, validated, search_dirs=[REPO_ROOT / "examples"]
        )
        topbar = rendered.split('<header class="app-topbar">', 1)[1].split("</header>", 1)[0]
        # The ticket opens from the top bar, next to the PR button; other links stay in the overview.
        self.assertIn('class="ticket-cta-btn" href="https://linear.app/acme/issue/PAY-412"', topbar)
        self.assertLess(topbar.index("ticket-cta-btn"), topbar.index("pr-cta-btn"))
        overview = rendered.split('class="source-links"', 1)[1].split("</nav>", 1)[0]
        self.assertNotIn("PAY-412", overview)
        self.assertIn("Webhook dedup spec", overview)
        # No "All steps" or theme buttons: the guide is dark only.
        self.assertNotIn('id="mode-toggle"', rendered)
        self.assertNotIn('id="theme-toggle"', rendered)
        self.assertNotIn("unmaze-color-scheme", rendered)
        self.assertIn('<meta name="color-scheme" content="dark">', rendered)
        # Screenshots zoom when clicked; there is no separate Zoom button.
        self.assertNotIn('class="vis-zoom-btn"', rendered)
        self.assertIn('class="visual-stage" style="--vis-ar:', rendered)
        self.assertIn('role="button" tabindex="0" aria-label="Zoom', rendered)

    def test_overview_whole_task_screenshots_and_optional_this_pr_part(self) -> None:
        manifest = self._build_sample_manifest()

        # 1. Partial-PR case: Overview shows whole_task, screenshot, and What we built in this PR
        validated_partial = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan), search_dirs=[REPO_ROOT / "examples"]
        )
        rendered_partial = build_artifact.build_html_artifact(
            manifest, validated_partial, search_dirs=[REPO_ROOT / "examples"]
        )
        md_partial = build_artifact.build_markdown_summary(manifest, validated_partial)
        ov_section = rendered_partial.split('id="step-overview"', 1)[1].split("</section>", 1)[0]
        self.assertIn("Big Picture · Payments Admin Console", ov_section)
        self.assertIn('class="this-pr-block"', ov_section)
        self.assertIn("What we built in this PR", ov_section)
        # The PR-specific block now comes right after the whole-task sentence, BEFORE any screenshot.
        self.assertLess(ov_section.index('class="lead-text"'), ov_section.index('class="this-pr-block"'))
        self.assertLess(ov_section.index('class="this-pr-block"'), ov_section.index('class="visual-card"'))
        # Links row sits right under the title.
        self.assertLess(ov_section.index('class="source-links"'), ov_section.index('class="lead-text"'))
        self.assertIn("- **What we built in this PR:**", md_partial)

        # 2. Whole-task PR case: `this_pr_part` omitted -> block stays (footprint + ship facts), no partial-PR lead.
        full_task_plan = copy.deepcopy(self.sample_plan)
        full_task_plan["overview"].pop("this_pr_part", None)
        validated_full = build_artifact.validate_and_normalize_plan(
            manifest, full_task_plan, search_dirs=[REPO_ROOT / "examples"]
        )
        rendered_full = build_artifact.build_html_artifact(
            manifest, validated_full, search_dirs=[REPO_ROOT / "examples"]
        )
        md_full = build_artifact.build_markdown_summary(manifest, validated_full)
        self.assertNotIn('class="this-pr-lead"', rendered_full)
        self.assertIn("What this PR changes", rendered_full)
        self.assertIn('footprint-table', rendered_full)
        self.assertNotIn("What we built in this PR", md_full)

    def test_source_links_and_change_footprint(self) -> None:
        manifest = self._build_sample_manifest()

        # Links: declared ticket + spec, plus the Figma file a screenshot points at (added once).
        validated = build_artifact.validate_and_normalize_plan(manifest, copy.deepcopy(self.sample_plan))
        links = build_artifact.collect_overview_links(validated)
        self.assertEqual([lk["kind"] for lk in links], ["ticket", "spec", "design"])
        self.assertEqual(sum(1 for lk in links if "figma.com" in lk["url"]), 1)

        bad_link = copy.deepcopy(self.sample_plan)
        bad_link["overview"]["links"][0]["url"] = "javascript:alert(1)"
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_link:
            build_artifact.validate_and_normalize_plan(manifest, bad_link)
        self.assertIn("must be an absolute http(s) URL", str(ctx_link.exception))

        # Footprint: declared prefixes first (in plan order), then auto-detected units by size.
        rows = build_artifact.build_change_footprint(manifest, validated)
        self.assertEqual(
            [r["path"] for r in rows][:3], ["services/idempotency", "api/routes/webhooks.ts", "migrations"]
        )
        self.assertEqual(sum(len(r["files"]) for r in rows), len(manifest["files"]))
        self.assertIn("(repo root)", [r["path"] for r in rows])
        self.assertEqual(build_artifact.detect_deployable_unit("apps/analytics/src/api/v1/x.py"), "apps/analytics")
        self.assertEqual(build_artifact.detect_deployable_unit("docs/plan.md"), "docs")
        self.assertEqual(build_artifact.detect_deployable_unit("README.md"), "(repo root)")

        ghost = copy.deepcopy(self.sample_plan)
        ghost["overview"]["footprint"].append({"path": "apps/nowhere", "change": "Nothing."})
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_ghost:
            build_artifact.validate_and_normalize_plan(manifest, ghost)
        self.assertIn("matches zero changed files", str(ctx_ghost.exception))

    def test_overview_screenshot_cap_gallery_and_before_after_pair(self) -> None:
        manifest = self._build_sample_manifest()
        shot = copy.deepcopy(self.sample_plan["overview"]["visuals"][0])
        shot.pop("figma_url", None)

        # Overview: up to MAX_OVERVIEW_VISUALS (8) allowed; more than 8 is rejected.
        crowded = copy.deepcopy(self.sample_plan)
        crowded["overview"]["visuals"] = [copy.deepcopy(shot) for _ in range(build_artifact.MAX_OVERVIEW_VISUALS + 1)]
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_cap:
            build_artifact.validate_and_normalize_plan(manifest, crowded)
        self.assertIn("Overview Focus Check FAILED", str(ctx_cap.exception))

        # Overview visuals may link to a step via `step_id`, and unknown step IDs fail validation.
        bad_step_ref = copy.deepcopy(self.sample_plan)
        bad_step_ref["overview"]["visuals"][0]["step_id"] = "step-999"
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_ref:
            build_artifact.validate_and_normalize_plan(manifest, bad_step_ref)
        self.assertIn("references unknown step `step-999`", str(ctx_ref.exception))

        # 3 screenshots in one step -> gallery with 3 labeled tabs, carousel semantics, and only slide 1 shown.
        gallery_plan = copy.deepcopy(self.sample_plan)
        gallery_plan["steps"][3]["visuals"] = [
            {**copy.deepcopy(shot), "label": f"View {i}"} for i in range(1, 4)
        ]
        validated = build_artifact.validate_and_normalize_plan(
            manifest, gallery_plan, search_dirs=[REPO_ROOT / "examples"]
        )
        rendered = build_artifact.build_html_artifact(manifest, validated, search_dirs=[REPO_ROOT / "examples"])
        step4 = rendered.split('id="step-4"', 1)[1].split("</section>\n\n<section", 1)[0]
        self.assertIn('class="vis-gallery"', step4)
        self.assertIn('aria-roledescription="carousel"', step4)
        self.assertIn('class="vis-gallery-track"', step4)
        self.assertEqual(step4.count('class="vis-gallery-tab"'), 3)
        self.assertEqual(step4.count('aria-roledescription="slide"'), 3)
        self.assertEqual(step4.count('data-slide-index="1" hidden'), 1)
        self.assertNotIn('data-slide-index="0" hidden', step4)
        self.assertEqual(step4.count('aria-current="true"'), 1)
        self.assertEqual(step4.count('aria-current="false"'), 2)
        self.assertIn("View 2", step4)
        self.assertIn('<span class="vis-gallery-count">1 / 3</span>', step4)
        self.assertIn('class="visually-hidden vis-gallery-status" role="status" aria-live="polite"', step4)
        self.assertNotIn("\x00", rendered)

        # 2 screenshots inside a step -> plain stack, no gallery.
        pair_plan = copy.deepcopy(self.sample_plan)
        pair_plan["steps"][3]["visuals"] = [copy.deepcopy(shot), copy.deepcopy(shot)]
        validated_two = build_artifact.validate_and_normalize_plan(manifest, pair_plan)
        rendered_two = build_artifact.build_html_artifact(manifest, validated_two, search_dirs=[REPO_ROOT / "examples"])
        step4_two = rendered_two.split('id="step-4"', 1)[1].split("</section>\n\n<section", 1)[0]
        self.assertNotIn('class="vis-gallery"', step4_two)
        self.assertEqual(step4_two.count('<figure class="visual-card">'), 2)

        # before/after roles in a step -> side-by-side pair that never joins a step gallery.
        compare_plan = copy.deepcopy(self.sample_plan)
        compare_plan["steps"][3]["visuals"] = [
            {**copy.deepcopy(shot), "role": "before"},
            {**copy.deepcopy(shot), "role": "after"},
            copy.deepcopy(shot),
            copy.deepcopy(shot),
        ]
        validated_cmp = build_artifact.validate_and_normalize_plan(manifest, compare_plan)
        rendered_cmp = build_artifact.build_html_artifact(manifest, validated_cmp, search_dirs=[REPO_ROOT / "examples"])
        step4_cmp = rendered_cmp.split('id="step-4"', 1)[1].split("</section>\n\n<section", 1)[0]
        self.assertIn('class="vis-compare"', step4_cmp)
        self.assertIn('vis-compare-card', step4_cmp)
        self.assertIn('data-compare-mode="slider"', step4_cmp)
        self.assertIn('class="vis-cmp-range"', step4_cmp)
        self.assertIn('data-set-mode="split"', step4_cmp)
        self.assertIn('class="vis-cmp-zoom"', step4_cmp)
        self.assertIn('vis-role-before', step4_cmp)
        self.assertIn('vis-role-after', step4_cmp)
        self.assertEqual(step4_cmp.count('<img '), 4, "2 images in combined compare card + 2 standalone (no duplicates)")
        self.assertNotIn('class="vis-gallery"', step4_cmp)

        bad_role = copy.deepcopy(self.sample_plan)
        bad_role["steps"][3]["visuals"][0]["role"] = "sideways"
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_role:
            build_artifact.validate_and_normalize_plan(manifest, bad_role)
        self.assertIn(".role` must be one of", str(ctx_role.exception))

    def test_overview_visual_tour_promotes_step_visuals_and_deduplicates(self) -> None:
        # 1. Free-shipping example: Overview has 1 shot + Step 2 has bulky shot + Step 4 has before/after pair -> 3-slide tour!
        fs_dir = REPO_ROOT / "examples" / "free-shipping"
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "fs"
            res = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "parse_diff.py"),
                    "--patch", str(fs_dir / "free-shipping.patch"),
                    "--context-dir", str(fs_dir / "context"),
                    "--no-github-activity",
                    "--out-dir", str(out_dir),
                ],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            fs_manifest = json.loads((out_dir / "diff-manifest.json").read_text(encoding="utf-8"))
        fs_plan = json.loads((fs_dir / "plan.json").read_text(encoding="utf-8"))
        validated_fs = build_artifact.validate_and_normalize_plan(fs_manifest, fs_plan, search_dirs=[fs_dir])
        rendered_fs = build_artifact.build_html_artifact(fs_manifest, validated_fs, search_dirs=[fs_dir])
        ov_fs = rendered_fs.split('id="step-overview"', 1)[1].split('id="step-1"', 1)[0]
        self.assertIn("Visual tour of changes", ov_fs)
        self.assertIn('id="gal-overview"', ov_fs)
        self.assertEqual(ov_fs.count('class="vis-gallery-tab"'), 3)
        self.assertEqual(ov_fs.count('aria-roledescription="slide"'), 3)
        self.assertIn('class="vis-compare-slide"', ov_fs)
        self.assertIn('class="vis-thumb-pair"', ov_fs)
        self.assertIn('data-goto-step="step-2"', ov_fs)
        self.assertIn('data-goto-step="step-4"', ov_fs)
        self.assertIn("See Step 2 →", ov_fs)
        self.assertIn("See Step 4 →", ov_fs)

        # 2. Sample payments plan: Overview and Step 4 share the same image -> deduplicated to 1 card (no carousel).
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan), search_dirs=[REPO_ROOT / "examples"]
        )
        rendered = build_artifact.build_html_artifact(manifest, validated, search_dirs=[REPO_ROOT / "examples"])
        ov_pay = rendered.split('id="step-overview"', 1)[1].split('id="step-1"', 1)[0]
        self.assertNotIn('id="gal-overview"', ov_pay)
        self.assertEqual(ov_pay.count('<figure class="visual-card">'), 1)

    def test_overview_outline_steps_appendix_and_expandable_footprint(self) -> None:
        # 1. Chapters with missing summaries (Hono example) still show every step title instead of bare "2 steps".
        hono_dir = REPO_ROOT / "examples" / "hono-compose-handlers"
        hono_manifest = json.loads((hono_dir / "diff-manifest.json").read_text(encoding="utf-8"))
        hono_plan = json.loads((hono_dir / "plan.json").read_text(encoding="utf-8"))
        validated_hono = build_artifact.validate_and_normalize_plan(hono_manifest, hono_plan)
        rendered_hono = build_artifact.build_html_artifact(hono_manifest, validated_hono)
        ov_hono = rendered_hono.split('id="step-overview"', 1)[1].split('id="step-1"', 1)[0]
        self.assertIn("What's in this review", ov_hono)
        self.assertNotIn("<td>2 steps</td>", ov_hono)
        self.assertEqual(ov_hono.count('class="ov-step-chip"'), 4)
        self.assertIn("Unpack handler parts and scope", ov_hono)
        self.assertIn("Package export map entries", ov_hono)
        self.assertIn('data-route="overview"', rendered_hono)
        self.assertIn('data-route="step-1"', rendered_hono)
        self.assertIn('data-route="appendix"', rendered_hono)

        # 2. Flat review without chapters still shows every step on Overview.
        manifest = self._build_sample_manifest()
        flat_plan = copy.deepcopy(self.sample_plan)
        flat_plan.pop("chapters", None)
        validated_flat = build_artifact.validate_and_normalize_plan(manifest, flat_plan)
        rendered_flat = build_artifact.build_html_artifact(manifest, validated_flat, search_dirs=[REPO_ROOT / "examples"])
        ov_flat = rendered_flat.split('id="step-overview"', 1)[1].split('id="step-1"', 1)[0]
        self.assertIn("What's in this review", ov_flat)
        self.assertIn("Step 1 · Lock table and TypeScript types →", ov_flat)
        self.assertIn("Barrel exports &amp; lockfile", ov_flat)

        # 3. Footprint with > 8 rows renders remaining parts inside an expandable <details> disclosure.
        many_rows = [
            {"path": f"pkg-{i}", "label": f"Part {i}", "change": f"Updates part {i}.",
             "entry_points": [], "files": [f"pkg-{i}/index.ts"], "additions": 10, "deletions": 2}
            for i in range(1, 11)
        ]
        fp_html = build_artifact.render_footprint_html(many_rows, {})
        self.assertIn('class="fp-more-details"', fp_html)
        self.assertIn("Show 2 more parts (2 files)", fp_html)
        self.assertIn("Part 9", fp_html)
        self.assertIn("Part 10", fp_html)

    def test_board_and_summary_link_back_to_unmaze(self) -> None:
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan), search_dirs=[REPO_ROOT / "examples"]
        )
        guide_url = "https://t10ko.github.io/unmaze/?ref=guide"
        install_url = "https://t10ko.github.io/unmaze/?ref=guide-install&install=1"
        md_url = "https://t10ko.github.io/unmaze/?ref=md-summary"
        blurb_url = "https://t10ko.github.io/unmaze/?ref=pr-blurb"
        html_out = build_artifact.build_html_artifact(manifest, validated)
        self.assertIn(
            f'<a class="arc-brand" href="{guide_url}" target="_blank" rel="noopener noreferrer"', html_out,
            "the top-bar name opens the project",
        )
        self.assertRegex(
            html_out,
            r'(?s)<footer class="foot-hint">.*<p class="foot-credit">Made with <a href="'
            + re.escape(guide_url) + r'" target="_blank" rel="noopener noreferrer">unmaze</a>, .*'
            + r'<a href="' + re.escape(install_url)
            + r'" target="_blank" rel="noopener noreferrer">Install for Claude Code →</a></p>\s*</footer>',
        )

        activity = json.loads((REPO_ROOT / "examples" / "sample-activity.json").read_text(encoding="utf-8"))
        cfg = github_panel.build_github_config(manifest["meta"], activity)
        for md in (build_artifact.build_markdown_summary(manifest, validated),
                   build_artifact.build_markdown_summary(manifest, validated, cfg)):
            tail = md.rstrip("\n").split("\n")[-4:]
            self.assertEqual(tail[:3], ["", "---", ""], "a blank line keeps the divider from turning text into a heading")
            self.assertTrue(tail[3].startswith(f"<sub>Made with [unmaze]({md_url}), "), tail[3])

        from unmaze.markdown import build_pr_share_blurb
        blurb = build_pr_share_blurb(
            manifest,
            validated,
            "https://claude.ai/code/artifact/demo-123",
            e2e={"counts": {"passed": 5, "total": 5}},
        )
        self.assertIn("### Guided code review", blurb)
        self.assertIn("[Open the interactive review guide →](https://claude.ai/code/artifact/demo-123)", blurb)
        self.assertIn("**Reading order:**", blurb)
        self.assertIn("1. **", blurb)
        self.assertIn("5/5 checks passed", blurb)
        self.assertIn(f"Made with [unmaze]({blurb_url})", blurb)
        self.assertNotIn("[[", blurb)

    def test_board_signature_themes_logo_and_persistence(self) -> None:
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan), search_dirs=[REPO_ROOT / "examples"]
        )
        html_out = build_artifact.build_html_artifact(manifest, validated)
        self.assertIn('<html lang="en" data-theme="obsidian">', html_out)
        self.assertIn('rel="icon" type="image/svg+xml"', html_out)
        self.assertIn('class="arc-brand-mark"', html_out)
        for choice in ("obsidian", "carbon", "paper"):
            self.assertIn(f'data-theme-choice="{choice}"', html_out)
            self.assertIn(f'html[data-theme="{choice}"]', html_out)
        self.assertIn('localStorage.getItem("unmaze-theme")', html_out)
        self.assertIn('localStorage.setItem(THEME_KEY, theme)', html_out)
        self.assertIn('window.addEventListener("storage"', html_out)
        self.assertNotIn("#58a6ff", html_out)
        self.assertNotIn("#0b0f16", html_out)
