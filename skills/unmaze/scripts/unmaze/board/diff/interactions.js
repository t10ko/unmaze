function setHoveredHighlight(hlId) {
  document.querySelectorAll(".is-hl-hover").forEach((el) => {
    const eid = el.getAttribute("data-hl-id") || el.getAttribute("data-hl-trigger");
    if (eid !== hlId) el.classList.remove("is-hl-hover");
  });
  if (hlId) {
    document.querySelectorAll(`[data-hl-id="${hlId}"], [data-hl-trigger="${hlId}"]`).forEach((el) => {
      el.classList.add("is-hl-hover");
    });
  }
}

document.addEventListener("pointerover", (event) => {
  const hlEl = event.target.closest("[data-hl-id], [data-hl-trigger]");
  const hlId = hlEl ? (hlEl.getAttribute("data-hl-id") || hlEl.getAttribute("data-hl-trigger")) : "";
  setHoveredHighlight(hlId);
});

document.addEventListener("pointerout", (event) => {
  const hlEl = event.target.closest("[data-hl-id], [data-hl-trigger]");
  if (!hlEl) return;
  const related = event.relatedTarget && event.relatedTarget.closest
    ? event.relatedTarget.closest("[data-hl-id], [data-hl-trigger]")
    : null;
  if (!related) setHoveredHighlight("");
});

document.addEventListener("click", (event) => {
  // Code notes show their title; clicking it opens the explanation
  const noteHead = event.target.closest(".hl-note-head");
  if (noteHead) {
    const note = noteHead.closest(".hl-note");
    const open = note.classList.toggle("is-open");
    noteHead.setAttribute("aria-expanded", String(open));
    return;
  }

  // Per-card "Hide notes" / "Show notes" toggle for inline code notes
  const notesBtn = event.target.closest("[data-notes-toggle]");
  if (notesBtn) {
    const card = notesBtn.closest(".hunk-card");
    if (card) {
      const hidden = card.classList.toggle("notes-hidden");
      notesBtn.setAttribute("aria-pressed", String(hidden));
      notesBtn.textContent = hidden
        ? notesBtn.getAttribute("data-show-label")
        : notesBtn.getAttribute("data-hide-label");
    }
    return;
  }

  // Toggle "Diff" vs "File at this step" timeline snapshot
  const snapBtn = event.target.closest(".snapshot-toggle-btn");
  if (snapBtn) {
    const card = snapBtn.closest(".hunk-card");
    const diffView = card && card.querySelector(".diff-view");
    const snapView = card && card.querySelector(".snapshot-view");
    if (diffView && snapView) {
      const showingSnap = !snapView.hidden;
      snapView.hidden = showingSnap;
      diffView.hidden = !showingSnap;
      snapBtn.setAttribute("aria-pressed", String(!showingSnap));
    }
    return;
  }

  // Expandable before / after context lines
  const ctxBtn = event.target.closest(".ctx-bar .ctx-btn");
  if (ctxBtn) {
    const bar = ctxBtn.closest(".ctx-bar");
    const card = ctxBtn.closest(".hunk-card");
    if (!bar || !card) return;

    const dir = ctxBtn.getAttribute("data-dir");
    const total = Number(bar.getAttribute("data-total") || "0");
    let shown = Number(bar.getAttribute("data-shown") || "0");
    const isMore = ctxBtn.classList.contains("ctx-more-btn");

    shown = isMore ? Math.min(total, shown + EXPAND_STEP) : 0;
    bar.setAttribute("data-shown", String(shown));

    if (dir === "before") {
      const rows = card.querySelectorAll("[data-before-idx]");
      const revealFrom = total - shown;
      rows.forEach((row) => {
        row.hidden = Number(row.getAttribute("data-before-idx")) < revealFrom;
      });
    } else {
      const rows = card.querySelectorAll("[data-after-idx]");
      rows.forEach((row) => {
        row.hidden = Number(row.getAttribute("data-after-idx")) >= shown;
      });
    }

    const moreBtn = bar.querySelector(".ctx-more-btn");
    const lessBtn = bar.querySelector(".ctx-less-btn");
    const remaining = total - shown;
    if (moreBtn) {
      if (remaining > 0) {
        const nextChunk = Math.min(EXPAND_STEP, remaining);
        const arrow = dir === "before" ? "↑" : "↓";
        const where = dir === "before" ? "above" : "below";
        moreBtn.textContent = shown > 0
          ? `${arrow} Show ${nextChunk} more ${where}`
          : `${arrow} Show ${nextChunk} lines ${where}`;
        moreBtn.hidden = false;
      } else {
        moreBtn.hidden = true;
      }
    }
    if (lessBtn) lessBtn.hidden = shown === 0;
  }
});
