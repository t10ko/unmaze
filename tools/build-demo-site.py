#!/usr/bin/env python3
"""Build the static GitHub Pages live demo site for unmaze.

Publishes three real interactive unmaze guides with zero external dependencies:
  /                Free shipping PR (red-marked screenshots, E2E QA GIFs, Before vs after, CODEOWNERS)
  /hono-pr-5693/   Real open-source PR (honojs/hono#5693 — 13 files, architecture diagram, real GitHub checks)
  /payments/       Backend webhook idempotency PR (DB migration ship facts, backend-to-UI tracing)
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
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
FEEDBACK_URL = f"{HOMEPAGE_REPO}/issues/new?template=real-pr-feedback.yml"
SITE_ORIGIN = "https://t10ko.github.io/unmaze"
GOOGLE_VERIFICATION_FILE = "google338642c2852da72e.html"
DEFAULT_UMAMI_WEBSITE_ID = "8f325fa6-f8b8-49e1-b546-81314fc410a2"

DEMOS = [
    {
        "id": "free-shipping",
        "label": "Free shipping + E2E QA",
        "path": "",
        "seo_title": "unmaze: Code Review Guides for AI-Written Pull Requests (Claude Code Plugin)",
        "og_title": "unmaze live demo — Human code review guides for AI-written pull requests",
        "og_desc": "Click through an interactive code review guide for medium or large AI-written changes: build-order chapters, red-marked screenshots, E2E QA GIFs, and CODEOWNERS.",
    },
    {
        "id": "hono-pr-5693",
        "label": "Real PR: hono#5693",
        "path": "hono-pr-5693/",
        "seo_title": "unmaze demo: Reviewing a real Hono pull request (honojs/hono#5693)",
        "og_title": "unmaze live demo — Real open-source PR (honojs/hono#5693)",
        "og_desc": "See how unmaze turns a real 13-file Hono pull request into a calm, 4-step walkthrough with an architecture diagram, clickable repo concepts, and real GitHub checks.",
    },
    {
        "id": "payments",
        "label": "Backend webhooks",
        "path": "payments/",
        "seo_title": "unmaze demo: Reviewing a backend webhook and database migration PR",
        "og_title": "unmaze live demo — Backend webhook idempotency PR",
        "og_desc": "See how unmaze traces a backend database migration PR to its admin screen with red-marked screenshots and ship facts.",
    },
]

DEMO_BAR_CSS = """
.unmaze-demo-bar {
  background: var(--rail);
  border-bottom: 1px solid var(--border);
  padding: 0.45rem 0.9rem;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 0.85rem;
  font-size: 0.8rem;
  color: var(--muted);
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
  color: var(--accent);
  margin-right: 0.25rem;
}
.unmaze-demo-pill {
  color: var(--text);
  text-decoration: none;
  padding: 0.22rem 0.62rem;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface);
  font-weight: 560;
  transition: border-color 120ms ease, color 120ms ease, background 120ms ease;
}
.unmaze-demo-pill:hover {
  border-color: var(--accent);
  color: var(--accent);
}
.unmaze-demo-pill.is-current {
  background: var(--accent-soft);
  border-color: var(--accent-line);
  color: var(--text);
  font-weight: 660;
}
.unmaze-demo-cta {
  color: var(--accent-ink);
  background: var(--accent);
  border: 1px solid transparent;
  cursor: pointer;
  font: inherit;
  text-decoration: none;
  padding: 0.25rem 0.7rem;
  border-radius: 7px;
  font-weight: 700;
  white-space: nowrap;
}
.unmaze-demo-cta:hover { opacity: 0.92; }
.unmaze-demo-gh {
  color: var(--text);
  text-decoration: none;
  padding: 0.22rem 0.55rem;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--surface);
  font-weight: 580;
  white-space: nowrap;
}
.unmaze-demo-gh:hover { border-color: var(--accent); color: var(--accent); }
.unmaze-install-dialog {
  width: min(36rem, calc(100vw - 2rem));
  max-height: calc(100vh - 2.5rem);
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  background: var(--bg);
  color: var(--text);
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.5);
}
.unmaze-install-dialog::backdrop {
  background: rgba(10, 9, 8, 0.68);
  backdrop-filter: blur(2px);
}
.unmaze-install-inner {
  padding: 1.15rem 1.25rem 1.25rem;
  overflow-y: auto;
  max-height: calc(100vh - 2.5rem);
}
.unmaze-install-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.85rem;
}
.unmaze-install-title {
  margin: 0;
  font-size: 1.05rem;
  font-weight: 700;
  color: var(--text);
}
.unmaze-install-sub {
  margin: 0.2rem 0 0;
  font-size: 0.83rem;
  color: var(--muted);
}
.unmaze-install-close {
  min-inline-size: 32px;
  min-block-size: 32px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  font: inherit;
  cursor: pointer;
  flex: none;
}
.unmaze-install-close:hover { border-color: var(--accent); color: var(--accent); }
.unmaze-install-option {
  margin-top: 0.85rem;
  padding: 0.75rem 0.85rem;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--surface);
}
.unmaze-install-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.6rem;
  margin-bottom: 0.45rem;
}
.unmaze-install-label {
  font-size: 0.82rem;
  font-weight: 650;
  color: var(--text);
}
.unmaze-install-badge {
  font-size: 0.7rem;
  font-weight: 650;
  color: var(--add-fg);
  background: var(--add-bg);
  border: 1px solid color-mix(in oklab, var(--add-fg), transparent 65%);
  padding: 0.08rem 0.45rem;
  border-radius: 999px;
  margin-left: 0.4rem;
}
.unmaze-copy {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}
.unmaze-copy-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-inline-size: 32px;
  min-block-size: 32px;
  padding: 0.25rem 0.5rem;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: var(--subtle);
  color: var(--text);
  font: inherit;
  cursor: pointer;
  transition: border-color 140ms ease, background 140ms ease, color 140ms ease;
}
.unmaze-copy-btn:hover { border-color: var(--accent); color: var(--accent); }
.unmaze-copy-btn[data-copied] { border-color: var(--add-fg); background: var(--add-bg); color: var(--add-fg); }
.unmaze-copy-btn[data-failed] { border-color: var(--del-fg); background: var(--del-bg); color: var(--del-fg); }
.unmaze-copy-btn .unmaze-icon-check { display: none; }
.unmaze-copy-btn[data-copied] .unmaze-icon-copy { display: none; }
.unmaze-copy-btn[data-copied] .unmaze-icon-check { display: block; }
.unmaze-copy-tip {
  font-size: 0.74rem;
  font-weight: 600;
  color: var(--add-fg);
  opacity: 0;
  pointer-events: none;
  transition: opacity 150ms ease;
  white-space: nowrap;
}
.unmaze-copy-btn[data-copied] + .unmaze-copy-tip { opacity: 1; color: var(--add-fg); }
.unmaze-copy-btn[data-failed] + .unmaze-copy-tip { opacity: 1; color: var(--del-fg); }
.unmaze-install-pre {
  margin: 0;
  padding: 0.55rem 0.7rem;
  border-radius: 7px;
  background: var(--rail);
  border: 1px solid var(--border);
  overflow-x: auto;
  font-size: 0.8rem;
  line-height: 1.48;
  color: var(--text);
}
.unmaze-install-foot {
  margin-top: 0.95rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  font-size: 0.8rem;
  color: var(--muted);
}
.unmaze-install-foot a {
  color: var(--accent);
  text-decoration: none;
  font-weight: 560;
}
.unmaze-install-foot a:hover { text-decoration: underline; }
@media (prefers-reduced-motion: reduce) {
  .unmaze-copy-btn, .unmaze-copy-tip { transition: opacity 120ms linear; }
}
.unmaze-about {
  max-width: 52rem;
  margin: 2.5rem auto 3rem;
  padding: 0 1rem;
  color: var(--muted);
  font-size: 0.92rem;
  line-height: 1.6;
}
.unmaze-about h2 { color: var(--text); font-size: 1.15rem; margin: 0 0 0.5rem; }
.unmaze-about a { color: var(--accent); }
.unmaze-about code { font-size: 0.85em; }
"""

COPY_ICON_HTML = (
    '<svg class="unmaze-icon-copy" width="15" height="15" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">'
    '<path d="M0 6.75C0 5.784.784 5 1.75 5h1.5a.75.75 0 0 1 0 1.5h-1.5a.25.25 0 0 0-.25.25v7.5c0 .138.112.25.25.25h7.5a.25.25 0 0 0 .25-.25v-1.5a.75.75 0 0 1 1.5 0v1.5A1.75 1.75 0 0 1 9.25 16h-7.5A1.75 1.75 0 0 1 0 14.25Z"/>'
    '<path d="M5 1.75C5 .784 5.784 0 6.75 0h7.5C15.216 0 16 .784 16 1.75v7.5A1.75 1.75 0 0 1 14.25 11h-7.5A1.75 1.75 0 0 1 5 9.25Zm1.75-.25a.25.25 0 0 0-.25.25v7.5c0 .138.112.25.25.25h7.5a.25.25 0 0 0 .25-.25v-7.5a.25.25 0 0 0-.25-.25Z"/>'
    '</svg>'
    '<svg class="unmaze-icon-check" width="15" height="15" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">'
    '<path d="M13.78 4.22a.75.75 0 0 1 0 1.06l-7.25 7.25a.75.75 0 0 1-1.06 0L2.22 9.28a.751.751 0 0 1 .018-1.042.751.751 0 0 1 1.042-.018L6 10.94l6.72-6.72a.75.75 0 0 1 1.06 0Z"/>'
    '</svg>'
)

INSTALL_DIALOG_HTML = f"""
  <dialog id="unmaze-install-dialog" class="unmaze-install-dialog" aria-labelledby="unmaze-install-title">
    <div class="unmaze-install-inner">
      <div class="unmaze-install-head">
        <div>
          <h2 id="unmaze-install-title" class="unmaze-install-title">Install unmaze in 30 seconds</h2>
          <p class="unmaze-install-sub">Free, MIT-licensed Claude Code skill. Requires Python 3.9+ and git.</p>
        </div>
        <button type="button" class="unmaze-install-close" commandfor="unmaze-install-dialog" command="close" aria-label="Close install dialog">✕</button>
      </div>

      <div class="unmaze-install-option">
        <div class="unmaze-install-label-row">
          <span class="unmaze-install-label">Claude Code plugin<span class="unmaze-install-badge">Recommended</span></span>
          <span class="unmaze-copy">
            <button type="button" class="unmaze-copy-btn" command="--copy" commandfor="unmaze-cmd-plugin" data-copy-kind="plugin" aria-label="Copy Claude Code plugin install commands">{COPY_ICON_HTML}</button>
            <span class="unmaze-copy-tip" role="status"></span>
          </span>
        </div>
        <pre class="unmaze-install-pre"><code id="unmaze-cmd-plugin">/plugin marketplace add t10ko/unmaze
/plugin install unmaze</code></pre>
      </div>

      <div class="unmaze-install-option">
        <div class="unmaze-install-label-row">
          <span class="unmaze-install-label">Or via npx skills</span>
          <span class="unmaze-copy">
            <button type="button" class="unmaze-copy-btn" command="--copy" commandfor="unmaze-cmd-npx" data-copy-kind="npx" aria-label="Copy npx skills install command">{COPY_ICON_HTML}</button>
            <span class="unmaze-copy-tip" role="status"></span>
          </span>
        </div>
        <pre class="unmaze-install-pre"><code id="unmaze-cmd-npx">npx skills add t10ko/unmaze --skill unmaze --agent claude-code</code></pre>
      </div>

      <div class="unmaze-install-option">
        <div class="unmaze-install-label-row">
          <span class="unmaze-install-label">Team leads: enable once in .claude/settings.json</span>
          <span class="unmaze-copy">
            <button type="button" class="unmaze-copy-btn" command="--copy" commandfor="unmaze-cmd-team" data-copy-kind="team" aria-label="Copy team repository settings JSON">{COPY_ICON_HTML}</button>
            <span class="unmaze-copy-tip" role="status"></span>
          </span>
        </div>
        <pre class="unmaze-install-pre"><code id="unmaze-cmd-team">{{
  "extraKnownMarketplaces": {{
    "unmaze-marketplace": {{
      "source": {{ "source": "github", "repo": "t10ko/unmaze" }},
      "autoUpdate": true
    }}
  }},
  "enabledPlugins": {{
    "unmaze@unmaze-marketplace": true
  }}
}}</code></pre>
      </div>

      <div class="unmaze-install-foot">
        <span>Then run <code>/unmaze --staged</code> or <code>/unmaze &lt;pr-url&gt;</code>.</span>
        <span>
          <a href="{HOMEPAGE_REPO}#install-in-30-seconds" target="_blank" rel="noopener noreferrer" data-demo-event="click-readme-install">Full README ↗</a>
          &nbsp;·&nbsp;
          <a href="{FEEDBACK_URL}" target="_blank" rel="noopener noreferrer" data-demo-event="click-feedback">Feedback ↗</a>
        </span>
      </div>
    </div>
  </dialog>
"""

DEMO_INTERACTION_JS = """
  <script>
  (() => {
    const timers = new WeakMap();
    const sentOnce = new Set();
    const pendingUmami = [];
    let lastMessage = "";
    const pageParams = new URLSearchParams(window.location.search);
    const refTag = (pageParams.get("ref") || "").trim();

    function sendUmami(name, data) {
      if (window.umami && typeof window.umami.track === "function") {
        try {
          if (data) window.umami.track(name, data);
          else window.umami.track(name);
        } catch (_) {}
      } else {
        pendingUmami.push([name, data]);
      }
    }

    window.addEventListener("load", () => {
      if (!(window.umami && typeof window.umami.track === "function")) return;
      while (pendingUmami.length) {
        const [name, data] = pendingUmami.shift();
        try {
          if (data) window.umami.track(name, data);
          else window.umami.track(name);
        } catch (_) {}
      }
    });

    function track(path, title, extra) {
      const payload = refTag ? Object.assign({ ref: refTag }, extra || {}) : (extra || null);
      sendUmami(path, payload);
      if (window.goatcounter && typeof window.goatcounter.count === "function") {
        try {
          window.goatcounter.count({ path, title: title || path, event: true });
        } catch (_) {
          // Ignore analytics errors so demo interaction is never affected.
        }
      }
    }

    function trackOnce(key, path, title, extra) {
      if (sentOnce.has(key)) return;
      sentOnce.add(key);
      track(path, title, extra);
    }

    if (refTag) {
      trackOnce("ref-landing", "demo/referral", "Referral landing", { ref: refTag });
    }

    function legacyCopy(text) {
      const previousFocus = document.activeElement;
      const field = Object.assign(document.createElement("textarea"), { value: text });
      field.setAttribute("readonly", "");
      field.style.cssText = "position:fixed;inset-block-start:0;opacity:0";
      document.body.append(field);
      field.select();
      try {
        return document.execCommand("copy");
      } finally {
        field.remove();
        if (previousFocus && typeof previousFocus.focus === "function") {
          previousFocus.focus({ preventScroll: true });
        }
      }
    }

    function report(button, ok) {
      const tip = button.nextElementSibling;
      clearTimeout(timers.get(button));
      button.removeAttribute("data-copied");
      button.removeAttribute("data-failed");
      let message = ok ? "Copied" : "Copy failed";
      if (message === lastMessage) message += "\\u00A0";
      lastMessage = message;
      if (tip) tip.textContent = "";
      void button.offsetWidth;
      button.setAttribute(ok ? "data-copied" : "data-failed", "");
      requestAnimationFrame(() => {
        if (tip) tip.textContent = message;
      });
      timers.set(button, setTimeout(() => {
        button.removeAttribute("data-copied");
        button.removeAttribute("data-failed");
        if (tip) tip.textContent = "";
      }, 2000));
    }

    async function copyTarget(button, target) {
      const text = target.matches("input, textarea") ? target.value : target.innerText.trim();
      if (!text) return;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
        } else if (!legacyCopy(text)) {
          throw new Error("Copy failed");
        }
        report(button, true);
        const kind = button.getAttribute("data-copy-kind") || "unknown";
        track("demo/copy-install/" + kind, "Copy install (" + kind + ")");
      } catch {
        try {
          if (legacyCopy(text)) {
            report(button, true);
            const kind = button.getAttribute("data-copy-kind") || "unknown";
            track("demo/copy-install/" + kind, "Copy install (" + kind + ")");
            return;
          }
        } catch (_) {}
        report(button, false);
      }
    }

    const dialog = document.getElementById("unmaze-install-dialog");

    if ("CommandEvent" in window) {
      document.addEventListener("command", (event) => {
        if (event.command === "--copy" && event.source && event.target) {
          copyTarget(event.source, event.target);
        }
      }, true);
    } else {
      document.addEventListener("click", (event) => {
        if (event.defaultPrevented) return;
        const button = event.target.closest('button[command="--copy"]');
        if (!button) return;
        const target = document.getElementById(button.getAttribute("commandfor") || "");
        if (target) copyTarget(button, target);
      });
    }

    if (!("commandForElement" in HTMLButtonElement.prototype)) {
      document.addEventListener("click", (event) => {
        if (event.defaultPrevented) return;
        const button = event.target.closest("button[commandfor][command]");
        if (!button) return;
        const cmd = button.getAttribute("command");
        const target = document.getElementById(button.getAttribute("commandfor") || "");
        if (!target || target.tagName !== "DIALOG") return;
        if (cmd === "show-modal" && !target.open) target.showModal();
        else if (cmd === "close" && target.open) target.close();
      });
    }

    if (dialog) {
      dialog.addEventListener("click", (event) => {
        if (event.target === dialog) dialog.close();
      });
      const openBtn = document.querySelector('button[commandfor="unmaze-install-dialog"][command="show-modal"]');
      if (openBtn) {
        openBtn.addEventListener("click", () => track("demo/install-open", "Open install dialog"));
      }
      const params = new URLSearchParams(window.location.search);
      if (params.get("install") === "1" && !dialog.open) {
        try {
          dialog.showModal();
          trackOnce("install-param", "demo/install-open/from-guide", "Open install dialog from guide link");
        } catch (_) {}
      }
    }

    document.addEventListener("click", (event) => {
      const themeBtn = event.target.closest("[data-theme-choice]");
      if (themeBtn) {
        const choice = themeBtn.getAttribute("data-theme-choice");
        if (choice) track("demo/theme/" + choice, "Switch theme (" + choice + ")");
      }
      const el = event.target.closest("[data-demo-event]");
      if (el) {
        const name = el.getAttribute("data-demo-event");
        if (name) track("demo/" + name, name);
      }
      if (event.target.closest(".concept-link, .concept-chip")) {
        trackOnce("concept", "demo/engage/concept", "Clicked concept term in demo");
      }
      const tab = event.target.closest(".arc-tab, .arc-sub-btn, .nav-btn");
      if (tab) {
        const txt = (tab.textContent || "").toLowerCase();
        if (txt.includes("tested end to end") || txt.includes("before vs after")) {
          trackOnce("e2e", "demo/engage/e2e", "Opened E2E section in demo");
        } else {
          trackOnce("step", "demo/engage/step", "Navigated demo step");
        }
      }
    });
  })();
  </script>
"""


def run_py(script: str, args: list[str]) -> None:
    cmd = [sys.executable, str(SCRIPTS_DIR / script), *args]
    res = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"{script} failed ({res.returncode}):\n{res.stdout}\n{res.stderr}")


def build_analytics_tags(
    umami_id: str | None,
    goatcounter: str | None,
    cf_beacon: str | None,
) -> str:
    tags: list[str] = []
    if umami_id and umami_id.strip():
        safe_id = html_lib.escape(umami_id.strip(), quote=True)
        tags.append(
            f'  <script defer src="https://cloud.umami.is/script.js" data-website-id="{safe_id}"></script>\n'
        )
    if goatcounter:
        endpoint = goatcounter.strip()
        if endpoint and not endpoint.startswith("http"):
            endpoint = f"https://{endpoint}.goatcounter.com/count"
        if endpoint:
            safe_ep = html_lib.escape(endpoint, quote=True)
            tags.append(
                f'  <script data-goatcounter="{safe_ep}" async src="https://gc.zgo.at/count.js"></script>\n'
            )
    if cf_beacon and cf_beacon.strip():
        safe_tok = html_lib.escape(cf_beacon.strip(), quote=True)
        tags.append(
            f'  <script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
            f'data-cf-beacon=\'{{"token": "{safe_tok}"}}\'></script>\n'
        )
    return "".join(tags)


def decorate_demo_html(
    html: str,
    active_id: str,
    prefix: str,
    *,
    umami_id: str | None = None,
    goatcounter: str | None = None,
    cf_beacon: str | None = None,
) -> str:
    active = next(d for d in DEMOS if d["id"] == active_id)
    analytics_tags = build_analytics_tags(umami_id, goatcounter, cf_beacon)
    canonical = f"{SITE_ORIGIN}/{active['path']}"
    seo_title = html_lib.escape(active["seo_title"], quote=True)
    json_ld = ""
    if not active["path"]:
        json_ld = (
            '  <script type="application/ld+json">'
            + json.dumps(
                {
                    "@context": "https://schema.org",
                    "@type": "SoftwareApplication",
                    "name": "unmaze",
                    "applicationCategory": "DeveloperApplication",
                    "operatingSystem": "macOS, Linux, Windows",
                    "description": active["og_desc"],
                    "url": SITE_ORIGIN + "/",
                    "downloadUrl": HOMEPAGE_REPO,
                    "codeRepository": HOMEPAGE_REPO,
                    "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                }
            ).replace("</", "<\\/")
            + "</script>\n"
        )
    og_meta = (
        f'  <link rel="canonical" href="{canonical}">\n'
        '  <meta name="robots" content="index, follow, max-image-preview:large">\n'
        f'  <meta property="og:url" content="{canonical}">\n'
        f'  <meta property="og:site_name" content="unmaze">\n'
        f"{json_ld}"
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
        f"{analytics_tags}"
        "</head>"
    )
    links = []
    for demo in DEMOS:
        href = f"{prefix}{demo['path']}" if demo["path"] else (prefix or "./")
        cls = "unmaze-demo-pill is-current" if demo["id"] == active_id else "unmaze-demo-pill"
        aria = ' aria-current="page"' if demo["id"] == active_id else ""
        links.append(
            f'<a class="{cls}" href="{href}"{aria} data-demo-event="switch/{demo["id"]}">{demo["label"]}</a>'
        )
    bar = (
        "<body>\n"
        '  <nav class="unmaze-demo-bar" aria-label="unmaze live demos">\n'
        '    <div class="unmaze-demo-bar-left">\n'
        '      <span class="unmaze-demo-tag">Live Demos</span>\n'
        f'      {"".join(links)}\n'
        "    </div>\n"
        '    <div class="unmaze-demo-bar-right">\n'
        f'      <a class="unmaze-demo-gh" href="{HOMEPAGE_REPO}" target="_blank" rel="noopener noreferrer" data-demo-event="click-github">GitHub</a>\n'
        '      <button type="button" class="unmaze-demo-cta" commandfor="unmaze-install-dialog" command="show-modal">Install for Claude Code →</button>\n'
        "    </div>\n"
        "  </nav>"
    )
    if "</head>" not in html or "<body>" not in html or "</body>" not in html:
        raise RuntimeError(f"Unexpected board HTML structure for demo `{active_id}`.")
    if re.search(r"<title>.*?</title>", html, flags=re.S):
        html = re.sub(r"<title>.*?</title>", lambda _m: f"<title>{seo_title}</title>", html, count=1, flags=re.S)
    else:
        html = html.replace("<head>", f"<head>\n  <title>{seo_title}</title>", 1)
    about = ABOUT_HTML if not active["path"] else ""
    return (
        html.replace("</head>", og_meta, 1)
        .replace("<body>", bar, 1)
        .replace("</body>", f"{about}{INSTALL_DIALOG_HTML}{DEMO_INTERACTION_JS}\n</body>", 1)
    )


ABOUT_HTML = f"""
  <section class="unmaze-about" aria-labelledby="unmaze-about-h">
    <h2 id="unmaze-about-h">What is unmaze?</h2>
    <p><strong>unmaze</strong> is a free, open-source <a href="https://claude.com/claude-code">Claude Code</a> plugin for reviewing AI-written pull requests. It turns any medium or large GitHub pull request, branch, or git diff into an interactive code review guide ordered by how the code was built, not alphabetically by file name.</p>
    <p>Each guide has a plain-language story and deploy risks up front, notes above tricky lines, clickable repo terms, GitHub checks and approvals, and verified coverage of every changed line. Optional end-to-end testing adds red-marked screenshots and GIFs as proof.</p>
    <p>Install it with <code>claude plugin marketplace add t10ko/unmaze</code> and <code>claude plugin install unmaze@unmaze-marketplace</code>. Source code and docs: <a href="{HOMEPAGE_REPO}">github.com/t10ko/unmaze</a>.</p>
  </section>
"""

def write_seo_files(out_dir: Path) -> None:
    """Write robots.txt and sitemap.xml so search engines can discover every demo page."""
    (out_dir / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {SITE_ORIGIN}/sitemap.xml\n", encoding="utf-8"
    )
    # Google Search Console ownership verification (HTML file method).
    (out_dir / GOOGLE_VERIFICATION_FILE).write_text(
        f"google-site-verification: {GOOGLE_VERIFICATION_FILE}\n", encoding="utf-8"
    )
    urls = "".join(
        f"  <url><loc>{SITE_ORIGIN}/{d['path']}</loc></url>\n" for d in DEMOS
    )
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}</urlset>\n",
        encoding="utf-8",
    )


def build_site(
    out_dir: Path,
    *,
    umami_id: str | None = None,
    goatcounter: str | None = None,
    cf_beacon: str | None = None,
) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    write_seo_files(out_dir)

    preview_src = ASSETS_DIR / "og-preview.png"
    if not preview_src.is_file():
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
            decorate_demo_html(
                fs_raw.read_text(encoding="utf-8"),
                "free-shipping",
                "./",
                umami_id=umami_id,
                goatcounter=goatcounter,
                cf_beacon=cf_beacon,
            ),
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
            decorate_demo_html(
                hono_raw.read_text(encoding="utf-8"),
                "hono-pr-5693",
                "../",
                umami_id=umami_id,
                goatcounter=goatcounter,
                cf_beacon=cf_beacon,
            ),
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
            decorate_demo_html(
                pay_raw.read_text(encoding="utf-8"),
                "payments",
                "../",
                umami_id=umami_id,
                goatcounter=goatcounter,
                cf_beacon=cf_beacon,
            ),
            encoding="utf-8",
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the static GitHub Pages live demo site.")
    parser.add_argument("--out-dir", default="_site", help="Directory to write the static site into")
    parser.add_argument(
        "--umami",
        default=os.environ.get("UNMAZE_UMAMI_ID", DEFAULT_UMAMI_WEBSITE_ID),
        help="Umami Cloud website ID (public demo site only)",
    )
    parser.add_argument(
        "--no-analytics",
        action="store_true",
        help="Omit all analytics tags (useful for offline local previews)",
    )
    parser.add_argument(
        "--goatcounter",
        default=os.environ.get("UNMAZE_GOATCOUNTER", ""),
        help="Optional GoatCounter site code or full count endpoint (public demo site only)",
    )
    parser.add_argument(
        "--cf-beacon",
        default=os.environ.get("UNMAZE_CF_BEACON", ""),
        help="Optional Cloudflare Web Analytics beacon token (public demo site only)",
    )
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir).resolve()
    umami_id = None if args.no_analytics else (args.umami or None)
    goatcounter = None if args.no_analytics else (args.goatcounter or None)
    cf_beacon = None if args.no_analytics else (args.cf_beacon or None)
    build_site(out_dir, umami_id=umami_id, goatcounter=goatcounter, cf_beacon=cf_beacon)
    print(f"✓ Live demo site written to: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
