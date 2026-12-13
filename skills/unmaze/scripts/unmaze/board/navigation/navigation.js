const supportsUntilFound = "onbeforematch" in HTMLElement.prototype;

const shell = document.getElementById("arc-shell");
const railToggle = document.getElementById("rail-toggle");
const panels = Array.from(document.querySelectorAll(".step-panel"));
const topTabs = Array.from(document.querySelectorAll(".arc-tab"));
const subTabs = Array.from(document.querySelectorAll(".arc-subtab"));
const chapterBoxes = Array.from(document.querySelectorAll(".arc-chapter"));

let guidedMode = supportsUntilFound;
let activeIndex = 0;
let forcedOutsideIndex = -1;
const panelEnabled = panels.map(() => true);

function findAdjacentEnabled(fromIdx, dir) {
  for (let i = fromIdx + dir; i >= 0 && i < panels.length; i += dir) {
    if (panelEnabled[i]) return i;
  }
  return -1;
}

function syncPanelVisibility() {
  panels.forEach((panel, idx) => {
    const banner = panel.querySelector(".outside-filter-banner");
    if (banner) banner.hidden = !(idx === forcedOutsideIndex && !panelEnabled[idx]);

    if (guidedMode) {
      if (idx === activeIndex) panel.removeAttribute("hidden");
      else if (panelEnabled[idx]) panel.setAttribute("hidden", "until-found");
      else panel.setAttribute("hidden", "");
    } else {
      if (panelEnabled[idx] || idx === forcedOutsideIndex) panel.removeAttribute("hidden");
      else panel.setAttribute("hidden", "");
    }
  });
}

function activatePanel(index, scroll = true, allowOutside = false, options = {}) {
  if (index < 0 || index >= panels.length) return;
  if (!panelEnabled[index] && !allowOutside) return;
  const { fromUrl = false, push = true } = options;
  forcedOutsideIndex = (!panelEnabled[index] && allowOutside) ? index : -1;
  activeIndex = index;
  const activePanel = panels[index];
  const activeChapterId = activePanel.getAttribute("data-chapter-id") || "";

  syncPanelVisibility();

  // Sync Arc top-level tabs & chapters
  chapterBoxes.forEach((box) => {
    const cid = box.getAttribute("data-chapter-box");
    box.classList.toggle("is-open", cid === activeChapterId);
  });

  topTabs.forEach((tab) => {
    const tabChapter = tab.getAttribute("data-chapter-id");
    const tabPanelIdx = Number(tab.getAttribute("data-panel-index"));
    const isCurrent = tabChapter ? tabChapter === activeChapterId : tabPanelIdx === index;
    const isDone = !isCurrent && !tab.classList.contains("arc-tab-muted") && tabPanelIdx < index;
    tab.classList.toggle("is-active", isCurrent);
    tab.classList.toggle("is-done", isDone);
    if (tabPanelIdx === index && !tabChapter) tab.setAttribute("aria-current", "step");
    else tab.removeAttribute("aria-current");
  });

  subTabs.forEach((sub) => {
    const subIdx = Number(sub.getAttribute("data-panel-index"));
    const isCur = subIdx === index;
    sub.classList.toggle("is-active", isCur);
    sub.classList.toggle("is-done", !isCur && subIdx < index);
    if (isCur) sub.setAttribute("aria-current", "step");
    else sub.removeAttribute("aria-current");
  });

  if (typeof updateDocumentTitle === "function") updateDocumentTitle(index);
  if (!fromUrl && typeof syncUrlState === "function") syncUrlState(push);

  if (scroll) {
    if (guidedMode) window.scrollTo({ top: 0, behavior: "smooth" });
    else activePanel.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

function updateNavButtons(isFiltered) {
  panels.forEach((panel, idx) => {
    const prevBtn = panel.querySelector('[data-nav-dir="prev"]');
    if (prevBtn) {
      const prevIdx = findAdjacentEnabled(idx, -1);
      const targetPrev = prevIdx !== -1 ? prevIdx : 0;
      prevBtn.setAttribute("data-goto-index", String(targetPrev));
      prevBtn.textContent = targetPrev === 0 ? "← Overview" : "← Previous";
    }

    if (idx === 0) {
      const startBtn = document.getElementById("overview-start-btn");
      if (startBtn) {
        const firstEn = findAdjacentEnabled(0, 1);
        if (firstEn === -1) {
          startBtn.setAttribute("aria-disabled", "true");
          startBtn.classList.add("is-filter-disabled");
          startBtn.textContent = "No steps match filter";
        } else {
          startBtn.removeAttribute("aria-disabled");
          startBtn.classList.remove("is-filter-disabled");
          startBtn.setAttribute("data-goto-index", String(firstEn));
          startBtn.textContent = isFiltered
            ? `Start Filtered Review (Step ${firstEn}) →`
            : (startBtn.getAttribute("data-default-label") || "Start Review →");
        }
      }
      return;
    }

    const nextWrap = panel.querySelector(".step-next-wrap");
    if (!nextWrap) return;
    const nextIdx = findAdjacentEnabled(idx, 1);
    if (nextIdx === -1) {
      nextWrap.replaceChildren(boardFragment("nav-done", {
        label: isFiltered ? "✓ Filtered slice complete" : "✓ Review complete",
      }));
    } else {
      const isMech = panels[nextIdx].id === "step-mechanical";
      let lbl = panels[nextIdx].dataset.nextLabel || "";
      if (!lbl && !isFiltered && nextIdx === idx + 1) {
        const origBtn = nextWrap.querySelector("[data-default-label]");
        lbl = origBtn ? origBtn.getAttribute("data-default-label") : "";
      }
      if (!lbl) {
        if (isMech) {
          lbl = "Appendix →";
        } else {
          const h2 = panels[nextIdx].querySelector(".step-title");
          lbl = `Next: Step ${nextIdx}${h2 ? " · " + h2.textContent : ""} →`;
        }
      }
      const btn = boardElement("nav-next", { label: lbl });
      if (!isMech) btn.classList.add("nav-btn-primary");
      btn.setAttribute("data-goto-index", String(nextIdx));
      if (!isFiltered && nextIdx === idx + 1) btn.setAttribute("data-default-label", lbl);
      nextWrap.replaceChildren(btn);
    }
  });
}

function setGuidedMode(enabled, options = {}) {
  guidedMode = enabled;
  activatePanel(activeIndex, false, forcedOutsideIndex === activeIndex, options);
}

railToggle.addEventListener("click", () => {
  const collapsed = shell.classList.toggle("is-rail-collapsed");
  railToggle.setAttribute("aria-expanded", String(!collapsed));
});

document.getElementById("steps-main").addEventListener("beforematch", (event) => {
  const matched = event.target.closest(".step-panel");
  if (!matched) return;
  const idx = Number(matched.getAttribute("data-panel-index"));
  if (!Number.isNaN(idx) && panelEnabled[idx]) activatePanel(idx, false);
});

document.addEventListener("click", (event) => {
  // Sidebar tabs & subtabs (respect aria-disabled="true")
  const navItem = event.target.closest("[data-panel-index]");
  if (navItem && (navItem.classList.contains("arc-tab") || navItem.classList.contains("arc-subtab"))) {
    if (navItem.getAttribute("aria-disabled") === "true") return;
    activatePanel(Number(navItem.getAttribute("data-panel-index")), true);
    return;
  }

  // Step jump buttons
  const idxBtn = event.target.closest("[data-goto-index]");
  if (idxBtn) {
    if (idxBtn.getAttribute("aria-disabled") === "true") return;
    if (conceptDialog && conceptDialog.open) conceptDialog.close();
    activatePanel(Number(idxBtn.getAttribute("data-goto-index")), true);
    return;
  }
  const stepBtn = event.target.closest("[data-goto-step]");
  if (stepBtn) {
    if (conceptDialog && conceptDialog.open) conceptDialog.close();
    const targetId = stepBtn.getAttribute("data-goto-step");
    const idx = panels.findIndex((p) => p.getAttribute("data-step-id") === targetId);
    if (idx !== -1) activatePanel(idx, true, true);
    return;
  }
});
