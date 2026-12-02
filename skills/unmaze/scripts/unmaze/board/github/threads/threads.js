function openThreads() { return allThreads().filter((t) => !t.is_resolved); }
function allThreads() { return model.threads.concat(localThreads); }

// ---------- inline threads in the walkthrough ----------
let rowMap = null;
function buildRowMap() {
  rowMap = new Map();
  document.querySelectorAll(".hunk-card[data-path]").forEach((card) => {
    const pNew = card.dataset.path, pOld = card.dataset.oldPath || pNew;
    card.querySelectorAll(".diff-view .dl").forEach((row) => {
      const pn = row.dataset.pn, po = row.dataset.po;
      const put = (k) => { const a = rowMap.get(k); if (a) a.push(row); else rowMap.set(k, [row]); };
      if (pn) put(pNew + "|RIGHT|" + pn);
      if (po) put(pOld + "|LEFT|" + po);
    });
  });
}
function bestRow(t) {
  if (t.is_outdated || !t.line) return null;
  const rows = (rowMap.get(t.path + "|" + t.side + "|" + t.line) || []).filter((r) => !r.hidden);
  if (!rows.length) return null;
  const changed = rows.find((r) => r.classList.contains("dl-add") || r.classList.contains("dl-del"));
  return changed || rows[0];
}
function lineLabel(t) {
  const ln = t.line || t.original_line;
  if (!ln) return "file";
  return t.start_line && t.start_line !== ln ? "L" + t.start_line + "–" + ln : "L" + ln;
}
function threadEl(t, idx) {
  const first = t.comments[0] || {};
  const box = boardElement("gh-thread", {
    author: first.author || "someone", time: timeEl(first.created_at), line: lineLabel(t),
    replies: t.comments.length > 1 ? plural(t.comments.length - 1, "reply", "replies") : "",
    resolved: t.is_resolved, local: t.local, link: link(first.url, "Reply on GitHub ↗"),
    comments: t.comments.map((comment, index) => boardElement("gh-comment", {
      reply: index > 0, author: comment.author || "someone", time: index > 0 ? timeEl(comment.created_at) : null,
      body: renderBody(comment.body),
    })),
  });
  box.id = "gh-thread-" + idx;
  if (t.is_resolved) box.classList.add("is-resolved", "is-collapsed");
  if (t.local) box.classList.add("is-local");
  return box;
}
const placed = new Map(); // thread index -> element in the walkthrough
function renderThreads() {
  document.querySelectorAll(".gh-thread").forEach((n) => n.remove());
  document.querySelectorAll(".gh-nav-count").forEach((n) => n.remove());
  placed.clear();
  if (!rowMap) buildRowMap();
  const perPanel = new Map();
  allThreads().forEach((t, idx) => {
    if (t.is_file) return;
    const row = bestRow(t);
    if (!row) return;
    const node = threadEl(t, idx);
    row.after(node);
    placed.set(idx, node);
    if (!t.is_resolved) {
      const panel = row.closest(".step-panel");
      const pi = panel && panel.dataset.panelIndex;
      if (pi) perPanel.set(pi, (perPanel.get(pi) || 0) + 1);
    }
  });
  perPanel.forEach((n, pi) => {
    const btn = document.querySelector('.arc-subtab[data-panel-index="' + pi + '"]') ||
      document.querySelector('.arc-tab[data-panel-index="' + pi + '"]');
    if (!btn) return;
    const badge = el("span", "gh-nav-count", "💬 " + n);
    badge.title = plural(n, "open comment thread");
    btn.appendChild(badge);
  });
}
function jumpTo(idx) {
  const node = placed.get(idx);
  if (!node) return;
  dialog.close();
  const panel = node.closest(".step-panel");
  const pi = panel && panel.dataset.panelIndex;
  if (panel && panel.hidden && pi) {
    const btn = document.querySelector('.arc-subtab[data-panel-index="' + pi + '"]') ||
      document.querySelector('.arc-tab[data-panel-index="' + pi + '"]');
    if (btn) btn.click();
  }
  const card = node.closest("details.hunk-disclosure");
  if (card && !card.open) card.open = true;
  node.classList.remove("is-collapsed");
  setTimeout(() => {
    node.scrollIntoView({ block: "center", behavior: "smooth" });
    node.classList.remove("gh-thread-flash"); void node.offsetWidth; node.classList.add("gh-thread-flash");
  }, 60);
}

document.addEventListener("toggle", (e) => {
  if (e.target && e.target.matches && e.target.matches("details.hunk-disclosure")) { rowMap = null; }
}, true);
