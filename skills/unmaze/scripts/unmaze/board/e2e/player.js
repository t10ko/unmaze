(() => {
  const notifyRoute = () => document.dispatchEvent(new CustomEvent("unmaze:route-sync"));
  const decodeSeg = (raw) => {
    try { return decodeURIComponent(raw || "").trim(); } catch (_) { return String(raw || "").trim(); }
  };
  const readSubRoute = (panel, prefix, includeStep) => {
    const openCard = panel.querySelector("details.e2e-card[open]");
    if (!openCard || !openCard.id) return [];
    const scSlug = openCard.id.startsWith(prefix) ? openCard.id.slice(prefix.length) : openCard.id;
    if (!includeStep) return [scSlug];
    const openStep = openCard.querySelector('[data-e2e-pick][aria-expanded="true"]');
    const stepNum = openStep && openStep.getAttribute("data-e2e-pick");
    return stepNum ? [scSlug, stepNum] : [scSlug];
  };
  const restoreSubRoute = (panel, prefix, includeStep, segments) => {
    const scSlug = decodeSeg(segments[0]);
    if (!scSlug) return;
    const target = document.getElementById(prefix + scSlug) || document.getElementById(scSlug);
    if (!target || !panel.contains(target)) return;
    panel.querySelectorAll("details.e2e-card").forEach((card) => { card.open = card === target; });
    if (includeStep && segments[1]) {
      const stepNum = decodeSeg(segments[1]);
      const pickEl = stepNum ? target.querySelector('[data-e2e-pick="' + CSS.escape(stepNum) + '"]') : null;
      if (pickEl) {
        target.querySelectorAll("[data-e2e-pick]").forEach((s) => s.setAttribute("aria-expanded", String(s === pickEl)));
        if (target.querySelector('[data-e2e-frame="' + CSS.escape(stepNum) + '"]')) {
          target.querySelectorAll("[data-e2e-frame]").forEach((f) => {
            f.hidden = f.getAttribute("data-e2e-frame") !== stepNum;
          });
        }
      }
    }
  };
  document.dispatchEvent(new CustomEvent("unmaze:register-subroute", {
    detail: {
      panelId: "step-e2e",
      read: (panel) => readSubRoute(panel, "e2e-", true),
      restore: (panel, segs) => restoreSubRoute(panel, "e2e-", true, segs),
    },
  }));
  document.dispatchEvent(new CustomEvent("unmaze:register-subroute", {
    detail: {
      panelId: "step-cmp",
      read: (panel) => readSubRoute(panel, "cmp-", false),
      restore: (panel, segs) => restoreSubRoute(panel, "cmp-", false, segs),
    },
  }));
  const pick = (li) => {
    const card = li.closest(".e2e-card");
    if (!card) return;
    const n = li.getAttribute("data-e2e-pick");
    const opening = li.getAttribute("aria-expanded") !== "true";
    card.querySelectorAll("[data-e2e-pick]").forEach((s) => s.setAttribute("aria-expanded", String(opening && s === li)));
    if (opening && card.querySelector('[data-e2e-frame="' + n + '"]'))
      card.querySelectorAll("[data-e2e-frame]").forEach((f) => { f.hidden = f.getAttribute("data-e2e-frame") !== n; });
    if (opening) li.scrollIntoView({ block: "nearest" });
    notifyRoute();
  };
  document.addEventListener("click", (ev) => {
    if (ev.target.closest("a, button, summary, details.e2e-io")) return;
    const li = ev.target.closest("[data-e2e-pick]");
    if (!li) return;
    // An open step closes only from its first line, so selecting its text doesn't fold it.
    if (li.getAttribute("aria-expanded") === "true" && !ev.target.closest(".e2e-action, .e2e-step-num, .e2e-step-side")) return;
    if (String(window.getSelection && window.getSelection()).trim()) return;
    pick(li);
  });
  // The player sticks just below the top bar, which wraps to more rows on busy or narrow boards.
  const bar = document.querySelector(".app-topbar");
  if (bar) {
    const setTop = () => document.documentElement.style.setProperty("--e2e-top", Math.ceil(bar.getBoundingClientRect().height) + "px");
    setTop();
    if (window.ResizeObserver) new ResizeObserver(setTop).observe(bar);
  }
  document.addEventListener("keydown", (ev) => {
    const li = ev.target.closest && ev.target.closest("[data-e2e-pick]");
    if (li && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); pick(li); }
  });
  // Browsers without exclusive <details name>: close the other checks when one opens.
  document.querySelectorAll("details.e2e-card").forEach((d) => d.addEventListener("toggle", () => {
    if (d.open) {
      const group = d.getAttribute("name");
      document.querySelectorAll('details.e2e-card[name="' + group + '"]').forEach((o) => { if (o !== d && o.open) o.open = false; });
    }
    if (d.closest(".step-panel:not([hidden])")) notifyRoute();
  }));
})();
