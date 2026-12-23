// Before vs after cards: a native range slider, side by side, or one side alone.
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
  const next = ["split", "before", "after"].includes(mode) ? mode : "slider";
  card.setAttribute("data-compare-mode", next);
  card.querySelectorAll(".vis-cmp-mode[data-set-mode]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-set-mode") === next));
  });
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
  if (!card) return;
  setCompareMode(card, modeBtn.getAttribute("data-set-mode"));
  if (card.closest("#zoom-stage")) layoutZoom();
});
