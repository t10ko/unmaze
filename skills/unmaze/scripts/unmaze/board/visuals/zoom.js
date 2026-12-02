const zoomDialog = document.getElementById("zoom-dialog");
const zoomStage = document.getElementById("zoom-stage");
const zoomCaption = document.getElementById("zoom-caption");

document.addEventListener("click", (event) => {
  // Visual Zoom Modal
  const zoomStageEl = event.target.closest(".visual-card .visual-stage");
  if (zoomStageEl && zoomDialog && typeof zoomDialog.showModal === "function") {
    const card = zoomStageEl.closest(".visual-card");
    const stage = zoomStageEl;
    const cap = card && card.querySelector(".visual-caption");
    if (stage) {
      zoomStage.replaceChildren(...Array.from(stage.childNodes).map((n) => n.cloneNode(true)));
      zoomCaption.textContent = cap ? cap.textContent : "Visual Reference";
      zoomDialog.showModal();
    }
    return;
  }
});
