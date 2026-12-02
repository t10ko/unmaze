// ---------- comment box on any line ----------
let addBtn = null;
function eligibleRow(row) {
  return row && row.matches(".diff-view .dl") && !row.classList.contains("dl-meta") && (row.dataset.pn || row.dataset.po);
}
function showAddButton(row) {
  if (!eligibleRow(row)) return;
  if (!addBtn) {
    addBtn = el("button", "gh-add-btn", "+");
    addBtn.type = "button";
    addBtn.dataset.ghAdd = "";
  }
  const ln = row.dataset.pn || row.dataset.po;
  addBtn.setAttribute("aria-label", "Comment on line " + ln);
  addBtn.title = "Comment on line " + ln;
  if (addBtn.parentNode !== row) row.prepend(addBtn);
}
function rowTarget(row) {
  const card = row.closest(".hunk-card");
  const isOldOnly = row.classList.contains("dl-del") || !row.dataset.pn;
  const side = isOldOnly ? "LEFT" : "RIGHT";
  const line = parseInt(side === "LEFT" ? row.dataset.po : row.dataset.pn, 10);
  const path = side === "LEFT" ? (card.dataset.oldPath || card.dataset.path) : card.dataset.path;
  const jump = row.querySelector(".row-pr-jump, .ln-link");
  return { path, line, side, url: jump ? jump.href : PR.url };
}
function postButton(scope) {
  const live = conn.state === "live";
  const offlineLabel = scope === "line" ? "Copy & open line on GitHub" : "Copy & open PR on GitHub";
  const label = live ? "Comment on GitHub" : offlineLabel;
  const button = boardElement("gh-post-button", { label });
  button.dataset.ghAction = (live ? "post-" : "copy-") + scope;
  return button;
}
function openComposer(row) {
  const next = row.nextElementSibling;
  if (next && next.classList.contains("gh-composer")) { next.querySelector("textarea").focus(); return; }
  const tgt = rowTarget(row);
  const box = boardElement("gh-line-composer", {
    heading: "Comment on " + (tgt.side === "LEFT" ? "removed line " : "line ") + tgt.line + " · " + tgt.path,
    postButton: postButton("line"), offline: conn.state !== "live",
  });
  Object.assign(box.dataset, { path: tgt.path, line: String(tgt.line), side: tgt.side, url: tgt.url });
  const ta = box.querySelector("textarea");
  ta.setAttribute("aria-label", "Comment on line " + tgt.line);
  row.after(box);
  ta.focus();
}
function setMsg(container, text, kind) {
  const m = container.querySelector('.gh-msg[role="status"]');
  if (!m) return;
  m.textContent = text;
  m.className = "gh-msg" + (kind ? " is-" + kind : "");
}
async function copyAndOpen(text, url, container, ta) {
  let copied = false;
  try { await navigator.clipboard.writeText(text); copied = true; } catch (_) {}
  if (!copied && ta) { ta.focus(); ta.select(); }
  const target = safeUrl(url) || safeUrl(PR.url);
  if (target) window.open(target, "_blank", "noopener");
  setMsg(container, copied
    ? "Copied. Paste it into the comment box on the GitHub page that just opened."
    : "Press ⌘C / Ctrl+C to copy your text, then paste it on the GitHub page that just opened.", "ok");
}

function hideAddButton() {
  if (addBtn && addBtn.parentNode) addBtn.remove();
}
document.addEventListener("mouseover", (e) => {
  const row = e.target.closest && e.target.closest(".diff-view .dl");
  if (row) showAddButton(row);
  else if (!(addBtn && document.activeElement === addBtn)) hideAddButton();
});
document.addEventListener("mouseout", (e) => {
  if (!e.relatedTarget && !(addBtn && document.activeElement === addBtn)) hideAddButton();
});
document.addEventListener("focusin", (e) => {
  const row = e.target.closest && e.target.closest(".diff-view .dl");
  if (row) showAddButton(row);
});
