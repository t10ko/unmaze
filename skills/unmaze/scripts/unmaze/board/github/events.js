document.addEventListener("click", async (e) => {
  const t = e.target;
  if (!t || !t.closest) return;
  const opener = t.closest("[data-gh-open]");
  if (opener) { openDialog(opener.dataset.ghOpen); return; }
  if (t.closest("[data-gh-add]")) { e.preventDefault(); const row = t.closest(".dl"); if (row) openComposer(row); return; }
  const toggle = t.closest("[data-gh-toggle]");
  if (toggle) {
    const th = toggle.closest(".gh-thread");
    const collapsed = th.classList.toggle("is-collapsed");
    toggle.textContent = collapsed ? "Show" : "Hide";
    toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
    return;
  }
  const jump = t.closest("[data-gh-jump]");
  if (jump) { jumpTo(parseInt(jump.dataset.ghJump, 10)); return; }
  if (t.closest("[data-gh-close]")) { dialog.close(); return; }
  const wide = t.closest("[data-gh-wide]");
  if (wide) { setWide(!dialog.classList.contains("is-wide")); return; }
  const act = t.closest("[data-gh-action]");
  if (act) {
    const a = act.dataset.ghAction;
    if (a === "connect") { connect(true); return; }
    if (a === "refresh") { if (conn.mcp) { try { await conn.mcp.invalidate(SERVER); } catch (_) {} } return; }
    if (a === "permissions") {
      try { const perms = await window.claude.use("permissions"); if (perms) { await perms.manage(); connect(false); } }
      catch (_) { const box = act.closest(".gh-box"); if (box) box.appendChild(el("p", "gh-sec-note", "Open the board's Permissions menu in claude.ai and turn GitHub back on.")); }
      return;
    }
    const box = act.closest(".gh-composer");
    if (a === "cancel" && box) { box.remove(); return; }
    if (a === "copy-line" && box) { copyAndOpen(box.querySelector("textarea").value, box.dataset.url, box, box.querySelector("textarea")); return; }
    if (a === "post-line" && box) { postLine(box); return; }
    const gen = act.closest(".gh-general");
    if (a === "copy-general" && gen) { copyAndOpen(gen.querySelector("textarea").value, PR.url, gen, gen.querySelector("textarea")); return; }
    if (a === "post-general" && gen) { postGeneral(gen); return; }
  }
  // Touch screens: tapping a line shows its "+" button.
  const row = t.closest(".diff-view .dl");
  if (row && !t.closest("a")) showAddButton(row);
});

setInterval(() => { renderHeader(); }, 60000);

buildRowMap();
renderThreads();
renderHeader();
connect(false);
watchSnapshotDoc();
