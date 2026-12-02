"""Diff regression tests."""

from __future__ import annotations

import copy
import hashlib
import re

from tests.support import ReviewFixture, REPO_ROOT

import board_registry
import build_artifact
import parse_diff


class DiffTests(ReviewFixture):
    def test_parse_sample_patch_and_github_deep_links(self) -> None:
        manifest = self._build_sample_manifest()
        self.assertEqual(len(manifest["files"]), 8)
        self.assertEqual(len(manifest["hunks"]), 8)
        h2 = manifest["hunks"][1]
        expected_sha = hashlib.sha256(b"api/routes/webhooks.ts").hexdigest()
        self.assertEqual(
            h2["deep_link"],
            f"https://github.com/acme/payments/pull/142/files#diff-{expected_sha}R12",
        )
        # Contiguous post-hunk context starts right at line 38 (no skipped lines)
        self.assertEqual(h2["context_after"][0]["new_line"], 38)

    def test_sub_hunk_slicing_and_cumulative_timeline_evolution(self) -> None:
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan)
        )
        self.assertEqual(len(validated["steps"]), 5)
        self.assertEqual(len(validated["chapters"]), 2)

        # Inspect cumulative evolution of `services/idempotency/store.ts` across Step 2 -> Step 3
        store_file = next(f for f in manifest["files"] if f["path"] == "services/idempotency/store.ts")
        store_hunk = next(h for h in manifest["hunks"] if h["id"] == "H007")
        tokens = build_artifact.build_file_timeline_tokens(
            store_file, [store_hunk], validated["_row_step_order"]
        )

        # At Step 2 (`H007:1-34,52`), `markCompleted` and `releaseClaim` do NOT exist in the file yet!
        step2_slice = validated["steps"][1]["_slices"][0]
        rows_at_step2 = build_artifact.evaluate_file_at_step(
            tokens,
            has_full_file=True,
            step_order=2,
            active_keys={(store_hunk["id"], r) for r in step2_slice["row_indices"]},
        )
        step2_text = "\n".join(r["content"] for r in rows_at_step2)
        self.assertEqual(len(rows_at_step2), 35)  # lines 1..34 + closing `}` on line 52!
        self.assertIn("async claimOrSkip", step2_text)
        self.assertNotIn("markCompleted", step2_text)
        self.assertNotIn("releaseClaim", step2_text)

        # At Step 3 (`H007:35-51`), `claimOrSkip` is already merged (`ctx`), and `markCompleted` is active (`add`)!
        step3_slice = validated["steps"][2]["_slices"][0]
        rows_at_step3 = build_artifact.evaluate_file_at_step(
            tokens,
            has_full_file=True,
            step_order=3,
            active_keys={(store_hunk["id"], r) for r in step3_slice["row_indices"]},
        )
        self.assertEqual(len(rows_at_step3), 52)  # full 52-line final file!
        claim_row = next(r for r in rows_at_step3 if "async claimOrSkip" in r["content"])
        mark_row = next(r for r in rows_at_step3 if "async markCompleted" in r["content"])
        self.assertEqual(claim_row["kind"], "ctx")
        self.assertFalse(claim_row["active"])
        self.assertEqual(mark_row["kind"], "add")
        self.assertTrue(mark_row["active"])

    def test_coverage_validator_catches_unclaimed_single_sliced_line_and_overlaps(self) -> None:
        manifest = self._build_sample_manifest()

        # Omit line 35 of H007 (`H007:36-51` instead of `H007:35-51`) -> MUST fail!
        gap_plan = copy.deepcopy(self.sample_plan)
        gap_plan["steps"][2]["hunk_ids"] = ["H007:36-51"]
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_gap:
            build_artifact.validate_and_normalize_plan(manifest, gap_plan)
        self.assertIn("H007", str(ctx_gap.exception))
        self.assertIn("35", str(ctx_gap.exception))

        # Overlap line 34 in both Step 2 and Step 3 -> MUST fail!
        dup_plan = copy.deepcopy(self.sample_plan)
        dup_plan["steps"][2]["hunk_ids"] = ["H007:34-51"]
        with self.assertRaises(build_artifact.PlanValidationError) as ctx_dup:
            build_artifact.validate_and_normalize_plan(manifest, dup_plan)
        self.assertIn("Duplicate hunk/line assignment", str(ctx_dup.exception))

    def test_extract_visual_refs_and_synthetic_hunks(self) -> None:
        body = "Figma: https://www.figma.com/design/abcXYZ/Checkout?node-id=10-20 ![UI](https://example.com/a.png)"
        refs = parse_diff.extract_visual_refs_from_text(body)
        self.assertEqual(len(refs["figma_urls"]), 1)
        self.assertEqual(len(refs["image_urls"]), 1)

        raw_diff = (
            "diff --git a/old.ts b/new.ts\n"
            "similarity index 100%\n"
            "rename from old.ts\n"
            "rename to new.ts\n"
        )
        files, hunks = parse_diff.parse_unified_diff(raw_diff)
        self.assertEqual(len(files), 1)
        self.assertTrue(hunks[0]["is_synthetic"])

    def test_per_line_github_pr_deep_links_across_timeline_slices_and_deletions(self) -> None:
        manifest = self._build_sample_manifest()
        validated = build_artifact.validate_and_normalize_plan(
            manifest, copy.deepcopy(self.sample_plan), search_dirs=[REPO_ROOT / "examples"]
        )
        rendered = build_artifact.build_html_artifact(
            manifest, validated, search_dirs=[REPO_ROOT / "examples"]
        )

        store_sha = hashlib.sha256(b"services/idempotency/store.ts").hexdigest()
        webhooks_sha = hashlib.sha256(b"api/routes/webhooks.ts").hexdigest()

        # 1. In Step 2 (`H007:1-34,52`), closing `}` displays step line `35`, yet links to TRUE GitHub PR line `R52`!
        step2_sec = rendered.split('id="step-2"', 1)[1].split("</section>", 1)[0]
        self.assertIn(
            f'href="https://github.com/acme/payments/pull/142/files#diff-{store_sha}R52" '
            f'target="_blank" rel="noopener noreferrer" title="Open line 52 in PR ↗">35</a>',
            step2_sec,
        )
        # Each code note's line badge (`L14 ↗`) also links straight to its first line (`R14`)
        self.assertIn(
            f'class="hl-note-lines" href="https://github.com/acme/payments/pull/142/files#diff-{store_sha}R14"',
            step2_sec,
        )

        # 2. In Step 4 (`api/routes/webhooks.ts`), deleted old line 21 links to `L21`, and added new line 30 links to `R30`!
        step4_sec = rendered.split('id="step-4"', 1)[1].split("</section>", 1)[0]
        self.assertIn(
            f'class="row-pr-jump" href="https://github.com/acme/payments/pull/142/files#diff-{webhooks_sha}L21"',
            step4_sec,
        )
        self.assertIn(
            f'class="row-pr-jump" href="https://github.com/acme/payments/pull/142/files#diff-{webhooks_sha}R30"',
            step4_sec,
        )

        # 3. Regression guard: `.steps-stack` must NOT use flex `gap` with `hidden="until-found"` (prevents N * gap top drift!)
        steps_stack_css = re.search(r"\.steps-stack\s*\{([^}]*)\}", rendered)
        self.assertIsNotNone(steps_stack_css)
        self.assertNotIn("gap:", steps_stack_css.group(1))
        self.assertIn(".step-panel:not([hidden]) ~ .step-panel:not([hidden])", rendered)

    def test_parse_diff_detects_ticket_links(self) -> None:
        body = (
            "Fixes https://acme.atlassian.net/browse/PAY-412, see https://linear.app/acme/issue/PAY-9 "
            "and https://github.com/acme/payments/issues/12. Not https://github.com/acme/payments/pull/9."
        )
        self.assertEqual(
            parse_diff.extract_ticket_links_from_text(body),
            [
                "https://acme.atlassian.net/browse/PAY-412",
                "https://linear.app/acme/issue/PAY-9",
                "https://github.com/acme/payments/issues/12",
            ],
        )
        self.assertTrue(board_registry.PUSH_CMD_RE.search("cd x && git push --force-with-lease"))
        self.assertFalse(board_registry.PUSH_CMD_RE.search('git commit -m "push it"'))
