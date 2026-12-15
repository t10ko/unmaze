// Interactive Before vs After compare cards: accessible native range slider + mode switch.
function syncCompareRange(range) {
  if (!range) return;
  const card = range.closest(".vis-compare-card");
  if (!card) return;
  const val = Math.max(0, Math.min(100, Number(range.value || 50)));
  card.style.setProperty("--cmp-pos", `${val}%`);
  range.setAttribute("aria-valuetext", `${val}% Before, ${100 - val}% After`);
}

function setCompareMode(card, mode) {
  if (!card) return;
  const next = mode === "split" ? "split" : "slider";
  card.setAttribute("data-compare-mode", next);
  card.querySelectorAll(".vis-cmp-mode[data-set-mode]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-set-mode") === next));
  });
  const gallery = card.closest(".vis-gallery");
  if (gallery && typeof syncGalleryHeight === "function") {
    syncGalleryHeight(gallery, Number(gallery.getAttribute("data-active") || "0"));
  }
}

document.querySelectorAll(".vis-cmp-range").forEach(syncCompareRange);

document.addEventListener("input", (event) => {
  const range = event.target && event.target.closest && event.target.closest(".vis-cmp-range");
  if (range) syncCompareRange(range);
});

document.addEventListener("click", (event) => {
  const modeBtn = event.target.closest(".vis-cmp-mode[data-set-mode]");
  if (!modeBtn) return;
  const card = modeBtn.closest(".vis-compare-card");
  if (card) setCompareMode(card, modeBtn.getAttribute("data-set-mode"));
});
