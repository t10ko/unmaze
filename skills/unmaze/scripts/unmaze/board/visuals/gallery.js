// Screenshot slider galleries: labeled thumbnail strip, prev/next, arrow keys, swipe, and polite status.
// Changing slides shows the chosen slide in place; nothing scrolls, so the page stays where the reader left it.

function getGallerySlides(gallery) {
  return Array.from(gallery.querySelectorAll(".vis-gallery-track > .vis-gallery-slide"));
}

function revealGalleryTab(tabsWrap, tab) {
  // Arrow keys, prev/next and swipes can land on a tab cut off at the strip's edge; a fully visible tab never moves the strip.
  const wrapBox = tabsWrap.getBoundingClientRect();
  const tabBox = tab.getBoundingClientRect();
  if (tabBox.left < wrapBox.left) tabsWrap.scrollLeft -= wrapBox.left - tabBox.left;
  else if (tabBox.right > wrapBox.right) tabsWrap.scrollLeft += tabBox.right - wrapBox.right;
}

function announceGallerySlide(gallery, idx) {
  const status = gallery.querySelector(".vis-gallery-status");
  const slides = getGallerySlides(gallery);
  if (!status || !slides[idx]) return;
  const label = slides[idx].getAttribute("data-slide-label") || "";
  status.textContent = label
    ? `Slide ${idx + 1} of ${slides.length}: ${label}`
    : `Slide ${idx + 1} of ${slides.length}`;
}

function showGallerySlide(gallery, rawIdx, options = {}) {
  if (!gallery) return;
  const opts = typeof options === "boolean" ? { focusTab: options } : options;
  const { focusTab = false, announce = true, fromUrl = false, revealTab = true } = opts;
  const slides = getGallerySlides(gallery);
  const total = slides.length;
  if (!total) return;

  const idx = ((rawIdx % total) + total) % total;
  const changed = String(idx) !== gallery.getAttribute("data-active");
  gallery.setAttribute("data-active", String(idx));
  slides.forEach((slide, i) => {
    slide.hidden = i !== idx;
  });

  const tabs = Array.from(gallery.querySelectorAll(".vis-gallery-tab"));
  tabs.forEach((tab, i) => {
    tab.setAttribute("aria-current", i === idx ? "true" : "false");
  });
  const counter = gallery.querySelector(".vis-gallery-count");
  if (counter) counter.textContent = `${idx + 1} / ${total}`;
  const tabsWrap = gallery.querySelector(".vis-gallery-tabs");
  if (revealTab && tabsWrap && tabs[idx]) revealGalleryTab(tabsWrap, tabs[idx]);
  if (focusTab && tabs[idx]) {
    try { tabs[idx].focus({ preventScroll: true }); } catch (_) { tabs[idx].focus(); }
  }

  if (announce && changed) announceGallerySlide(gallery, idx);
  if (!fromUrl && typeof syncUrlState === "function") syncUrlState(false);
}

function initGallery(gallery) {
  gallery.querySelectorAll("img.vis-thumb[data-thumb-for]").forEach((thumb) => {
    const slide = document.getElementById(thumb.getAttribute("data-thumb-for"));
    if (!slide) return;
    const imgs = slide.querySelectorAll(".visual-stage img");
    const preview = imgs.length ? imgs[imgs.length - 1] : null;
    if (preview && preview.getAttribute("src")) thumb.setAttribute("src", preview.getAttribute("src"));
  });

  const track = gallery.querySelector(".vis-gallery-track");
  if (!track) return;
  // A horizontal touch swipe steps one slide; a drag that starts on a control (such as the compare wipe) stays with it.
  let swipeStart = null;
  track.addEventListener("pointerdown", (event) => {
    const onControl = event.target.closest && event.target.closest("input, button, a, select, textarea");
    swipeStart = event.pointerType === "touch" && !onControl ? { x: event.clientX, y: event.clientY } : null;
  }, { passive: true });
  track.addEventListener("pointercancel", () => { swipeStart = null; }, { passive: true });
  track.addEventListener("pointerup", (event) => {
    if (!swipeStart) return;
    const dx = event.clientX - swipeStart.x;
    const dy = event.clientY - swipeStart.y;
    swipeStart = null;
    if (Math.abs(dx) < 40 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    showGallerySlide(gallery, Number(gallery.getAttribute("data-active") || "0") + (dx < 0 ? 1 : -1));
  }, { passive: true });
}

document.querySelectorAll(".vis-gallery").forEach(initGallery);

document.addEventListener("keydown", (event) => {
  const tab = event.target && event.target.closest && event.target.closest(".vis-gallery-tab");
  if (!tab) return;
  const gallery = tab.closest(".vis-gallery");
  const current = Number(gallery.getAttribute("data-active") || "0");
  const total = gallery.querySelectorAll(".vis-gallery-tab").length;
  let next = null;
  if (event.key === "ArrowRight") next = current + 1;
  else if (event.key === "ArrowLeft") next = current - 1;
  else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = total - 1;
  if (next === null) return;
  event.preventDefault();
  showGallerySlide(gallery, next, { focusTab: true });
});

document.addEventListener("click", (event) => {
  const galleryTab = event.target.closest(".vis-gallery-tab");
  if (galleryTab) {
    // The reader is pointing at this tab, so the strip stays put even when the tab is partly cut off.
    showGallerySlide(galleryTab.closest(".vis-gallery"), Number(galleryTab.getAttribute("data-gallery-index") || "0"), {
      revealTab: false,
    });
    return;
  }
  const galleryStep = event.target.closest("[data-gallery-step]");
  if (galleryStep) {
    const gallery = galleryStep.closest(".vis-gallery");
    const current = Number(gallery.getAttribute("data-active") || "0");
    showGallerySlide(gallery, current + Number(galleryStep.getAttribute("data-gallery-step") || "1"));
  }
});
