const conceptDialog = document.getElementById("concept-dialog");
const conceptTitle = document.getElementById("concept-modal-title");
const conceptBody = document.getElementById("concept-modal-body");

function openConceptModal(conceptId) {
  const tpl = document.getElementById(`concept-tpl-${conceptId}`);
  if (!tpl || !conceptDialog || typeof conceptDialog.showModal !== "function") return;
  conceptTitle.textContent = tpl.getAttribute("data-term") || "Concept";
  conceptBody.replaceChildren(tpl.content.cloneNode(true));
  conceptDialog.showModal();
}

document.addEventListener("click", (event) => {
  // Concept Modal trigger
  const conceptBtn = event.target.closest("[data-concept]");
  if (conceptBtn) {
    openConceptModal(conceptBtn.getAttribute("data-concept"));
    return;
  }
});
