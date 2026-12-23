"""Exercise the generated, standalone HTML with CHROME_BIN set to a Chromium executable."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import REPO_ROOT, SCRIPTS_DIR, ReviewFixture

from unmaze.e2e import results as e2e_results
from unmaze.github.snapshot import build_github_config
from unmaze.owners.approvals import build_approvals
from unmaze.plan.validate import validate_and_normalize_plan
from unmaze.board.document import build_html_artifact


@unittest.skipUnless(os.environ.get("CHROME_BIN"), "set CHROME_BIN to run the browser test")
class BoardTemplateTests(ReviewFixture):
    def _run_chrome_probe(self, html: str, probe_js: str, url_hash: str = "") -> str:
        instrumented = html.replace("</head>", "<script>" + probe_js + "</script></head>", 1)
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / "board.html"
            page.write_text(instrumented, encoding="utf-8")
            result = subprocess.run(
                [os.environ["CHROME_BIN"], "--headless", "--disable-gpu", "--disable-background-networking",
                 "--no-first-run", "--virtual-time-budget=500", f"--user-data-dir={tmp}/profile",
                 "--dump-dom", page.as_uri() + url_hash],
                capture_output=True, text=True, timeout=30, check=True,
            )
            return result.stdout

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
        stdout = self._run_chrome_probe(board, probe)
        self.assertTrue('<pre id="result">PASS</pre>' in stdout, stdout[-1200:])

    def test_overview_slider_and_url_persistence(self):
        fs_dir = REPO_ROOT / "examples" / "free-shipping"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "fs"
            res = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "parse_diff.py"),
                    "--patch", str(fs_dir / "free-shipping.patch"),
                    "--context-dir", str(fs_dir / "context"),
                    "--no-github-activity",
                    "--out-dir", str(work),
                ],
                capture_output=True, text=True, check=True,
            )
            self.assertEqual(res.returncode, 0)
            manifest = json.loads((work / "diff-manifest.json").read_text(encoding="utf-8"))
        plan = validate_and_normalize_plan(
            manifest, json.loads((fs_dir / "plan.json").read_text(encoding="utf-8")), search_dirs=[fs_dir]
        )
        activity = json.loads((fs_dir / "activity.json").read_text(encoding="utf-8"))
        approvals = build_approvals([f["path"] for f in manifest["files"]], activity)
        e2e = e2e_results.prepare(
            e2e_results.load_results(fs_dir / "e2e" / "results.json"),
            {}, manifest["meta"].get("head_sha"), inline_gifs=True,
        )
        board = build_html_artifact(
            manifest, plan, search_dirs=[fs_dir],
            github_cfg=build_github_config(manifest["meta"], activity), e2e=e2e, approvals=approvals,
        )

        # 1. Interactive navigation updates hash URL for slides, steps, filters, E2E, Compare, and Approvals.
        interactive_probe = """
window.addEventListener("load", async () => {
  const result = document.createElement("pre");
  result.id = "result";
  const tick = () => new Promise((r) => setTimeout(r, 20));
  const check = (v, m) => { if (!v) throw new Error(m + " (hash=" + location.hash + ")"); };
  try {
    const gal = document.getElementById("gal-overview");
    check(gal && gal.querySelectorAll(".vis-gallery-tab").length === 3, "overview 3-slide gallery");
    const slides = gal.querySelectorAll(".vis-gallery-slide");
    check(!slides[0].hidden && slides[1].hidden && slides[2].hidden, "only slide 1 shown at first");
    const track = gal.querySelector(".vis-gallery-track");
    const tabsWrap = gal.querySelector(".vis-gallery-tabs");
    document.documentElement.style.minHeight = "300vh";
    window.scrollTo(0, 40);
    const pageY = window.scrollY;
    const stripX = tabsWrap.scrollLeft;
    gal.querySelectorAll(".vis-gallery-tab")[1].click();
    await tick();
    check(gal.getAttribute("data-active") === "1", "slide 2 active");
    check(slides[0].hidden && !slides[1].hidden && slides[2].hidden, "only slide 2 shown");
    check(window.scrollY === pageY, "page stays put on a slide change: " + pageY + " -> " + window.scrollY);
    check(track.scrollLeft === 0 && tabsWrap.scrollLeft === stripX, "carousel does not scroll on a slide change");
    tabsWrap.style.inlineSize = "6rem";
    const cutOffTab = gal.querySelectorAll(".vis-gallery-tab")[2];
    check(cutOffTab.getBoundingClientRect().right > tabsWrap.getBoundingClientRect().right, "tab 3 is cut off");
    cutOffTab.click();
    await tick();
    check(tabsWrap.scrollLeft === 0, "clicking a cut-off tab leaves the strip where it is");
    gal.querySelectorAll(".vis-gallery-tab")[1].click();
    tabsWrap.style.inlineSize = "";
    document.documentElement.style.minHeight = "";
    check(location.hash === "#overview?slide=2", "hash records slide 2");

    gal.querySelector('[data-gallery-step="1"]').click();
    check(gal.getAttribute("data-active") === "2", "slide 3 active via next button");
    check(location.hash === "#overview?slide=3", "hash records slide 3");

    gal.querySelector('[data-goto-step="step-2"]').click();
    check(!document.getElementById("step-2").hidden, "step jump from slide opens step 2");
    check(location.hash === "#step-2", "hash records step-2");
    check(document.title.includes("Pricing the shipping"), "title reflects active step");

    const soloBtn = document.querySelector("[data-only-area]");
    const soloId = soloBtn.dataset.onlyArea;
    soloBtn.click();
    check(location.hash.includes("areas=" + encodeURIComponent(soloId)), "hash records area filter");
    document.getElementById("scope-reset-top").click();
    check(!location.hash.includes("areas="), "resetting filter clears areas param");

    document.querySelector(".arc-tab-e2e").click();
    check(!document.getElementById("step-e2e").hidden, "e2e panel visible");
    check(location.hash === "#e2e/S7/1", "hash records default e2e check and step");

    const s3 = document.getElementById("e2e-S3");
    s3.querySelector("summary").click();
    await tick();
    const s3Step2 = s3.querySelector('[data-e2e-pick="2"]');
    s3Step2.click();
    check(location.hash === "#e2e/S3/2", "hash records S3 step 2");

    const cmpTab = Array.from(document.querySelectorAll(".arc-tab")).find((b) => b.textContent.includes("Before vs after"));
    cmpTab.click();
    check(location.hash === "#compare/S1", "hash records compare check");
    document.getElementById("cmp-S5").querySelector("summary").click();
    await tick();
    check(location.hash === "#compare/S5", "hash records cmp-S5");

    document.querySelector(".arc-tab-appr").click();
    check(location.hash === "#approvals", "hash records approvals");

    history.back();
    await tick();
    check(!document.getElementById("step-cmp").hidden, "browser back restores compare panel");
    check(document.getElementById("cmp-S5").open, "browser back restores cmp-S5 open");

    result.textContent = "PASS";
  } catch (err) {
    result.textContent = err.stack;
  }
  document.body.replaceChildren(result);
});
"""
        stdout1 = self._run_chrome_probe(board, interactive_probe)
        self.assertIn('<pre id="result">PASS</pre>', stdout1, stdout1[-1200:])

        # Find an actual generated area ID from the board HTML so reload test checks exact area restoration.
        import re
        area_match = re.search(r'data-only-area="([^"]+)"', board)
        self.assertIsNotNone(area_match)
        area_id = area_match.group(1)

        # 2. Cold reload on #overview?slide=3 restores slide 3 directly.
        reload_slide_probe = """
window.addEventListener("load", () => {
  const result = document.createElement("pre");
  result.id = "result";
  const check = (v, m) => { if (!v) throw new Error(m); };
  try {
    const gal = document.getElementById("gal-overview");
    check(!document.getElementById("step-overview").hidden, "overview active");
    check(gal.getAttribute("data-active") === "2", "slide 3 restored on reload");
    check(Array.from(gal.querySelectorAll(".vis-gallery-slide")).map((s) => s.hidden).join() === "true,true,false", "only slide 3 shown on reload");
    check(gal.querySelectorAll(".vis-gallery-tab")[2].getAttribute("aria-current") === "true", "tab 3 current");
    check(gal.querySelector(".vis-gallery-count").textContent === "3 / 3", "counter shows 3 / 3");
    result.textContent = "PASS";
  } catch (err) {
    result.textContent = err.stack;
  }
  document.body.replaceChildren(result);
});
"""
        stdout2 = self._run_chrome_probe(board, reload_slide_probe, "#overview?slide=3")
        self.assertIn('<pre id="result">PASS</pre>', stdout2, stdout2[-1200:])

        # 3. Cold reload on #e2e/S3/2?areas=<area_id> restores panel, filter, open check, step, and GIF frame.
        reload_e2e_probe = f"""
window.addEventListener("load", () => {{
  const result = document.createElement("pre");
  result.id = "result";
  const check = (v, m) => {{ if (!v) throw new Error(m); }};
  try {{
    check(!document.getElementById("step-e2e").hidden, "e2e panel restored");
    const checked = Array.from(document.querySelectorAll(".scope-area-cb:checked")).map((c) => c.dataset.areaId);
    check(checked.length === 1 && checked[0] === {json.dumps(area_id)}, "area filter restored: " + checked.join(","));
    check(!document.getElementById("e2e-S7").open, "S7 closed");
    check(document.getElementById("e2e-S3").open, "S3 opened");
    check(document.getElementById("e2e-S3").querySelector('[data-e2e-pick="2"]').getAttribute("aria-expanded") === "true", "S3 step 2 expanded");
    check(!document.getElementById("e2e-S3").querySelector('[data-e2e-frame="2"]').hidden, "S3 frame 2 visible");
    result.textContent = "PASS";
  }} catch (err) {{
    result.textContent = err.stack;
  }}
  document.body.replaceChildren(result);
}});
"""
        stdout3 = self._run_chrome_probe(board, reload_e2e_probe, f"#e2e/S3/2?areas={area_id}")
        self.assertIn('<pre id="result">PASS</pre>', stdout3, stdout3[-1200:])

        # 4. Cold reload on #compare/S5 restores compare panel and S5 open.
        reload_cmp_probe = """
window.addEventListener("load", () => {
  const result = document.createElement("pre");
  result.id = "result";
  const check = (v, m) => { if (!v) throw new Error(m); };
  try {
    check(!document.getElementById("step-cmp").hidden, "compare panel restored");
    check(!document.getElementById("cmp-S1").open, "cmp-S1 closed");
    check(document.getElementById("cmp-S5").open, "cmp-S5 opened");
    result.textContent = "PASS";
  } catch (err) {
    result.textContent = err.stack;
  }
  document.body.replaceChildren(result);
});
"""
        stdout4 = self._run_chrome_probe(board, reload_cmp_probe, "#compare/S5")
        self.assertIn('<pre id="result">PASS</pre>', stdout4, stdout4[-1200:])

        # 5. Interactive compare slider, mode switch, and zoom-both modal work live in Chrome.
        compare_probe = """
window.addEventListener("load", () => {
  const result = document.createElement("pre");
  result.id = "result";
  const check = (v, m) => { if (!v) throw new Error(m); };
  try {
    // Open Step 4 which contains the static Before vs After cart pair.
    const step4Tab = document.querySelector('[data-panel-index="4"]');
    step4Tab.click();
    const card = document.querySelector("#step-4 .vis-compare-card");
    check(card, "step 4 has unified compare card");
    check(card.getAttribute("data-compare-mode") === "slider", "defaults to slider mode for matching aspect ratios");
    const range = card.querySelector(".vis-cmp-range");
    range.value = "25";
    range.dispatchEvent(new Event("input", { bubbles: true }));
    check(card.style.getPropertyValue("--cmp-pos") === "25%", "range input updates --cmp-pos");
    check(range.getAttribute("aria-valuetext") === "25% Before, 75% After", "aria-valuetext updates");

    card.querySelector('[data-set-mode="split"]').click();
    check(card.getAttribute("data-compare-mode") === "split", "switches to side-by-side mode");
    check(card.querySelector('[data-set-mode="split"]').getAttribute("aria-pressed") === "true", "split button pressed");

    card.querySelector('[data-set-mode="slider"]').click();
    card.querySelector(".vis-cmp-zoom").click();
    const dlg = document.getElementById("zoom-dialog");
    check(dlg.open && dlg.classList.contains("is-compare-zoom"), "zoom-both modal opens");
    const modalCard = dlg.querySelector(".vis-compare-card");
    check(modalCard && modalCard.querySelectorAll(".vis-cmp-pane").length === 2, "modal contains both before and after panes");
    const modalRange = modalCard.querySelector(".vis-cmp-range");
    modalRange.value = "75";
    modalRange.dispatchEvent(new Event("input", { bubbles: true }));
    check(modalCard.style.getPropertyValue("--cmp-pos") === "75%", "slider works live inside zoom modal");

    // Either side alone, in the card and up close, with a further zoom and a way back.
    const shown = (root) => Array.from(root.querySelectorAll(".vis-cmp-pane")).filter((p) => p.offsetWidth > 0);
    const isOnly = (root, side) => shown(root).length === 1 && shown(root)[0].classList.contains("is-" + side);
    modalCard.querySelector('[data-set-mode="before"]').click();
    check(isOnly(modalCard, "before"), "zoom view shows Before alone");
    const fitWidth = shown(modalCard)[0].offsetWidth;
    const toggle = document.getElementById("zoom-toggle");
    toggle.click();
    check(shown(modalCard)[0].offsetWidth > fitWidth * 1.5, "Zoom in makes the picture larger");
    modalCard.querySelector('[data-set-mode="after"]').click();
    check(isOnly(modalCard, "after") && shown(modalCard)[0].offsetWidth > fitWidth * 1.5, "switching sides keeps the zoom");
    toggle.click();
    check(Math.abs(shown(modalCard)[0].offsetWidth - fitWidth) < 2, "Fit to window goes back");
    dlg.close();
    card.querySelector('[data-set-mode="split"]').click();
    shown(card)[0].querySelector(".visual-stage").click();
    check(dlg.open && isOnly(dlg, "before"), "clicking one side opens that side alone");
    dlg.close();

    // Check E2E fallback GIF compare card inside Before vs after panel.
    const cmpTab = Array.from(document.querySelectorAll(".arc-tab")).find((b) => b.textContent.includes("Before vs after"));
    cmpTab.click();
    const e2eCmp = document.querySelector("#cmp-S1 .e2e-cmp-card");
    check(e2eCmp && e2eCmp.getAttribute("data-compare-mode") === "split", "small separate recordings start side by side");
    e2eCmp.querySelector('[data-set-mode="slider"]').click();
    check(e2eCmp.getAttribute("data-compare-mode") === "slider", "E2E fallback switches to slider mode");
    e2eCmp.querySelector(".vis-cmp-zoom").click();
    check(dlg.open && dlg.querySelectorAll(".e2e-cmp-card img").length === 2, "E2E zoom-both modal shows both GIFs");
    dlg.close();

    result.textContent = "PASS";
  } catch (err) {
    result.textContent = err.stack;
  }
  document.body.replaceChildren(result);
});
"""
        stdout5 = self._run_chrome_probe(board, compare_probe)
        self.assertIn('<pre id="result">PASS</pre>', stdout5, stdout5[-1200:])

    def test_theme_switcher_persists_across_different_boards(self):
        import functools
        import http.server
        import threading

        manifest = self._build_sample_manifest()
        examples = REPO_ROOT / "examples"
        plan = validate_and_normalize_plan(manifest, self.sample_plan, search_dirs=[examples])
        board_a = build_html_artifact(manifest, plan, search_dirs=[examples])
        board_b = build_html_artifact(manifest, plan, search_dirs=[examples])

        probe_a = """
window.addEventListener("load", () => {
  const result = document.createElement("pre");
  result.id = "result";
  const check = (v, m) => { if (!v) throw new Error(m); };
  try {
    check(document.documentElement.dataset.theme === "obsidian", "default theme is obsidian");
    document.querySelector('[data-theme-choice="paper"]').click();
    check(document.documentElement.dataset.theme === "paper", "switched to paper");
    check(document.querySelector('meta[name="color-scheme"]').content === "light", "meta color-scheme is light");
    check(localStorage.getItem("unmaze-theme") === "paper", "persisted paper in localStorage");
    result.textContent = "PASS_A";
  } catch (err) {
    result.textContent = err.stack;
  }
  document.body.replaceChildren(result);
});
"""
        probe_b = """
window.addEventListener("load", () => {
  const result = document.createElement("pre");
  result.id = "result";
  const check = (v, m) => { if (!v) throw new Error(m); };
  try {
    check(document.documentElement.dataset.theme === "paper", "second board inherited paper from localStorage");
    check(document.querySelector('meta[name="color-scheme"]').content === "light", "second board color-scheme is light");
    check(document.querySelector('[data-theme-choice="paper"]').getAttribute("aria-pressed") === "true", "paper button pressed");
    document.querySelector('[data-theme-choice="carbon"]').click();
    check(document.documentElement.dataset.theme === "carbon", "switched to carbon");
    check(document.querySelector('meta[name="color-scheme"]').content === "dark", "carbon color-scheme is dark");
    check(localStorage.getItem("unmaze-theme") === "carbon", "persisted carbon in localStorage");
    result.textContent = "PASS_B";
  } catch (err) {
    result.textContent = err.stack;
  }
  document.body.replaceChildren(result);
});
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "board-a.html").write_text(
                board_a.replace("</head>", f"<script>{probe_a}</script></head>", 1), encoding="utf-8"
            )
            (root / "board-b.html").write_text(
                board_b.replace("</head>", f"<script>{probe_b}</script></head>", 1), encoding="utf-8"
            )
            profile = root / "profile"
            handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            server.log_message = lambda *a, **k: None
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base_cmd = [
                    os.environ["CHROME_BIN"], "--headless", "--disable-gpu", "--disable-background-networking",
                    "--no-first-run", "--virtual-time-budget=500", f"--user-data-dir={profile}", "--dump-dom",
                ]
                out_a = subprocess.run(
                    [*base_cmd, f"http://127.0.0.1:{port}/board-a.html"],
                    capture_output=True, text=True, timeout=30, check=True,
                ).stdout
                self.assertIn('<pre id="result">PASS_A</pre>', out_a, out_a[-1200:])

                out_b = subprocess.run(
                    [*base_cmd, f"http://127.0.0.1:{port}/board-b.html"],
                    capture_output=True, text=True, timeout=30, check=True,
                ).stdout
                self.assertIn('<pre id="result">PASS_B</pre>', out_b, out_b[-1200:])
            finally:
                server.shutdown()
                server.server_close()
