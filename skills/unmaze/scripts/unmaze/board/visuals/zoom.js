// Zoom view: one picture, or a whole before/after card with its layout buttons, fitted to the window.
// "Zoom in" (or a click on the picture) makes it larger than the window, to be scrolled.
const zoomDialog = document.getElementById("zoom-dialog");
const zoomStage = document.getElementById("zoom-stage");
const zoomCaption = document.getElementById("zoom-caption");
const zoomToggle = document.getElementById("zoom-toggle");

function zoomParts() {
  const card = zoomStage.querySelector(".vis-compare-card");
  return card
    ? { card, scroller: card.querySelector(".vis-cmp-body"), picture: card.querySelector(".vis-compare") }
    : { card: null, scroller: zoomStage, picture: zoomStage.firstElementChild };
}

function layoutZoom() {
  const { card, picture } = zoomParts();
  if (!zoomDialog.open || !picture) return;
  const mode = card ? card.getAttribute("data-compare-mode") : "";
  const alone = mode === "before" || mode === "after";
  const sized = alone ? card.querySelector(`.vis-cmp-pane.is-${mode} .visual-stage`) : card || picture;
  const ratioOf = (el) => parseFloat(el.style.getPropertyValue("--vis-ar")) || 1.6;
  let ratio = ratioOf(sized);
  if (alone) {
    // Two pictures of nearly the same shape get the same width, so flipping between them shows only what changed.
    const both = Array.from(card.querySelectorAll(".vis-cmp-pane .visual-stage"), ratioOf);
    if (Math.max(...both) / Math.min(...both) <= 1.25) ratio = Math.min(...both);
  }
  const roomW = window.innerWidth * 0.96 - 20;
  const natural = (parseFloat(sized.style.getPropertyValue("--vis-w")) || roomW) * (mode === "split" ? 2 : 1);
  const around = [zoomDialog.querySelector(".modal-bar"), ...(card ? card.querySelectorAll(".vis-compare-head, .vis-cmp-captions") : [])];
  const roomH = window.innerHeight * 0.96 - around.reduce((sum, el) => sum + el.offsetHeight, 4);

  let fit = Math.min(roomW, natural * 2);
  if (mode === "split") {
    fit -= 24;
  } else {
    fit = Math.min(fit, roomH * ratio);
    // A long page would shrink to a sliver; show it at a readable width and let it scroll.
    const readable = Math.min(natural, roomW);
    if (fit < readable * 0.6) fit = readable;
  }
  const zoomedIn = zoomDialog.classList.contains("is-zoomed-in");
  picture.style.inlineSize = `${Math.floor(zoomedIn ? Math.max(natural, fit * 1.8) : fit)}px`;
}

function setZoomedIn(on, point) {
  const { scroller, picture } = zoomParts();
  if (!picture) return;
  // Keep the clicked spot (or the top center) in view.
  const box = picture.getBoundingClientRect();
  const x = point ? (point.clientX - box.left) / box.width : 0.5;
  const y = point ? (point.clientY - box.top) / box.height : 0;
  zoomDialog.classList.toggle("is-zoomed-in", on);
  zoomToggle.setAttribute("aria-pressed", String(on));
  zoomToggle.textContent = on ? "Fit to window" : "Zoom in";
  layoutZoom();
  scroller.scrollLeft = x * picture.offsetWidth - scroller.clientWidth / 2;
  scroller.scrollTop = y * picture.offsetHeight - scroller.clientHeight / 2;
}

function showZoom(content, title, isCompare) {
  zoomDialog.classList.toggle("is-compare-zoom", isCompare);
  zoomStage.replaceChildren(content);
  zoomCaption.replaceChildren(...title);
  if (!zoomDialog.open) zoomDialog.showModal();
  setZoomedIn(false);
}

function openCompareZoom(card, mode) {
  const clone = card.cloneNode(true);
  clone.querySelectorAll(".vis-cmp-zoom, .vis-step-jump").forEach((el) => el.remove());
  const range = clone.querySelector(".vis-cmp-range");
  range.value = card.querySelector(".vis-cmp-range").value;
  syncCompareRange(range);
  if (mode) setCompareMode(clone, mode);
  showZoom(clone, [card.getAttribute("data-zoom-title") || "Before vs after"], true);
}

function openPictureZoom(stage) {
  const picture = document.createElement("div");
  picture.className = stage.classList.contains("is-crop") ? "zoom-picture is-crop" : "zoom-picture";
  picture.style.cssText = stage.style.cssText;
  picture.append(...Array.from(stage.childNodes, (n) => n.cloneNode(true)));
  const card = stage.closest(".visual-card");
  const caption = card && card.querySelector(".visual-caption");
  const key = card && card.querySelector(".mark-key");
  showZoom(picture, [caption ? caption.textContent : "Visual Reference", ...(key ? [key.cloneNode(true)] : [])], false);
}

function openDiagramZoom(svg) {
  const picture = document.createElement("div");
  const { width, height } = svg.viewBox.baseVal;
  picture.className = "zoom-picture";
  picture.style.setProperty("--vis-ar", String(width / height));
  picture.style.setProperty("--vis-w", String(width));
  picture.append(svg.cloneNode(true));
  showZoom(picture, ["How the parts connect"], false);
}

if (zoomDialog && typeof zoomDialog.showModal === "function") {
  document.addEventListener("click", (event) => {
    const zoomBtn = event.target.closest(".vis-cmp-zoom");
    if (zoomBtn) {
      openCompareZoom(zoomBtn.closest(".vis-compare-card"));
      return;
    }
    if (event.target.closest(".dg-zoom")) {
      openDiagramZoom(event.target.closest(".dg-block").querySelector(".dg-svg"));
      return;
    }
    const zoomedIn = zoomDialog.classList.contains("is-zoomed-in");
    // A key press on a picture arrives as a click without a position.
    const point = event.detail > 0 ? event : null;
    if (event.target.closest("#zoom-toggle")) {
      setZoomedIn(!zoomedIn);
      return;
    }
    if (event.target.closest(".zoom-picture")) {
      setZoomedIn(!zoomedIn, point);
      return;
    }
    const stage = event.target.closest(".visual-card .visual-stage")
      || event.target.closest(".vis-zoom-btn")?.querySelector(".visual-stage");
    if (!stage) return;
    const card = stage.closest(".vis-compare-card");
    if (!card) {
      openPictureZoom(stage);
      return;
    }
    const side = stage.closest(".vis-cmp-pane").classList.contains("is-before") ? "before" : "after";
    if (!card.closest("#zoom-stage")) {
      openCompareZoom(card, side);
    } else if (card.getAttribute("data-compare-mode") === "split") {
      setCompareMode(card, side);
      layoutZoom();
    } else {
      setZoomedIn(!zoomedIn, point);
    }
  });
  window.addEventListener("resize", layoutZoom);
  // Recordings stop playing in a closed zoom view.
  zoomDialog.addEventListener("close", () => {
    if (!zoomDialog.open) zoomStage.replaceChildren();
  });
}
