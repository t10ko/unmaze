const zoomDialog = document.getElementById("zoom-dialog");
const zoomStage = document.getElementById("zoom-stage");
const zoomCaption = document.getElementById("zoom-caption");

function openCompareZoom(card) {
  if (!card || !zoomDialog || typeof zoomDialog.showModal !== "function") return;
  const clone = card.cloneNode(true);
  clone.querySelectorAll(".vis-cmp-zoom, .vis-step-jump").forEach((el) => el.remove());
  clone.querySelectorAll(".vis-cmp-range").forEach((r) => {
    if (typeof syncCompareRange === "function") syncCompareRange(r);
  });
  const titleEl = card.querySelector(".vis-compare-head .vis-badge");
  zoomDialog.classList.add("is-compare-zoom");
  zoomStage.replaceChildren(clone);
  zoomCaption.textContent = titleEl ? titleEl.textContent : "Before vs after";
  zoomDialog.showModal();
}

document.addEventListener("click", (event) => {
  // Unified Before vs After Zoom Modal
  const cmpZoomBtn = event.target.closest(".vis-cmp-zoom");
  if (cmpZoomBtn) {
    openCompareZoom(cmpZoomBtn.closest(".vis-compare-card"));
    return;
  }

  // Visual Zoom Modal (standalone screenshots, single panes in split mode, E2E GIFs)
  const zoomStageEl = event.target.closest(".visual-card .visual-stage");
  if (zoomStageEl && zoomDialog && typeof zoomDialog.showModal === "function") {
    const card = zoomStageEl.closest(".visual-card");
    const cap = card && card.querySelector(".visual-caption");
    const isComposite = Boolean(card && card.getAttribute("data-composite-compare") === "true");
    zoomDialog.classList.toggle("is-compare-zoom", isComposite);
    const nodes = Array.from(zoomStageEl.childNodes).map((n) => n.cloneNode(true));
    if (isComposite && card) {
      card.querySelectorAll('[data-composite-tag="true"]').forEach((lbl) => nodes.push(lbl.cloneNode(true)));
    }
    zoomStage.replaceChildren(...nodes);
    zoomCaption.textContent = cap ? cap.textContent : "Visual Reference";
    const key = card && card.querySelector(".vis-cmp-captions, .mark-key");
    if (key) zoomCaption.append(key.cloneNode(true));
    zoomDialog.showModal();
    return;
  }
});
