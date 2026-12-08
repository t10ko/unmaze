#!/usr/bin/env python3
"""Build the static GitHub Pages live demo site for unmaze.

Publishes three real interactive unmaze guides with zero external dependencies:
  /                Free shipping PR (red-marked screenshots, E2E QA GIFs, Before vs after, CODEOWNERS)
  /hono-pr-5693/   Real open-source PR (honojs/hono#5693 — 13 files, architecture diagram, real GitHub checks)
  /payments/       Backend webhook idempotency PR (DB migration ship facts, backend-to-UI tracing)
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "unmaze" / "scripts"
EXAMPLES_DIR = REPO_ROOT / "examples"
ASSETS_DIR = REPO_ROOT / "assets"
HOMEPAGE_REPO = "https://github.com/t10ko/unmaze"
SITE_ORIGIN = "https://t10ko.github.io/unmaze"

DEMOS = [
    {
        "id": "free-shipping",
        "label": "Free shipping + E2E QA",
        "path": "",
        "og_title": "unmaze live demo — AI code review guides for big pull requests",
        "og_desc": "Click through an interactive code review guide with build-order chapters, red-marked screenshots, end-to-end QA GIFs, and CODEOWNERS.",
    },
    {
        "id": "hono-pr-5693",
        "label": "Real PR: hono#5693",
        "path": "hono-pr-5693/",
        "og_title": "unmaze live demo — Real open-source PR (honojs/hono#5693)",
        "og_desc": "See how unmaze turns a real 13-file Hono pull request into a calm, 4-step walkthrough with an architecture diagram and real GitHub checks.",
    },
    {
        "id": "payments",
        "label": "Backend webhooks",
        "path": "payments/",
        "og_title": "unmaze live demo — Backend webhook idempotency PR",
        "og_desc": "See how unmaze traces a backend database migration PR to its admin screen with red-marked screenshots and ship facts.",
    },
]

DEMO_BAR_CSS = """
.unmaze-demo-bar {
  background: #0d1420;
  border-bottom: 1px solid #263246;
  padding: 0.45rem 0.9rem;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 0.85rem;
  font-size: 0.8rem;
  color: #9fb0c7;
}
.unmaze-demo-bar-left, .unmaze-demo-bar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.4rem;
}
.unmaze-demo-tag {
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #58a6ff;
  margin-right: 0.25rem;
}
.unmaze-demo-pill {
  color: #c9d5e6;
  text-decoration: none;
  padding: 0.22rem 0.62rem;
  border-radius: 999px;
  border: 1px solid #2a364a;
  background: #141c29;
  font-weight: 560;
  transition: border-color 120ms ease, color 120ms ease, background 120ms ease;
}
.unmaze-demo-pill:hover {
  border-color: #58a6ff;
  color: #ffffff;
}
.unmaze-demo-pill.is-current {
  background: #192b44;
  border-color: #58a6ff;
  color: #e6edf5;
  font-weight: 660;
}
.unmaze-demo-cta {
  color: #0b0f16;
  background: #58a6ff;
  text-decoration: none;
  padding: 0.25rem 0.7rem;
  border-radius: 7px;
  font-weight: 700;
  white-space: nowrap;
}
.unmaze-demo-cta:hover { opacity: 0.92; }
.unmaze-demo-gh {
  color: #c9d5e6;
  text-decoration: none;
  padding: 0.22rem 0.55rem;
  border-radius: 7px;
  border: 1px solid #2a364a;
  font-weight: 580;
  white-space: nowrap;
}
.unmaze-demo-gh:hover { border-color: #8c98a9; color: #ffffff; }
"""


def run_py(script: str, args: list[str]) -> None:
    cmd = [sys.executable, str(SCRIPTS_DIR / script), *args]
    res = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"{script} failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")


def decorate_demo_html(html: str, active_id: str, prefix: str) -> str:
    active = next(d for d in DEMOS if d["id"] == active_id)
    og_meta = (
        f'  <meta name="description" content="{active["og_desc"]}">\n'
        f'  <meta property="og:type" content="website">\n'
        f'  <meta property="og:title" content="{active["og_title"]}">\n'
        f'  <meta property="og:description" content="{active["og_desc"]}">\n'
        f'  <meta property="og:image" content="{SITE_ORIGIN}/og-preview.png">\n'
        f'  <meta name="twitter:card" content="summary_large_image">\n'
        f'  <meta name="twitter:title" content="{active["og_title"]}">\n'
        f'  <meta name="twitter:description" content="{active["og_desc"]}">\n'
        f'  <meta name="twitter:image" content="{SITE_ORIGIN}/og-preview.png">\n'
        f"  <style>{DEMO_BAR_CSS}</style>\n"
        "</head>"
    )
    links = []
    for demo in DEMOS:
        href = f"{prefix}{demo['path']}" if demo["path"] else (prefix or "./")
        cls = "unmaze-demo-pill is-current" if demo["id"] == active_id else "unmaze-demo-pill"
        aria = ' aria-current="page"' if demo["id"] == active_id else ""
        links.append(f'<a class="{cls}" href="{href}"{aria}>{demo["label"]}</a>')
    bar = (
        "<body>\n"
        '  <nav class="unmaze-demo-bar" aria-label="unmaze live demos">\n'
        '    <div class="unmaze-demo-bar-left">\n'
        '      <span class="unmaze-demo-tag">Live Demos</span>\n'
        f'      {"".join(links)}\n'
        "    </div>\n"
        '    <div class="unmaze-demo-bar-right">\n'
        f'      <a class="unmaze-demo-gh" href="{HOMEPAGE_REPO}" target="_blank" rel="noopener noreferrer">GitHub</a>\n'
        f'      <a class="unmaze-demo-cta" href="{HOMEPAGE_REPO}#install-in-30-seconds" target="_blank" rel="noopener noreferrer">Install for Claude Code →</a>\n'
        "    </div>\n"
        "  </nav>"
    )
    if "</head>" not in html or "<body>" not in html:
        raise RuntimeError(f"Unexpected board HTML structure for demo `{active_id}`.")
    return html.replace("</head>", og_meta, 1).replace("<body>", bar, 1)


def build_site(out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    preview_src = ASSETS_DIR / "overview-this-pr.png"
    if preview_src.is_file():
        shutil.copy2(preview_src, out_dir / "og-preview.png")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        # 1. Free shipping + E2E QA (root landing demo)
        fs_work = tmp_path / "free-shipping"
        run_py(
            "parse_diff.py",
            [
                "--patch", str(EXAMPLES_DIR / "free-shipping" / "free-shipping.patch"),
                "--context-dir", str(EXAMPLES_DIR / "free-shipping" / "context"),
                "--pr-url", "https://github.com/acme/shop/pull/27",
                "--no-github-activity",
                "--out-dir", str(fs_work),
            ],
        )
        fs_raw = fs_work / "unmaze-review.html"
        run_py(
            "build_artifact.py",
            [
                "--manifest", str(fs_work / "diff-manifest.json"),
                "--plan", str(EXAMPLES_DIR / "free-shipping" / "plan.json"),
                "--activity", str(EXAMPLES_DIR / "free-shipping" / "activity.json"),
                "--assets-dir", str(EXAMPLES_DIR / "free-shipping"),
                "--e2e-results", str(EXAMPLES_DIR / "free-shipping" / "e2e" / "results.json"),
                "--inline-gifs",
                "--out", str(fs_raw),
            ],
        )
        (out_dir / "index.html").write_text(
            decorate_demo_html(fs_raw.read_text(encoding="utf-8"), "free-shipping", "./"),
            encoding="utf-8",
        )

        # 2. Real open-source PR: honojs/hono#5693
        hono_dir = EXAMPLES_DIR / "hono-compose-handlers"
        hono_raw = tmp_path / "hono-review.html"
        run_py(
            "build_artifact.py",
            [
                "--manifest", str(hono_dir / "diff-manifest.json"),
                "--plan", str(hono_dir / "plan.json"),
                "--activity", str(hono_dir / "activity.json"),
                "--out", str(hono_raw),
            ],
        )
        hono_out = out_dir / "hono-pr-5693"
        hono_out.mkdir(parents=True, exist_ok=True)
        (hono_out / "index.html").write_text(
            decorate_demo_html(hono_raw.read_text(encoding="utf-8"), "hono-pr-5693", "../"),
            encoding="utf-8",
        )

        # 3. Backend webhooks & DB migration PR
        pay_work = tmp_path / "payments"
        run_py(
            "parse_diff.py",
            [
                "--patch", str(EXAMPLES_DIR / "sample-hairball.patch"),
                "--context-dir", str(EXAMPLES_DIR / "sample-context"),
                "--pr-url", "https://github.com/acme/payments/pull/142",
                "--no-github-activity",
                "--out-dir", str(pay_work),
            ],
        )
        pay_raw = pay_work / "unmaze-review.html"
        run_py(
            "build_artifact.py",
            [
                "--manifest", str(pay_work / "diff-manifest.json"),
                "--plan", str(EXAMPLES_DIR / "sample-plan.json"),
                "--activity", str(EXAMPLES_DIR / "sample-activity.json"),
                "--assets-dir", str(EXAMPLES_DIR),
                "--out", str(pay_raw),
            ],
        )
        pay_out = out_dir / "payments"
        pay_out.mkdir(parents=True, exist_ok=True)
        (pay_out / "index.html").write_text(
            decorate_demo_html(pay_raw.read_text(encoding="utf-8"), "payments", "../"),
            encoding="utf-8",
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the static GitHub Pages live demo site.")
    parser.add_argument("--out-dir", default="_site", help="Directory to write the static site into")
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir).resolve()
    build_site(out_dir)
    print(f"✓ Live demo site written to: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
