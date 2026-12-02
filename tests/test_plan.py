"""Plan regression tests."""

from __future__ import annotations

import copy
import hashlib
import re

from tests.support import ReviewFixture, REPO_ROOT

import build_artifact
import parse_diff


class PlanTests(ReviewFixture):
    def test_mandatory_red_marked_visual_grounding_gates(self) -> None:
        manifest = self._build_sample_manifest()

        # 1. Zero visuals and no justification -> MUST fail!
        no_vis_plan = copy.deepcopy(self.sample_plan)
        no_vis_plan["overview"].pop("visuals", None)
        for st in no_vis_plan["steps"]:
            st.pop("visuals", None)
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_none:
            build_artifact.validate_and_normalize_plan(manifest, no_vis_plan)
        self.assertIn("Visual Grounding Check FAILED", str(ctx_none.exception))

        # 2. Screenshot attached WITHOUT red marks (`annotations: []`) -> MUST fail!
        raw_shot_plan = copy.deepcopy(self.sample_plan)
        raw_shot_plan["steps"][3]["visuals"][0]["annotations"] = []
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_unmarked:
            build_artifact.validate_and_normalize_plan(manifest, raw_shot_plan)
        self.assertIn("zero red marks", str(ctx_unmarked.exception))

        # 3. Missing screenshot file on disk when search_dirs is enforced -> MUST fail!
        ghost_plan = copy.deepcopy(self.sample_plan)
        ghost_plan["steps"][3]["visuals"][0]["src"] = "does-not-exist-anywhere.png"
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_ghost:
            build_artifact.validate_and_normalize_plan(
                manifest, ghost_plan, search_dirs=[REPO_ROOT / "examples"]
            )
        self.assertIn("was not found on disk", str(ctx_ghost.exception))

        # 4. Headless CLI/SDK escape hatch (`no_visuals_justification`) -> succeeds cleanly and drops visual cards!
        headless_plan = copy.deepcopy(no_vis_plan)
        headless_plan["no_visuals_justification"] = (
            "Checked all callers of `webhooks.ts`; this repo is a headless CLI with zero UI consumers."
        )
        validated = build_artifact.validate_and_normalize_plan(manifest, headless_plan)
        html_out = build_artifact.build_html_artifact(manifest, validated)
        self.assertNotIn('<figure class="visual-card">', html_out)
        self.assertNotIn("headless CLI with zero UI consumers", html_out)

    def test_inline_code_notes_and_note_quality_checks(self) -> None:
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan)
        )
        rendered = build_artifact.build_html_artifact(
            manifest, validated, search_dirs=[REPO_ROOT / "examples"]
        )
        step2 = rendered.split('id="step-2"', 1)[1].split("</section>", 1)[0]

        # Notes sit inside the diff, right above the first line they explain; no side panel, no pill strip.
        self.assertNotIn('class="hl-side-rail"', rendered)
        self.assertNotIn('class="dl-hl-pill"', rendered)
        self.assertNotIn('class="hl-chip-strip"', rendered)
        self.assertEqual(step2.count('class="hl-note"'), 4)
        first_note = step2.index('class="hl-note"')
        uid = re.search(r'data-hl-trigger="([^"]+)"', step2[first_note:]).group(1)
        first_row = step2.rfind('<span class="dl ', 0, step2.index(f'data-hl-id="{uid}"'))
        self.assertLess(first_note, first_row)
        self.assertNotIn('<span class="dl ', step2[first_note:first_row])
        self.assertIn('<strong class="hl-note-title">Expiry uses this server&#x27;s clock</strong>', step2)
        self.assertIn('<span class="hl-num" aria-hidden="true">4</span>', step2)
        # A note shows its number and title; the explanation opens when the title is clicked.
        self.assertIn('class="hl-note-head" aria-expanded="false"', step2)
        self.assertEqual(step2.count('class="hl-note-text" id="hl-body-'), 4)
        # Each card with notes gets a "Hide notes" toggle.
        self.assertIn('data-hide-label="Hide 4 notes" data-show-label="Show 4 notes"', step2)
        md_out = build_artifact.build_markdown_summary(manifest, validated)
        self.assertIn("- **Note on L16-25 — Claim it, or take over a dead claim:**", md_out)

        # No per-file cap: notes follow the code, one idea each.
        many = copy.deepcopy(self.sample_plan)
        many["steps"][1]["diff_highlights"] = [
            {
                "hunk_id": "H007",
                "lines": str(ln),
                "title": f"Line {ln}",
                "explanation": "Explains one line of the claim query so a reviewer knows exactly why it is there and what breaks without it.",
            }
            for ln in range(16, 23)
        ]
        build_artifact.validate_and_normalize_plan(manifest, many)

        def note_errors(**overrides: str) -> str:
            plan = copy.deepcopy(self.sample_plan)
            plan["steps"][1]["diff_highlights"][1].update(overrides)
            with self.assertRaises(build_artifact.PlanValidationError) as ctx:
                build_artifact.validate_and_normalize_plan(manifest, plan)
            return str(ctx.exception)

        # Too thin: restating the code in a few words says nothing.
        self.assertIn("says too little", note_errors(explanation="Merges the rows and logs it."))
        # Too many sentences, or too long: the block holds more than one idea.
        self.assertIn(
            "has 3 sentences",
            note_errors(explanation="It inserts a claim row. It may take over an expired one. Then it returns the status column so we know."),
        )
        self.assertIn("runs ", note_errors(explanation=" ".join(["word"] * 61) + "."))
        # One idea per note: a block longer than 40 lines must be split.
        self.assertIn("spans 41 lines", note_errors(lines="1-41"))
        # Backticked code with dots doesn't count as extra sentences.
        plan_ok = copy.deepcopy(self.sample_plan)
        plan_ok["steps"][1]["diff_highlights"][1]["explanation"] = (
            "Calls `this.db.query()` once with `ON CONFLICT ... DO UPDATE`, so the claim and the takeover of an expired claim happen in one round trip."
        )
        build_artifact.validate_and_normalize_plan(manifest, plan_ok)

        # Overlapping notes on the same lines are still rejected.
        overlap_plan = copy.deepcopy(self.sample_plan)
        overlap_plan["steps"][1]["diff_highlights"][2]["lines"] = "24-29"
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_ov:
            build_artifact.validate_and_normalize_plan(manifest, overlap_plan)
        self.assertIn("overlaps already-highlighted", str(ctx_ov.exception))

    def test_ship_facts_are_required_and_none_answers_collapse(self) -> None:
        manifest = self._build_sample_manifest()

        missing = copy.deepcopy(self.sample_plan)
        missing["overview"].pop("ship_facts")
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_missing:
            build_artifact.validate_and_normalize_plan(manifest, missing)
        self.assertIn("Ship Facts Check FAILED", str(ctx_missing.exception))

        partial = copy.deepcopy(self.sample_plan)
        partial["overview"]["ship_facts"].pop("deploy_order")
        partial["overview"]["ship_facts"]["coffee"] = "none"
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_partial:
            build_artifact.validate_and_normalize_plan(manifest, partial)
        self.assertIn("`deploy_order`", str(ctx_partial.exception))
        self.assertIn("`overview.ship_facts.coffee` is not a known ship fact", str(ctx_partial.exception))

        plan = copy.deepcopy(self.sample_plan)
        plan["overview"]["ship_facts"]["feature_flags"] = "Unknown"
        validated = build_artifact.validate_and_normalize_plan(manifest, plan)
        rendered = build_artifact.build_html_artifact(manifest, validated, search_dirs=[REPO_ROOT / "examples"])
        md_out = build_artifact.build_markdown_summary(manifest, validated)
        ship = rendered.split('<h3 class="block-heading">Ship facts</h3>', 1)[1].split("</div>", 1)[0]
        # Answers that matter are listed first, one row each; "none" answers collapse into one muted line.
        self.assertEqual(ship.count('class="ship-item is-present"'), 3)
        self.assertEqual(ship.count('class="ship-item is-unknown"'), 1)
        self.assertIn('<p class="ship-none">', ship)
        self.assertIn("Data backfills or one-off scripts · Config, env vars or secrets", ship)
        self.assertLess(ship.index("is-present"), ship.index("is-unknown"))
        self.assertIn("- **Schema migrations:** Adds the", md_out)
        self.assertIn("- **Feature flags:** not checked yet", md_out)
        self.assertIn("- **None:** Data backfills or one-off scripts", md_out)

    def test_step_budget_rejects_over_split_reviews_with_concrete_hints(self) -> None:
        manifest = self._build_sample_manifest()
        budget, prod_lines = build_artifact.compute_step_budget(manifest)
        self.assertEqual(budget, build_artifact.STEP_BUDGET_MIN)
        self.assertLess(prod_lines, 150)
        # Tests and lockfiles don't count toward the budget.
        self.assertEqual(build_artifact.hunk_review_kind({"file_path": "a/b.test.ts", "category_hint": "test"}), "test")
        self.assertEqual(build_artifact.hunk_review_kind({"file_path": "docs/plan.md", "category_hint": "core"}), "docs")
        self.assertEqual(build_artifact.hunk_review_kind({"file_path": "docs/decisions.tsv", "category_hint": "core"}), "docs")
        self.assertEqual(build_artifact.hunk_review_kind({"file_path": "src/app.ts", "category_hint": "core"}), "code")

        # Split the sample into 6 steps (one over the budget of 5) -> rejected with merge hints.
        over = copy.deepcopy(self.sample_plan)
        step2 = next(st for st in over["steps"] if st["id"] == "step-2")
        step2["hunk_ids"] = ["H007:1-20"]
        extra = {
            "id": "step-2b",
            "layer": "core",
            "title": "Rest of the claim check",
            "explanation": "The rest of the claim check.",
            "hunk_ids": ["H007:21-34,52"],
        }
        step2.pop("diff_highlights", None)
        over["steps"].insert(2, extra)
        over["chapters"][0]["step_ids"].append("step-2b")
        with self.assertRaises(build_artifact.PlanValidationError) as ctx:
            build_artifact.validate_and_normalize_plan(manifest, over)
        msg = str(ctx.exception)
        self.assertIn("Step Budget Check FAILED — 6 steps", msg)
        self.assertIn("(budget: 5;", msg)
        self.assertIn("tests-only steps: step-5", msg)

        # A big PR gets a bigger budget, capped at 12.
        big = {"hunks": [{"file_path": "src/x.ts", "category_hint": "core", "additions": 5000, "deletions": 0}]}
        self.assertEqual(build_artifact.compute_step_budget(big)[0], build_artifact.STEP_BUDGET_MAX)
        mid = {"hunks": [{"file_path": "src/x.ts", "category_hint": "core", "additions": 600, "deletions": 0}]}
        self.assertEqual(build_artifact.compute_step_budget(mid)[0], 7)

    def test_docs_hint_appendix_label_and_spacing(self) -> None:
        self.assertEqual(parse_diff.classify_file_hint("docs/analytics/plan.md"), "docs")
        self.assertEqual(parse_diff.classify_file_hint("docs/decisions.tsv"), "docs")
        self.assertEqual(parse_diff.classify_file_hint("README.md"), "docs")
        self.assertEqual(parse_diff.classify_file_hint("src/routes/users.ts"), "wiring")

        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(manifest, copy.deepcopy(self.sample_plan))
        rendered = build_artifact.build_html_artifact(manifest, validated, search_dirs=[REPO_ROOT / "examples"])
        md_out = build_artifact.build_markdown_summary(manifest, validated)
        self.assertIn('<span class="arc-tab-label">Appendix (', rendered)
        self.assertIn("Appendix · Docs, Records &amp; Boilerplate", rendered)
        self.assertNotIn(">Boilerplate (", rendered)
        self.assertIn("## Appendix: docs, records & boilerplate", md_out)
        # Readable line length and spacing for prose blocks.
        self.assertRegex(rendered, r"\.anchored-list \{[^}]*max-width: 64ch;[^}]*gap: 0\.75rem;")
        self.assertRegex(rendered, r"\.lead-text \{[^}]*max-width: 62ch;")

    def test_diagram_decision_worth_it_and_grounding_gates(self) -> None:
        manifest = self._build_sample_manifest()

        # 1. Several code parts changed -> the plan must decide: draw it, or say why not.
        undecided = copy.deepcopy(self.sample_plan)
        undecided["overview"].pop("diagram")
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_dec:
            build_artifact.validate_and_normalize_plan(manifest, undecided)
        self.assertIn("Diagram Decision Check FAILED", str(ctx_dec.exception))
        undecided["overview"]["no_diagram_reason"] = "Each part changes on its own; no calls between them changed."
        validated = build_artifact.validate_and_normalize_plan(manifest, undecided)
        rendered = build_artifact.build_html_artifact(manifest, validated, search_dirs=[REPO_ROOT / "examples"])
        self.assertNotIn('class="this-pr-section dg-block"', rendered)
        self.assertNotIn("no calls between them changed", rendered)

        # 2. Not worth a picture: too few parts and changed calls -> rejected.
        tiny = copy.deepcopy(self.sample_plan)
        tiny["overview"]["diagram"] = {
            "nodes": [
                {"id": "route", "label": "Webhook route", "status": "changed"},
                {"id": "store", "label": "Idempotency store", "status": "new"},
            ],
            "edges": [
                {"from": "route", "to": "store", "status": "new", "label": "claimOrSkip()", "evidence": "api/routes/webhooks.ts:24"}
            ],
        }
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_tiny:
            build_artifact.validate_and_normalize_plan(manifest, tiny)
        self.assertIn("Diagram Worth-It Check FAILED", str(ctx_tiny.exception))
        # ...unless the one new link is asynchronous (job, queue, event, webhook).
        tiny["overview"]["diagram"]["edges"][0]["async"] = True
        build_artifact.validate_and_normalize_plan(manifest, tiny)

        # 3. Every new/changed/removed call must point at a changed file.
        ungrounded = copy.deepcopy(self.sample_plan)
        ungrounded["overview"]["diagram"]["edges"][1].pop("evidence")
        ungrounded["overview"]["diagram"]["edges"][2]["evidence"] = "somewhere/else.ts:3"
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_ev:
            build_artifact.validate_and_normalize_plan(manifest, ungrounded)
        self.assertIn("has no `evidence`", str(ctx_ev.exception))
        self.assertIn("is not a file this PR changes", str(ctx_ev.exception))

        # 4. Crowded pictures are rejected (max 6 parts).
        crowded = copy.deepcopy(self.sample_plan)
        crowded["overview"]["diagram"]["nodes"] += [
            {"id": f"x{i}", "label": f"Extra {i}", "status": "unchanged"} for i in range(2)
        ]
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_big:
            build_artifact.validate_and_normalize_plan(manifest, crowded)
        self.assertIn("Diagram Size Check FAILED", str(ctx_big.exception))

    def test_diagram_renders_as_diff_or_plain_with_grounded_calls(self) -> None:
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(manifest, copy.deepcopy(self.sample_plan))
        rendered = build_artifact.build_html_artifact(manifest, validated, search_dirs=[REPO_ROOT / "examples"])
        md_out = build_artifact.build_markdown_summary(manifest, validated)
        ov = rendered.split('id="step-overview"', 1)[1].split("</section>", 1)[0]

        # Diff mode: existing parts are gray, new green, changed amber; legend shows only what's used.
        self.assertEqual(validated["overview"]["_diagram"]["mode"], "diff")
        self.assertIn("How the parts connect", ov)
        self.assertLess(ov.index("footprint-table"), ov.index("How the parts connect"))
        self.assertLess(ov.index("How the parts connect"), ov.index("Ship facts"))
        self.assertIn('class="dg-node dg-node-changed"', ov)
        self.assertIn('class="dg-node dg-node-new"', ov)
        self.assertIn('class="dg-node dg-node-unchanged"', ov)
        self.assertIn('dg-key-new', ov)
        self.assertNotIn('dg-key-removed', ov)
        # Each drawn call is listed with a link to the exact changed line.
        store_sha = hashlib.sha256(b"api/routes/webhooks.ts").hexdigest()
        self.assertIn(f"https://github.com/acme/payments/pull/142/files#diff-{store_sha}R24", ov)
        self.assertIn('role="img"', ov)
        # GitHub-renderable Mermaid in the Markdown summary.
        self.assertIn("```mermaid", md_out)
        self.assertIn('route -->|"new: claimOrSkip()"| store', md_out)
        self.assertIn("class store,table new", md_out)

        # Removed calls are red, dashed and struck through.
        removed = copy.deepcopy(self.sample_plan)
        removed["overview"]["diagram"]["edges"].append(
            {"from": "providers", "to": "dispatcher", "status": "removed", "label": "direct dispatch", "evidence": "api/routes/webhooks.ts:30"}
        )
        v_removed = build_artifact.validate_and_normalize_plan(manifest, removed)
        r_removed = build_artifact.build_html_artifact(manifest, v_removed, search_dirs=[REPO_ROOT / "examples"])
        self.assertIn('class="dg-edge dg-edge-removed"', r_removed)
        self.assertIn('class="dg-call-label is-removed"', r_removed)
        self.assertIn("dg-key-removed", r_removed)

        # All parts new -> plain diagram: no change colors, no legend, no status badges.
        plain = copy.deepcopy(self.sample_plan)
        for node in plain["overview"]["diagram"]["nodes"]:
            node["status"] = "new"
        for edge in plain["overview"]["diagram"]["edges"]:
            edge["status"] = "new"
            edge.setdefault("evidence", "api/routes/webhooks.ts:17")
        v_plain = build_artifact.validate_and_normalize_plan(manifest, plain)
        self.assertEqual(v_plain["overview"]["_diagram"]["mode"], "plain")
        r_plain = build_artifact.build_html_artifact(manifest, v_plain, search_dirs=[REPO_ROOT / "examples"])
        ov_plain = r_plain.split('id="step-overview"', 1)[1].split("</section>", 1)[0]
        self.assertIn('class="dg-node dg-node-plain"', ov_plain)
        self.assertNotIn("dg-node-new", ov_plain)
        self.assertNotIn('class="dg-legend"', ov_plain)
        self.assertNotIn("dg-badge-new", ov_plain)

    def test_diagram_layout_never_overlaps_boxes_or_crosses_them(self) -> None:
        diagram = {
            "mode": "diff",
            "nodes": [
                {"id": "tab", "label": "Report tab", "note": "not built yet", "status": "planned"},
                {"id": "api", "label": "analytics", "note": "+ 2 report routes", "status": "changed"},
                {"id": "a", "label": "issues", "note": "+ issue-rows route", "status": "changed"},
                {"id": "b", "label": "entities", "note": "+ rule-counts route", "status": "changed"},
                {"id": "c", "label": "integrations", "note": "unchanged", "status": "unchanged"},
                {"id": "db", "label": "metrics table", "note": "daily counts", "status": "unchanged"},
            ],
            "edges": [
                {"from": "tab", "to": "api", "status": "planned", "label": "GET"},
                {"from": "api", "to": "a", "status": "new", "label": "GET"},
                {"from": "api", "to": "b", "status": "new", "label": "POST"},
                {"from": "api", "to": "c", "status": "new", "label": "GET"},
                {"from": "b", "to": "db", "status": "new", "label": "SELECT"},
                {"from": "tab", "to": "db", "status": "removed", "label": "old direct read"},
                {"from": "db", "to": "api", "status": "unchanged", "label": "back edge"},
            ],
        }
        lay = build_artifact.layout_diagram(diagram)
        rects = lay["pos"]
        ids = list(rects)
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                ax, ay, aw, ah = rects[ids[i]]
                bx, by, bw, bh = rects[ids[j]]
                self.assertFalse(ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah, (ids[i], ids[j]))
        for item in lay["paths"]:
            edge = item["edge"]
            pts = [tuple(map(float, m)) for m in re.findall(r"([\d.]+) ([\d.]+)", item["d"])]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                for nid, (rx, ry, rw, rh) in rects.items():
                    if nid in (edge["from"], edge["to"]):
                        continue
                    lo_x, hi_x = sorted((x1, x2))
                    lo_y, hi_y = sorted((y1, y2))
                    crosses = lo_x < rx + rw and hi_x > rx and lo_y < ry + rh and hi_y > ry
                    self.assertFalse(crosses, f"{edge['from']}->{edge['to']} crosses {nid}")
            self.assertTrue(all(0 <= x <= lay["width"] and 0 <= y <= lay["height"] for x, y in pts))
