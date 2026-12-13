const supportsNativePopover = Object.hasOwn(HTMLElement.prototype, "popover");

// Scope Filter Controls
const scopeBtn = document.getElementById("scope-filter-btn");
const scopePopover = document.getElementById("scope-filter-popover");
const scopeTriggerText = document.getElementById("scope-trigger-text");
const scopeTriggerBadge = document.getElementById("scope-trigger-badge");
const scopeResetTop = document.getElementById("scope-reset-top");
const scopeSelectAll = document.getElementById("scope-select-all");
const surfaceCbs = Array.from(document.querySelectorAll(".scope-surface-cb"));
const areaCbs = Array.from(document.querySelectorAll(".scope-area-cb"));

function applyScopeFilter(options = {}) {
  const { fromUrl = false } = options;
  const checkedAreas = new Set(
    areaCbs.filter((cb) => cb.checked).map((cb) => cb.getAttribute("data-area-id"))
  );
  const isFiltered = checkedAreas.size < areaCbs.length;

  // Sync parent surface tri-state checkboxes
  const fullyCheckedSurfaces = [];
  surfaceCbs.forEach((scb) => {
    const sid = scb.getAttribute("data-surface-id");
    const children = areaCbs.filter((acb) => acb.getAttribute("data-surface-id") === sid);
    const checkedCount = children.filter((acb) => acb.checked).length;
    scb.checked = children.length > 0 && checkedCount === children.length;
    scb.indeterminate = checkedCount > 0 && checkedCount < children.length;
    if (scb.checked) fullyCheckedSurfaces.push(scb.getAttribute("data-surface-label") || sid);
  });

  // Compute panel enablement & per-card visibility inside mixed panels
  panels.forEach((panel, idx) => {
    if (idx === 0) {
      panelEnabled[0] = true;
      return;
    }
    const rawAreas = (panel.getAttribute("data-area-ids") || "").split(",").filter(Boolean);
    const enabled = rawAreas.some((aid) => checkedAreas.has(aid));
    panelEnabled[idx] = enabled;

    const cards = Array.from(panel.querySelectorAll(".hunk-card[data-area-id]"));
    const filterBar = panel.querySelector(".filtered-cards-bar");
    if (enabled && isFiltered && cards.length > 1) {
      const unmatched = cards.filter((c) => !checkedAreas.has(c.getAttribute("data-area-id")));
      if (unmatched.length > 0 && unmatched.length < cards.length) {
        const showAllInStep = panel.getAttribute("data-show-unmatched") === "true";
        cards.forEach((c) => {
          const match = checkedAreas.has(c.getAttribute("data-area-id"));
          c.classList.toggle("is-card-filtered", !match && !showAllInStep);
        });
        if (filterBar) {
          const msg = filterBar.querySelector(".filtered-cards-msg");
          const tgl = filterBar.querySelector(".filtered-cards-toggle");
          const noun = unmatched.length === 1 ? "1 file" : `${unmatched.length} files`;
          if (msg) msg.textContent = `${noun} in this step outside active area filter`;
          if (tgl) tgl.textContent = showAllInStep ? "Hide filtered files" : "Show anyway";
          filterBar.hidden = false;
        }
      } else {
        cards.forEach((c) => c.classList.remove("is-card-filtered"));
        if (filterBar) filterBar.hidden = true;
      }
    } else {
      cards.forEach((c) => c.classList.remove("is-card-filtered"));
      if (filterBar) filterBar.hidden = true;
    }
  });

  // Sync Arc subtabs & chapterless top tabs
  subTabs.forEach((sub) => {
    const pIdx = Number(sub.getAttribute("data-panel-index"));
    const en = panelEnabled[pIdx];
    sub.classList.toggle("is-filter-disabled", !en);
    if (!en) sub.setAttribute("aria-disabled", "true");
    else sub.removeAttribute("aria-disabled");
  });

  topTabs.forEach((tab) => {
    if (tab.classList.contains("arc-chapter-btn")) return;
    const pIdx = Number(tab.getAttribute("data-panel-index"));
    if (pIdx === 0) return;
    const en = panelEnabled[pIdx];
    tab.classList.toggle("is-filter-disabled", !en);
    if (!en) tab.setAttribute("aria-disabled", "true");
    else tab.removeAttribute("aria-disabled");
  });

  // Sync Chapters (`Chapter 1`, `Chapter 2`, ...) & Overview chapter rows
  chapterBoxes.forEach((box) => {
    const cid = box.getAttribute("data-chapter-box");
    const subs = Array.from(box.querySelectorAll(".arc-subtab"));
    const enabledSubs = subs.filter((s) => panelEnabled[Number(s.getAttribute("data-panel-index"))]);
    const chDisabled = enabledSubs.length === 0;
    box.classList.toggle("is-filter-disabled", chDisabled);

    const chBtn = box.querySelector(".arc-chapter-btn");
    if (chBtn) {
      if (chDisabled) {
        chBtn.setAttribute("aria-disabled", "true");
      } else {
        chBtn.removeAttribute("aria-disabled");
        chBtn.setAttribute("data-panel-index", enabledSubs[0].getAttribute("data-panel-index"));
      }
    }

    const pill = box.querySelector(".arc-match-pill");
    if (pill) {
      pill.hidden = !isFiltered;
      pill.textContent = `${enabledSubs.length}/${subs.length}`;
    }

    const ovRow = document.querySelector(`[data-overview-chapter="${cid}"]`);
    if (ovRow) {
      ovRow.classList.toggle("is-filter-disabled", chDisabled);
      const jumpBtn = ovRow.querySelector("[data-goto-chapter]");
      if (jumpBtn) {
        if (chDisabled) jumpBtn.setAttribute("aria-disabled", "true");
        else {
          jumpBtn.removeAttribute("aria-disabled");
          jumpBtn.setAttribute("data-goto-index", enabledSubs[0].getAttribute("data-panel-index"));
        }
      }
    }
  });

  document.querySelectorAll("[data-overview-step]").forEach((btn) => {
    const pIdx = Number(btn.getAttribute("data-overview-step"));
    const en = Boolean(panelEnabled[pIdx]);
    btn.classList.toggle("is-filter-disabled", !en);
    if (!en) btn.setAttribute("aria-disabled", "true");
    else btn.removeAttribute("aria-disabled");
  });

  document.querySelectorAll("[data-overview-step-row]").forEach((row) => {
    const pIdx = Number(row.getAttribute("data-overview-step-row"));
    row.classList.toggle("is-filter-disabled", !panelEnabled[pIdx]);
  });

  // Update Top-Bar Filter Trigger Pill & Reset Button
  let enabledMainSteps = 0;
  for (let i = 1; i <= TOTAL_MAIN_STEPS; i += 1) {
    if (panelEnabled[i]) enabledMainSteps += 1;
  }
  scopeBtn.classList.toggle("is-filtered", isFiltered);
  scopeResetTop.hidden = !isFiltered;
  scopeTriggerBadge.textContent = `${enabledMainSteps}/${TOTAL_MAIN_STEPS} steps`;

  if (!isFiltered) {
    scopeTriggerText.textContent = "Filter by Area: All";
  } else if (checkedAreas.size === 0) {
    scopeTriggerText.textContent = "Filter: None selected";
  } else if (checkedAreas.size === 1) {
    const singleCb = areaCbs.find((cb) => cb.checked);
    scopeTriggerText.textContent = `Filter: ${singleCb ? singleCb.getAttribute("data-area-label") : "1 area"}`;
  } else if (
    fullyCheckedSurfaces.length === 1 &&
    areaCbs.filter((cb) => cb.checked).every((cb) => {
      const s = surfaceCbs.find((x) => x.getAttribute("data-surface-id") === cb.getAttribute("data-surface-id"));
      return s && s.checked;
    })
  ) {
    scopeTriggerText.textContent = `Filter: ${fullyCheckedSurfaces[0]}`;
  } else {
    scopeTriggerText.textContent = `Filter: ${checkedAreas.size} areas`;
  }

  updateNavButtons(isFiltered);

  // If current active step was just filtered out, advance to nearest enabled step (or Overview)
  if (!fromUrl && activeIndex > 0 && !panelEnabled[activeIndex]) {
    forcedOutsideIndex = -1;
    const nextValid = findAdjacentEnabled(activeIndex, 1);
    const prevValid = findAdjacentEnabled(activeIndex, -1);
    activatePanel(nextValid !== -1 ? nextValid : (prevValid !== -1 ? prevValid : 0), false, false, { push: false });
  } else {
    syncPanelVisibility();
    if (!fromUrl && typeof syncUrlState === "function") syncUrlState(false);
  }
}

// Popover state & positioning fallback when CSS Anchor Positioning is unsupported
if (scopePopover && scopeBtn) {
  if (supportsNativePopover) {
    scopePopover.addEventListener("toggle", (e) => {
      const open = e.newState === "open";
      scopeBtn.setAttribute("aria-expanded", String(open));
      if (open && !CSS.supports("position-area", "block-end")) {
        const t = scopeBtn.getBoundingClientRect();
        const m = scopePopover.getBoundingClientRect();
        const below = t.bottom + 6 + m.height <= window.innerHeight;
        scopePopover.style.top = `${below ? t.bottom + 6 : Math.max(8, t.top - m.height - 6)}px`;
        scopePopover.style.left = `${Math.max(8, Math.min(t.left, window.innerWidth - m.width - 8))}px`;
      }
    });
  } else {
    scopePopover.hidden = true;
    scopeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      scopePopover.hidden = !scopePopover.hidden;
      scopeBtn.setAttribute("aria-expanded", String(!scopePopover.hidden));
    });
    document.addEventListener("click", (e) => {
      if (!scopePopover.hidden && !scopePopover.contains(e.target) && e.target !== scopeBtn) {
        scopePopover.hidden = true;
        scopeBtn.setAttribute("aria-expanded", "false");
      }
    });
  }
}

surfaceCbs.forEach((scb) => {
  scb.addEventListener("change", () => {
    const sid = scb.getAttribute("data-surface-id");
    areaCbs.forEach((acb) => {
      if (acb.getAttribute("data-surface-id") === sid) acb.checked = scb.checked;
    });
    applyScopeFilter();
  });
});

areaCbs.forEach((acb) => {
  acb.addEventListener("change", () => applyScopeFilter());
});

function resetAllFilters() {
  areaCbs.forEach((cb) => { cb.checked = true; });
  applyScopeFilter();
}

if (scopeSelectAll) scopeSelectAll.addEventListener("click", resetAllFilters);
if (scopeResetTop) scopeResetTop.addEventListener("click", resetAllFilters);

document.addEventListener("click", (event) => {
  // Scope tree expand/collapse & "Only" quick-solo buttons
  const expBtn = event.target.closest(".scope-exp-btn");
  if (expBtn) {
    const grp = expBtn.closest(".scope-surface-group");
    if (grp) {
      const collapsed = grp.classList.toggle("is-collapsed");
      expBtn.setAttribute("aria-expanded", String(!collapsed));
      expBtn.textContent = collapsed ? "▸" : "▾";
    }
    return;
  }

  const onlySurfBtn = event.target.closest("[data-only-surface]");
  if (onlySurfBtn) {
    const targetSid = onlySurfBtn.getAttribute("data-only-surface");
    areaCbs.forEach((cb) => {
      cb.checked = cb.getAttribute("data-surface-id") === targetSid;
    });
    applyScopeFilter();
    return;
  }

  const onlyAreaBtn = event.target.closest("[data-only-area]");
  if (onlyAreaBtn) {
    const targetAid = onlyAreaBtn.getAttribute("data-only-area");
    areaCbs.forEach((cb) => {
      cb.checked = cb.getAttribute("data-area-id") === targetAid;
    });
    applyScopeFilter();
    return;
  }

  const filterCardsTgl = event.target.closest(".filtered-cards-toggle");
  if (filterCardsTgl) {
    const panel = filterCardsTgl.closest(".step-panel");
    if (panel) {
      const cur = panel.getAttribute("data-show-unmatched") === "true";
      panel.setAttribute("data-show-unmatched", String(!cur));
      applyScopeFilter();
    }
    return;
  }
});
