// Scroll-snap screenshot slider galleries: labeled thumbnail strip, prev/next, swipe, and polite status
const galleryStates = new WeakMap();
const prefersReducedMotion = () =>
  Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
const supportsScrollEnd = "onscrollend" in window;

function getGalleryState(gallery) {
  let state = galleryStates.get(gallery);
  if (!state) {
    state = { pendingIdx: null, settledIdx: 0, rafId: 0, fallbackTimer: 0 };
    galleryStates.set(gallery, state);
  }
  return state;
}

function getGallerySlides(gallery) {
  return Array.from(gallery.querySelectorAll(".vis-gallery-track > .vis-gallery-slide"));
}

function getNearestGallerySlide(gallery) {
  const track = gallery.querySelector(".vis-gallery-track");
  const slides = getGallerySlides(gallery);
  if (!track || !slides.length) return 0;
  const scrollLeft = track.scrollLeft;
  let best = 0;
  let bestDist = Infinity;
  slides.forEach((slide, i) => {
    const dist = Math.abs(slide.offsetLeft - scrollLeft);
    if (dist < bestDist) {
      bestDist = dist;
      best = i;
    }
  });
  return best;
}

function syncGalleryHeight(gallery, idx) {
  const track = gallery.querySelector(".vis-gallery-track");
  const slides = getGallerySlides(gallery);
  if (!track || !slides[idx]) return;
  const h = slides[idx].offsetHeight;
  if (h > 0) track.style.blockSize = `${h}px`;
}

function syncGalleryControls(gallery, idx) {
  const tabs = Array.from(gallery.querySelectorAll(".vis-gallery-tab"));
  const total = tabs.length || getGallerySlides(gallery).length;
  if (!total) return;
  gallery.setAttribute("data-active", String(idx));
  tabs.forEach((tab, i) => {
    tab.setAttribute("aria-current", i === idx ? "true" : "false");
  });
  const counter = gallery.querySelector(".vis-gallery-count");
  if (counter) counter.textContent = `${idx + 1} / ${total}`;
  syncGalleryHeight(gallery, idx);
  const tabsWrap = gallery.querySelector(".vis-gallery-tabs");
  const activeTab = tabs[idx];
  if (tabsWrap && activeTab && tabsWrap.scrollWidth > tabsWrap.clientWidth) {
    const targetLeft = activeTab.offsetLeft - (tabsWrap.clientWidth - activeTab.offsetWidth) / 2;
    const clamped = Math.max(0, Math.min(targetLeft, tabsWrap.scrollWidth - tabsWrap.clientWidth));
    if (typeof tabsWrap.scrollTo === "function") {
      tabsWrap.scrollTo({ left: clamped, behavior: prefersReducedMotion() ? "auto" : "smooth" });
    } else {
      tabsWrap.scrollLeft = clamped;
    }
  }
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

function finishGallerySettle(gallery, idx, announce, fromUrl) {
  const state = getGalleryState(gallery);
  const changed = idx !== state.settledIdx;
  state.pendingIdx = null;
  state.settledIdx = idx;
  syncGalleryControls(gallery, idx);
  if (announce && changed) announceGallerySlide(gallery, idx);
  if (!fromUrl && changed && typeof syncUrlState === "function") syncUrlState(false);
}

function showGallerySlide(gallery, rawIdx, options = {}) {
  if (!gallery) return;
  const opts = typeof options === "boolean" ? { focusTab: options } : options;
  const { focusTab = false, instant = false, announce = true, fromUrl = false } = opts;
  const slides = getGallerySlides(gallery);
  const tabs = Array.from(gallery.querySelectorAll(".vis-gallery-tab"));
  const track = gallery.querySelector(".vis-gallery-track");
  const total = slides.length;
  if (!total) return;

  const idx = ((rawIdx % total) + total) % total;
  const state = getGalleryState(gallery);
  syncGalleryControls(gallery, idx);

  if (focusTab && tabs[idx]) {
    try { tabs[idx].focus({ preventScroll: true }); } catch (_) { tabs[idx].focus(); }
  }

  if (track) {
    const targetLeft = slides[idx].offsetLeft;
    const useInstant = instant || prefersReducedMotion();
    const canScroll = track.scrollWidth > track.clientWidth + 1 && Math.abs(track.scrollLeft - targetLeft) > 1;
    if (canScroll) {
      state.pendingIdx = idx;
      if (typeof track.scrollTo === "function") {
        track.scrollTo({ left: targetLeft, behavior: useInstant ? "instant" : "smooth" });
      } else {
        track.scrollLeft = targetLeft;
      }
      if (useInstant) {
        finishGallerySettle(gallery, idx, announce, fromUrl);
      }
    } else {
      track.scrollLeft = targetLeft;
      finishGallerySettle(gallery, idx, announce, fromUrl);
    }
  } else {
    finishGallerySettle(gallery, idx, announce, fromUrl);
  }

  if (!fromUrl && typeof syncUrlState === "function") syncUrlState(false);
}

function initGallery(gallery) {
  const state = getGalleryState(gallery);
  gallery.querySelectorAll("img.vis-thumb[data-thumb-for]").forEach((thumb) => {
    const slide = document.getElementById(thumb.getAttribute("data-thumb-for"));
    if (!slide) return;
    const imgs = slide.querySelectorAll(".visual-stage img");
    const preview = imgs.length ? imgs[imgs.length - 1] : null;
    if (preview && preview.getAttribute("src")) thumb.setAttribute("src", preview.getAttribute("src"));
  });

  const track = gallery.querySelector(".vis-gallery-track");
  if (!track) return;

  const onSettled = () => {
    const slides = getGallerySlides(gallery);
    const nearest = getNearestGallerySlide(gallery);
    if (state.pendingIdx !== null && slides[state.pendingIdx]) {
      const targetLeft = slides[state.pendingIdx].offsetLeft;
      if (Math.abs(track.scrollLeft - targetLeft) > 4) {
        return;
      }
      finishGallerySettle(gallery, state.pendingIdx, true, false);
      return;
    }
    finishGallerySettle(gallery, nearest, true, false);
  };

  track.addEventListener("scroll", () => {
    if (state.pendingIdx === null && !state.rafId) {
      state.rafId = window.requestAnimationFrame(() => {
        state.rafId = 0;
        const nearest = getNearestGallerySlide(gallery);
        if (String(nearest) !== gallery.getAttribute("data-active")) {
          syncGalleryControls(gallery, nearest);
        }
      });
    }
    if (!supportsScrollEnd) {
      window.clearTimeout(state.fallbackTimer);
      state.fallbackTimer = window.setTimeout(onSettled, 120);
    }
  }, { passive: true });

  const clearPending = () => { state.pendingIdx = null; };
  track.addEventListener("pointerdown", clearPending, { passive: true });
  track.addEventListener("touchstart", clearPending, { passive: true });
  track.addEventListener("wheel", clearPending, { passive: true });

  if (supportsScrollEnd) {
    track.addEventListener("scrollend", onSettled);
  }

  const refreshHeight = () => syncGalleryHeight(gallery, Number(gallery.getAttribute("data-active") || "0"));
  gallery.querySelectorAll(".vis-gallery-slide img").forEach((img) => {
    if (!img.complete) img.addEventListener("load", refreshHeight, { once: true });
  });
  if (window.ResizeObserver) new ResizeObserver(refreshHeight).observe(track);
  refreshHeight();
}

document.querySelectorAll(".vis-gallery").forEach(initGallery);

document.addEventListener("keydown", (event) => {
  const tab = event.target && event.target.closest && event.target.closest(".vis-gallery-tab");
  if (!tab) return;
  const gallery = tab.closest(".vis-gallery");
  const state = getGalleryState(gallery);
  const current = state.pendingIdx !== null ? state.pendingIdx : Number(gallery.getAttribute("data-active") || "0");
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
    showGallerySlide(galleryTab.closest(".vis-gallery"), Number(galleryTab.getAttribute("data-gallery-index") || "0"));
    return;
  }
  const galleryStep = event.target.closest("[data-gallery-step]");
  if (galleryStep) {
    const gallery = galleryStep.closest(".vis-gallery");
    const state = getGalleryState(gallery);
    const current = state.pendingIdx !== null ? state.pendingIdx : Number(gallery.getAttribute("data-active") || "0");
    showGallerySlide(gallery, current + Number(galleryStep.getAttribute("data-gallery-step") || "1"));
    return;
  }
});
