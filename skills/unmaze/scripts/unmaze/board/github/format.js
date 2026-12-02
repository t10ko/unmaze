// ---------- small helpers ----------
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = String(text);
  return n;
}
function safeUrl(u) { return typeof u === "string" && /^https:\/\//.test(u) ? u : null; }
function link(href, text, cls) {
  if (!safeUrl(href)) return null;
  const a = el("a", cls || "gh-link", text);
  a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer";
  return a;
}
function ago(iso) {
  const t = Date.parse(iso || "");
  if (!isFinite(t)) return "";
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60); if (m < 60) return m + " min ago";
  const h = Math.round(m / 60); if (h < 48) return h + " h ago";
  const d = Math.round(h / 24); if (d < 60) return d + " days ago";
  return new Date(t).toLocaleDateString();
}
function absTime(iso) {
  const t = Date.parse(iso || "");
  return isFinite(t) ? new Date(t).toLocaleString() : "";
}
function timeEl(iso) {
  const s = el("span", "gh-time", ago(iso));
  const abs = absTime(iso); if (abs) s.title = abs;
  return s;
}
function plural(n, one, many) { return n + " " + (n === 1 ? one : (many || one + "s")); }
const STATE_LABEL = { APPROVED: "approved", CHANGES_REQUESTED: "changes requested", COMMENTED: "commented", DISMISSED: "dismissed" };
const STATE_CLASS = { APPROVED: "gh-ok", CHANGES_REQUESTED: "gh-bad", COMMENTED: "gh-muted", DISMISSED: "gh-muted" };

// Comment bodies are Markdown written by people: render a small, safe subset with DOM nodes only.
function inlineMd(text, parent) {
  const re = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|\[([^\]\n]+)\]\((https:\/\/[^)\s]+)\)|(https:\/\/[^\s<>()]+)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) parent.appendChild(document.createTextNode(text.slice(last, m.index)));
    if (m[1]) parent.appendChild(el("code", null, m[1].slice(1, -1)));
    else if (m[2]) parent.appendChild(el("strong", null, m[2].slice(2, -2)));
    else if (m[3]) parent.appendChild(link(m[4], m[3], ""));
    else if (m[5]) parent.appendChild(link(m[5], m[5], ""));
    last = re.lastIndex;
  }
  if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
}
function renderBody(raw) {
  const box = el("span", "gh-body");
  const text = String(raw || "").replace(/\r\n?/g, "\n").trim();
  if (!text) { box.appendChild(el("span", "gh-p gh-muted", "(no text)")); return box; }
  const parts = text.split(/```([^\n`]*)\n([\s\S]*?)(?:```|$)/g);
  for (let i = 0; i < parts.length; i += 3) {
    const prose = parts[i];
    if (prose && prose.trim()) {
      prose.split(/\n{2,}/).forEach((para) => {
        const p = el("span", "gh-p");
        const lines = para.split("\n");
        lines.forEach((ln, j) => {
          inlineMd(ln.replace(/^\s*[-*]\s+/, "• ").replace(/^#{1,6}\s+/, ""), p);
          if (j < lines.length - 1) p.appendChild(document.createElement("br"));
        });
        box.appendChild(p);
      });
    }
    if (i + 2 < parts.length) {
      const lang = (parts[i + 1] || "").trim();
      if (lang === "suggestion") box.appendChild(el("span", "gh-code-label", "Suggested change"));
      box.appendChild(el("span", "gh-code-block", parts[i + 2].replace(/\n$/, "")));
    }
  }
  return box;
}
