// Persistent global reviewer theme switcher across boards on the same origin.
const THEME_KEY = "unmaze-theme";
const VALID_THEMES = new Set(["obsidian", "carbon", "paper"]);
const themeBtns = Array.from(document.querySelectorAll("[data-theme-choice]"));

function applyTheme(rawTheme, persist = false) {
  const theme = VALID_THEMES.has(rawTheme) ? rawTheme : "obsidian";
  document.documentElement.dataset.theme = theme;
  const schemeMeta = document.querySelector('meta[name="color-scheme"]');
  if (schemeMeta) schemeMeta.content = theme === "paper" ? "light" : "dark";
  themeBtns.forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.getAttribute("data-theme-choice") === theme));
  });
  if (persist) {
    try { localStorage.setItem(THEME_KEY, theme); } catch (_) {}
  }
}

applyTheme(document.documentElement.dataset.theme || "obsidian", false);

themeBtns.forEach((btn) => {
  btn.addEventListener("click", () => {
    const choice = btn.getAttribute("data-theme-choice");
    if (choice) applyTheme(choice, true);
  });
});

window.addEventListener("storage", (event) => {
  if (event.key === THEME_KEY) {
    applyTheme(event.newValue || "obsidian", false);
  }
});

guidedMode = supportsUntilFound;
if (window.location.hash) {
  restoreFromUrlHash(window.location.hash, true);
} else {
  applyScopeFilter({ fromUrl: true });
  setGuidedMode(supportsUntilFound, { fromUrl: true });
}

for (const dlg of [conceptDialog, zoomDialog]) {
  if (dlg) {
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg) dlg.close();
    });
  }
}

document.addEventListener("keydown", (event) => {
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  if ((event.key === "Enter" || event.key === " ") && event.target.matches && event.target.matches(".visual-card .visual-stage")) {
    event.preventDefault();
    event.target.click();
    return;
  }
  if ((conceptDialog && conceptDialog.open) || (zoomDialog && zoomDialog.open)) return;
  const tag = (event.target && event.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA") return;
  if (event.key === "]") {
    const nxt = findAdjacentEnabled(activeIndex, 1);
    if (nxt !== -1) activatePanel(nxt, true);
  } else if (event.key === "[") {
    const prv = findAdjacentEnabled(activeIndex, -1);
    if (prv !== -1) activatePanel(prv, true);
  }
});
