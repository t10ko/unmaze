// Screenshot galleries (3+ screenshots in one block): one large image + thumbnail strip
function showGallerySlide(gallery, rawIdx, focusTab = false) {
  if (!gallery) return;
  const slides = Array.from(gallery.querySelectorAll(".vis-gallery-slides > .visual-card"));
  const tabs = Array.from(gallery.querySelectorAll(".vis-gallery-tab"));
  const total = slides.length;
  if (!total) return;
  const idx = ((rawIdx % total) + total) % total;
  slides.forEach((slide, i) => { slide.hidden = i !== idx; });
  tabs.forEach((tab, i) => {
    tab.setAttribute("aria-selected", String(i === idx));
    tab.tabIndex = i === idx ? 0 : -1;
  });
  gallery.setAttribute("data-active", String(idx));
  const counter = gallery.querySelector(".vis-gallery-count");
  if (counter) counter.textContent = `${idx + 1} / ${total}`;
  if (tabs[idx]) {
    tabs[idx].scrollIntoView({ block: "nearest", inline: "nearest" });
    if (focusTab) tabs[idx].focus();
  }
}

document.querySelectorAll(".vis-gallery").forEach((gallery) => {
  gallery.querySelectorAll("img.vis-thumb[data-thumb-for]").forEach((thumb) => {
    const slide = document.getElementById(thumb.getAttribute("data-thumb-for"));
    const full = slide && slide.querySelector(".visual-stage img");
    if (full && full.getAttribute("src")) thumb.setAttribute("src", full.getAttribute("src"));
  });
});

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
  showGallerySlide(gallery, next, true);
});

document.addEventListener("click", (event) => {
  // Screenshot gallery tabs and previous / next buttons
  const galleryTab = event.target.closest(".vis-gallery-tab");
  if (galleryTab) {
    showGallerySlide(galleryTab.closest(".vis-gallery"), Number(galleryTab.getAttribute("data-gallery-index") || "0"));
    return;
  }
  const galleryStep = event.target.closest("[data-gallery-step]");
  if (galleryStep) {
    const gallery = galleryStep.closest(".vis-gallery");
    const current = Number(gallery.getAttribute("data-active") || "0");
    showGallerySlide(gallery, current + Number(galleryStep.getAttribute("data-gallery-step") || "1"));
    return;
  }
});
