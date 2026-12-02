(() => {
  const pick = (li) => {
    const card = li.closest(".e2e-card");
    if (!card) return;
    const n = li.getAttribute("data-e2e-pick");
    const opening = li.getAttribute("aria-expanded") !== "true";
    card.querySelectorAll("[data-e2e-pick]").forEach((s) => s.setAttribute("aria-expanded", String(opening && s === li)));
    if (opening && card.querySelector('[data-e2e-frame="' + n + '"]'))
      card.querySelectorAll("[data-e2e-frame]").forEach((f) => { f.hidden = f.getAttribute("data-e2e-frame") !== n; });
    if (opening) li.scrollIntoView({ block: "nearest" });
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
    if (!d.open) return;
    const group = d.getAttribute("name");
    document.querySelectorAll('details.e2e-card[name="' + group + '"]').forEach((o) => { if (o !== d && o.open) o.open = false; });
  }));
})();
