applyScopeFilter();
setGuidedMode(supportsUntilFound);

for (const dlg of [conceptDialog, zoomDialog]) {
  if (dlg) {
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg) dlg.close();
    });
  }
}

document.addEventListener("keydown", (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  if ((conceptDialog && conceptDialog.open) || (zoomDialog && zoomDialog.open)) return;
  const tag = (event.target && event.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA") return;
  if ((event.key === "Enter" || event.key === " ") && event.target.matches && event.target.matches(".visual-card .visual-stage")) {
    event.preventDefault();
    event.target.click();
    return;
  }
  if (event.key === "]") {
    const nxt = findAdjacentEnabled(activeIndex, 1);
    if (nxt !== -1) activatePanel(nxt, true);
  } else if (event.key === "[") {
    const prv = findAdjacentEnabled(activeIndex, -1);
    if (prv !== -1) activatePanel(prv, true);
  }
});
