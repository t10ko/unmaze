// Hash URL routing: keeps active page/step, gallery slide, panel sub-state, and area filter in sync across reloads.
const baseDocumentTitle = document.title;
const subRouteHandlers = new Map();
let isRestoringUrl = false;
let suppressHashChange = false;
let pendingSubSegments = [];

function getPanelSlug(panel) {
  if (!panel) return "overview";
  return panel.getAttribute("data-route") || panel.getAttribute("data-step-id") || panel.id || "overview";
}

function findPanelIndexBySlug(rawSlug) {
  let slug = "";
  try { slug = decodeURIComponent(rawSlug || "").trim(); } catch (_) { slug = String(rawSlug || "").trim(); }
  if (!slug) return 0;
  const lower = slug.toLowerCase();
  const idx = panels.findIndex((p) => {
    const route = (p.getAttribute("data-route") || "").toLowerCase();
    const stepId = p.getAttribute("data-step-id") || "";
    const aliases = (p.getAttribute("data-route-aliases") || "").split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
    return route === lower || stepId === slug || p.id === slug || aliases.includes(lower);
  });
  return idx !== -1 ? idx : 0;
}

function updateDocumentTitle(index) {
  const panel = panels[index];
  if (!panel || index === 0) {
    document.title = baseDocumentTitle;
    return;
  }
  const heading = panel.querySelector(".step-title");
  const label = heading ? heading.textContent.trim() : "";
  document.title = label ? `${label} · ${baseDocumentTitle}` : baseDocumentTitle;
}

function buildUrlHash() {
  const panel = panels[activeIndex];
  if (!panel) return "#overview";
  let route = encodeURIComponent(getPanelSlug(panel));

  const handler = subRouteHandlers.get(panel.id);
  if (handler && typeof handler.read === "function") {
    const segs = handler.read(panel) || [];
    segs.forEach((seg) => {
      if (seg) route += "/" + encodeURIComponent(String(seg));
    });
  }

  const params = new URLSearchParams();
  const gal = panel.querySelector(".vis-gallery");
  if (gal) {
    const slideIdx = Number(gal.getAttribute("data-active") || "0");
    if (slideIdx > 0) params.set("slide", String(slideIdx + 1));
  }

  if (typeof areaCbs !== "undefined" && areaCbs.length > 0) {
    const checked = areaCbs.filter((cb) => cb.checked).map((cb) => cb.getAttribute("data-area-id")).filter(Boolean);
    if (checked.length === 0) {
      params.set("areas", "none");
    } else if (checked.length < areaCbs.length) {
      params.set("areas", checked.join(","));
    }
  }

  const qs = params.toString();
  return "#" + route + (qs ? "?" + qs : "");
}

function writeUrlHash(nextHash, push = false) {
  if (window.location.hash === nextHash) return;
  try {
    if (push) window.history.pushState(null, "", nextHash);
    else window.history.replaceState(null, "", nextHash);
  } catch (_) {
    try {
      suppressHashChange = true;
      window.location.hash = nextHash;
    } catch (__) {
      // Ignore restricted sandboxed environments where hash writes are blocked.
    } finally {
      window.setTimeout(() => { suppressHashChange = false; }, 0);
    }
  }
}

function syncUrlState(push = false) {
  if (isRestoringUrl) return;
  const nextHash = buildUrlHash();
  // Keep clean initial landing URL on default Overview unless the user already navigated or filtered.
  if (!window.location.hash && nextHash === "#overview") return;
  writeUrlHash(nextHash, push);
}

function restoreFromUrlHash(rawHash, isInitial = false) {
  isRestoringUrl = true;
  try {
    const clean = String(rawHash || "").replace(/^#/, "");
    const qPos = clean.indexOf("?");
    const pathPart = qPos === -1 ? clean : clean.slice(0, qPos);
    const queryPart = qPos === -1 ? "" : clean.slice(qPos + 1);
    const segments = pathPart ? pathPart.split("/") : [];
    const [slugRaw = "", ...restSegments] = segments;
    const params = new URLSearchParams(queryPart);

    // 1. Restore area filter state
    if (typeof areaCbs !== "undefined" && areaCbs.length > 0) {
      if (params.has("areas")) {
        const rawAreas = (params.get("areas") || "").trim();
        if (rawAreas === "none") {
          areaCbs.forEach((cb) => { cb.checked = false; });
        } else {
          const wanted = new Set(rawAreas.split(",").map((s) => s.trim()).filter(Boolean));
          const anyMatched = areaCbs.some((cb) => wanted.has(cb.getAttribute("data-area-id")));
          if (anyMatched) {
            areaCbs.forEach((cb) => { cb.checked = wanted.has(cb.getAttribute("data-area-id")); });
          } else {
            areaCbs.forEach((cb) => { cb.checked = true; });
          }
        }
      } else {
        areaCbs.forEach((cb) => { cb.checked = true; });
      }
      applyScopeFilter({ fromUrl: true });
    }

    // 2. Activate target panel (allowOutside=true preserves direct links even if filtered out)
    const targetIdx = findPanelIndexBySlug(slugRaw);
    activatePanel(targetIdx, false, true, { fromUrl: true });

    // 3. Restore in-page sub-state (gallery slide and optional panel sub-route handler)
    const targetPanel = panels[targetIdx];
    pendingSubSegments = restSegments;
    if (targetPanel) {
      const gal = targetPanel.querySelector(".vis-gallery");
      if (gal && typeof showGallerySlide === "function") {
        const slideParam = parseInt(params.get("slide") || "1", 10);
        const slideIdx = Number.isFinite(slideParam) && slideParam >= 1 ? slideParam - 1 : 0;
        showGallerySlide(gal, slideIdx, { instant: true, announce: false, fromUrl: true });
      }
      const handler = subRouteHandlers.get(targetPanel.id);
      if (handler && typeof handler.restore === "function" && restSegments.length) {
        handler.restore(targetPanel, restSegments);
      }
    }

    if (!isInitial || clean) {
      if (guidedMode) window.scrollTo(0, 0);
      else if (targetPanel) targetPanel.scrollIntoView({ behavior: "auto", block: "start" });
    }
  } finally {
    isRestoringUrl = false;
  }
}

document.addEventListener("unmaze:register-subroute", (ev) => {
  const detail = ev && ev.detail;
  if (!detail || !detail.panelId) return;
  subRouteHandlers.set(detail.panelId, { read: detail.read, restore: detail.restore });
  const activePanel = panels[activeIndex];
  if (activePanel && activePanel.id === detail.panelId && pendingSubSegments.length && typeof detail.restore === "function") {
    isRestoringUrl = true;
    try {
      detail.restore(activePanel, pendingSubSegments);
    } finally {
      isRestoringUrl = false;
    }
  }
});

document.addEventListener("unmaze:route-sync", (ev) => {
  const push = Boolean(ev && ev.detail && ev.detail.push);
  syncUrlState(push);
});

window.addEventListener("popstate", () => {
  restoreFromUrlHash(window.location.hash, false);
});

window.addEventListener("hashchange", () => {
  if (suppressHashChange) return;
  restoreFromUrlHash(window.location.hash, false);
});
