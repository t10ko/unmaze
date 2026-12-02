"""Codeowners regression tests."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from tests.support import ReviewFixture, REPO_ROOT, SCRIPTS_DIR

import codeowners


class CodeownersTests(ReviewFixture):
    def test_codeowners_matching_follows_github_rules(self) -> None:
        text = "\n".join([
            "# comment",
            "*                 @acme/everyone",
            "*.js              @js-owner  # inline comment",
            "/build/logs/      @logs",
            "docs/*            @docs",
            "apps/             @apps-anywhere",
            "/apps/github",
            "**/migrations/**  @acme/db",
            "/src/a\\ b.txt    @spacey",
        ])
        rules = codeowners.parse_codeowners(text)

        def owners(path: str) -> list[str]:
            return codeowners.owners_for(path, rules)[0]

        self.assertEqual(owners("README.md"), ["@acme/everyone"])
        self.assertEqual(owners("web/app.js"), ["@js-owner"], "last matching line wins")
        self.assertEqual(owners("build/logs/today.log"), ["@logs"])
        self.assertEqual(owners("x/build/logs/today.log"), ["@acme/everyone"], "a leading / anchors to the root")
        self.assertEqual(owners("docs/getting-started.md"), ["@docs"])
        self.assertEqual(owners("docs/build-app/troubleshooting.md"), ["@acme/everyone"], "docs/* doesn't nest")
        self.assertEqual(owners("services/apps/x.py"), ["@apps-anywhere"], "apps/ matches at any depth")
        self.assertEqual(owners("apps/github/hook.py"), [], "a line with no owners clears ownership")
        self.assertEqual(owners("db/migrations/001.sql"), ["@acme/db"])
        self.assertEqual(owners("src/a b.txt"), ["@spacey"])
        self.assertEqual(codeowners.owner_label("@acme/platform-fifth"), "platform-fifth")
        self.assertEqual(codeowners.teams_in(rules, ["web/app.js", "db/migrations/1.sql"]), ["acme/db"])

    def test_codeowners_approval_groups_cover_and_unknown_teams(self) -> None:
        activity = {
            "reviews": [
                {"author": "dana", "state": "APPROVED"},
                {"author": "alex", "state": "APPROVED"},
                {"author": "zed", "state": "APPROVED"},
                {"author": "kim", "state": "COMMENTED"},
            ],
            "owners": {
                "codeowners_path": ".github/CODEOWNERS",
                "codeowners_text": "*  @acme/web\n/cart/ @acme/checkout\n/ghost/ @acme/ghost\n/solo/ @lee\n/free/\n",
                "author": "alex",
                "team_members": {"acme/checkout": ["dana"], "acme/web": ["alex", "sam"], "acme/ghost": None},
            },
        }
        paths = ["cart/a.ts", "cart/b.ts", "web/x.ts", "ghost/g.ts", "solo/s.ts", "free/f.ts"]
        model = codeowners.build_approvals(paths, activity)
        by_label = {" or ".join(g["labels"]): g for g in model["groups"]}
        self.assertEqual(by_label["checkout"]["status"], "approved")
        self.assertEqual(by_label["checkout"]["approved_by"], ["dana"])
        self.assertEqual(by_label["checkout"]["files"], ["cart/a.ts", "cart/b.ts"])
        self.assertEqual(by_label["web"]["status"], "waiting", "the author's own approval doesn't count")
        self.assertTrue(by_label["web"]["author_inside"])
        self.assertEqual(by_label["ghost"]["status"], "maybe", "unreadable team members")
        self.assertEqual(by_label["lee"]["status"], "waiting")
        self.assertEqual(model["unowned"], ["free/f.ts"])
        self.assertEqual((model["approved_groups"], model["total_groups"]), (1, 4))
        self.assertEqual(model["unknown_teams"], ["acme/ghost"])
        self.assertEqual(model["needed"], 3, "web, lee and the maybe-approved ghost group each need their own owner")
        self.assertEqual(sorted(c["labels"][0] for c in model["plan"]), ["ghost", "lee", "web"])
        self.assertIsNone(model["alt_plan"], "no owner is on every waiting group")
        self.assertEqual([g["status"] for g in model["groups"]], ["waiting", "waiting", "maybe", "approved"])
        self.assertIsNone(codeowners.build_approvals(paths, {"reviews": []}), "no CODEOWNERS, no section")

        html_out = codeowners.render_section_body_html(model, {"cart/a.ts": [("step-2", "Step 2: Cart")]})
        self.assertIn("Fewest approvals that cover everything left: 3", html_out)
        self.assertIn("Approved by dana", html_out)
        self.assertIn("their own approval doesn&#x27;t count", html_out)
        self.assertIn('data-goto-step="step-2"', html_out)
        chip = codeowners.render_topbar_chip_html(model, 9)
        self.assertIn(">Needs 3 approvals<", chip)
        self.assertIn('data-goto-index="9"', chip)

    def test_board_shows_approvals_chip_page_and_owner_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            res, work = self._e2e_build(tmp_path, None)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn('class="appr-chip', (work / "review.html").read_text(encoding="utf-8"),
                             "no CODEOWNERS in the snapshot, no chip")
            activity = json.loads((REPO_ROOT / "examples" / "sample-activity.json").read_text(encoding="utf-8"))
            activity["owners"] = {"codeowners_path": ".github/CODEOWNERS", "codeowners_text": "* @acme/web\n",
                                  "author": "someone", "team_members": {"acme/web": ["reviewer"]}}
            act_path = tmp_path / "activity.json"
            act_path.write_text(json.dumps(activity), encoding="utf-8")
            cmd = [sys.executable, str(SCRIPTS_DIR / "build_artifact.py"), "--manifest", str(work / "diff-manifest.json"),
                   "--plan", str(REPO_ROOT / "examples" / "sample-plan.json"), "--assets-dir", str(REPO_ROOT / "examples"),
                   "--activity", str(act_path), "--out", str(work / "appr.html"), "--markdown-out", str(work / "appr.md")]
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, res.stderr)
            html_out = (work / "appr.html").read_text(encoding="utf-8")
            md = (work / "appr.md").read_text(encoding="utf-8")
        self.assertIn('id="step-appr" data-step-id="step-appr" data-panel-index="6"', html_out)
        self.assertIn('class="arc-tab arc-tab-appr" data-panel-index="6"', html_out)
        self.assertIn('id="step-mechanical" data-step-id="step-mechanical" data-panel-index="7"', html_out)
        self.assertRegex(html_out, r'<button type="button" class="appr-chip is-wait" data-goto-index="6"')
        self.assertLess(html_out.index("data-appr-chip"), html_out.index('id="gh-status"'))
        self.assertIn('id="appr-data"', html_out)
        self.assertIn("unmaze:gh-reviews", html_out, "live reviews update the approvals page")
        self.assertIn("## Who approves what", md)
        self.assertIn("| web | ", md)

    def test_codeowners_exact_cover_interchangeable_owners_and_catch_all(self) -> None:
        text = (
            "* @fig/platform @fig/platform-fifth @fig/dev-admins\n"
            "/docs/ @fig/dev @fig/dev-admins\n"
            "/apps/issues/tests/ @fig/platform @fig/platform-fifth @fig/data-engine @fig/dev-admins\n"
        )
        members = {"fig/platform": ["a", "b", "c", "d"], "fig/platform-fifth": ["tigran", "e"],
                   "fig/dev-admins": ["x", "y"], "fig/dev": ["a", "b", "c", "d", "e", "f"], "fig/data-engine": ["q"]}
        activity = {"reviews": [], "owners": {"codeowners_path": ".github/CODEOWNERS", "codeowners_text": text,
                                              "author": "tigran", "team_members": members}}
        paths = [f"apps/x{i}.py" for i in range(40)] + ["docs/plan.md", "apps/issues/tests/t.py"]
        model = codeowners.build_approvals(paths, activity)
        self.assertEqual(model["total_groups"], 3)
        self.assertEqual(model["needed"], 1, "one dev-admins approval covers all three groups")
        self.assertEqual(codeowners.plan_text(model["plan"]), "dev-admins")
        self.assertEqual(model["catch_all_labels"], ["dev-admins"])
        self.assertEqual(codeowners.plan_text(model["alt_plan"]), "platform or platform-fifth, plus dev",
                         "owners covering the same groups are one choice")
        self.assertEqual(codeowners.chip_text(model), "Needs dev-admins")
        self.assertEqual(codeowners.summary_sentences(model), [
            "One approval covers everything: dev-admins.",
            "Without dev-admins: platform or platform-fifth, plus dev.",
        ])
        self.assertEqual(codeowners.render_eyebrow_text(model), "Approvals · 1 still needed")
        badge = codeowners.render_sidebar_tab_html(model, 4)
        self.assertIn('title="1 approval still needed"', badge)
        self.assertIn(">1</span>", badge)
        page = codeowners.render_section_body_html(model, {})
        self.assertIn("One approval covers everything: <strong>dev-admins</strong>.", page)
        self.assertIn("Without dev-admins: <strong>platform or platform-fifth</strong>, plus <strong>dev</strong>.", page)
        chip = codeowners.render_topbar_chip_html(model, 4)
        self.assertIn('<span class="appr-text">Needs dev-admins</span>', chip)
        self.assertIn('title="One approval covers everything: dev-admins. Without dev-admins:', chip)

        # Without the catch-all team: two approvals, the chip names the smallest team of each choice.
        activity["owners"]["codeowners_text"] = text.replace(" @fig/dev-admins", "")
        no_admins = codeowners.build_approvals(paths, activity)
        self.assertEqual(no_admins["needed"], 2)
        self.assertIsNone(no_admins["alt_plan"])
        self.assertEqual(codeowners.chip_text(no_admins), "Needs platform-fifth + dev")

        # One approval from someone in platform-fifth and dev covers everything.
        activity["reviews"] = [{"author": "e", "state": "APPROVED"}]
        done = codeowners.build_approvals(paths, activity)
        self.assertEqual(done["needed"], 0)
        self.assertEqual(codeowners.chip_text(done), "Owners approved")
        self.assertIn('class="appr-chip is-ok"', codeowners.render_topbar_chip_html(done, 4))
        self.assertIn(">✓</span>", codeowners.render_sidebar_tab_html(done, 4))

        # Exact, not greedy: the owner covering the most groups is not part of the best plan.
        groups = [["@a", "@b"], ["@a", "@c"], ["@b"], ["@c"]]
        plan = codeowners.plan_approvals(groups, [0, 1, 2, 3], {})
        self.assertEqual([c["labels"] for c in plan["plan"]], [["b"], ["c"]])
        many = codeowners.plan_approvals([["@a"], ["@b"], ["@c"], ["@d"]], [0, 1, 2, 3], {})
        self.assertEqual(codeowners.chip_text({"total_groups": 4, **many}), "Needs 4 approvals")

    def test_codeowners_chip_names_the_authors_own_team_first(self) -> None:
        groups = [["@acme/platform", "@acme/platform-fifth", "@acme/dev-admins"]] * 2
        members = {"acme/platform": ["amit", "bo"], "acme/platform-fifth": ["tigran", "narek", "lia"],
                   "acme/dev-admins": ["tigran", "x", "y", "z", "w"], "acme/solo": ["tigran"]}
        self.assertEqual(codeowners.plan_approvals(groups, [0, 1], members)["plan"][0]["short"], "platform",
                         "without an author, the smallest team")
        self.assertEqual(codeowners.plan_approvals(groups, [0, 1], members, "tigran")["plan"][0]["short"],
                         "platform-fifth", "the author's smallest team with someone else to approve")
        solo = [["@acme/platform", "@acme/solo"]]
        self.assertEqual(codeowners.plan_approvals(solo, [0], members, "tigran")["plan"][0]["short"], "platform",
                         "a team with only the author can't approve, so it isn't preferred")
