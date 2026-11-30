// Red marks for unmaze:e2e recordings. Run this file's text once per page load with the browser's
// JavaScript tool, then call:
//   __unmazeMark([{ sel: "#banner", label: "Amount left" }, { sel: ".row:has(#shipping)" }])
//   __unmazeMark([{ text: "Detections", label: "This tab" }])   // first visible element with that exact text
// before the frame that shows the result, and __unmazeUnmark() after the GIF is exported.
(() => {
  if (window.__unmazeMark) return "ready";
  const css = document.createElement("style");
  css.textContent =
    ".unmaze-mark{position:fixed;z-index:2147483646;box-sizing:border-box;border:4px solid #e03131;border-radius:10px;" +
    "pointer-events:none;box-shadow:0 0 0 3px rgba(224,49,49,.18)}" +
    ".unmaze-mark span{position:absolute;top:-30px;left:-4px;padding:3px 9px;border-radius:7px;background:#e03131;color:#fff;" +
    "font:700 14px/1.3 -apple-system,BlinkMacSystemFont,sans-serif;white-space:nowrap}";
  document.head.appendChild(css);
  const byText = (text) => [...document.querySelectorAll("body *")].find(
    (el) => el.childElementCount === 0 && el.textContent.trim() === text && el.getBoundingClientRect().height > 0);
  window.__unmazeMark = (items) => {
    let drawn = 0;
    for (const it of items || []) {
      const el = it.sel ? document.querySelector(it.sel) : byText(it.text || "");
      if (!el) continue;
      el.scrollIntoView({ block: "nearest" });
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      const box = document.createElement("div");
      box.className = "unmaze-mark";
      Object.assign(box.style, { left: r.left - 10 + "px", top: r.top - 9 + "px", width: r.width + 20 + "px", height: r.height + 18 + "px" });
      if (it.label) { const tag = document.createElement("span"); tag.textContent = it.label; box.appendChild(tag); }
      document.body.appendChild(box);
      drawn += 1;
    }
    return drawn;
  };
  window.__unmazeUnmark = () => document.querySelectorAll(".unmaze-mark").forEach((m) => m.remove());
  return "ready";
})();
