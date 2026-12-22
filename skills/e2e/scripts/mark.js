// Red marks for unmaze:e2e recordings. Run this file's text once per page load with the browser's
// JavaScript tool, then call:
//   __unmazeMark([{ sel: "#banner", label: "Amount left" }, { sel: ".row:has(#shipping)" }])
//   __unmazeMark([{ text: "Detections", label: "This tab" }])   // first visible element with that exact text
// before the frame that shows the result, and __unmazeUnmark() after the GIF is exported.
//
// Outlines hug their element and labels sit on empty space, so neither hides what the page shows.
// When a label has no empty spot nearby, every label becomes a number and the words belong next to
// the recording. __unmazeMark returns JSON with each mark's exact place, in percent of the viewport:
//   {"drawn":1,"numbered":false,"marks":[{"kind":"box","x":10,"y":5,"w":30,"h":6,"label":"Amount left"}]}
// Hand it to `e2e_runs.py take-gif --marks`.
(() => {
  if (window.__unmazeMark) return "ready";
  const RED = "#e03131";
  const EDGE = 4;
  const REACH = 140;
  const css = document.createElement("style");
  css.textContent =
    ".unmaze-mark{position:fixed;inset:0;width:100vw;height:100vh;max-width:none;max-height:none;margin:0;padding:0;border:0;" +
    "background:none;overflow:hidden;z-index:2147483646;pointer-events:none}" +
    ".unmaze-mark *{position:absolute;box-sizing:border-box;pointer-events:none}" +
    `.unmaze-mark .um-box{border:2.5px solid ${RED};border-radius:6px;box-shadow:0 0 0 1px rgba(255,255,255,.85)}` +
    `.unmaze-mark .um-tag{padding:2px 8px;border-radius:6px;background:${RED};color:#fff;box-shadow:0 0 0 1px #fff;` +
    "font:700 13px/18px -apple-system,BlinkMacSystemFont,sans-serif;letter-spacing:0;text-transform:none;white-space:nowrap}" +
    ".unmaze-mark .um-num{width:22px;padding:2px 0;border-radius:11px;text-align:center}" +
    ".unmaze-mark svg{left:0;top:0;width:100%;height:100%;overflow:visible}";
  document.head.appendChild(css);

  const byText = (text) => [...document.querySelectorAll("body *")].find(
    (el) => el.childElementCount === 0 && el.textContent.trim() === text && el.getBoundingClientRect().height > 0);
  const rect = (l, t, r, b) => ({ l, t, r, b });
  const hit = (a, b, gap = 0) => a.l < b.r + gap && b.l < a.r + gap && a.t < b.b + gap && b.t < a.b + gap;
  const inside = (a, b, gap = 0) => a.l >= b.l + gap && a.r <= b.r - gap && a.t >= b.t + gap && a.b <= b.b - gap;
  const middle = (r) => ({ x: (r.l + r.r) / 2, y: (r.t + r.b) / 2 });
  const clamp = (v, low, high) => Math.min(Math.max(v, low), high);
  const distance = (a, b) => Math.hypot(Math.max(a.l - b.r, b.l - a.r, 0), Math.max(a.t - b.b, b.t - a.b, 0));
  const visible = (el) => !el.checkVisibility || el.checkVisibility({ opacityProperty: true, visibilityProperty: true });

  // Everything on screen a label must not cover: words, pictures, icons and form controls.
  const MEDIA = new Set(["img", "svg", "canvas", "video", "iframe", "input", "select", "textarea", "progress", "meter"]);
  const drawn = (el, style = getComputedStyle(el)) => MEDIA.has(el.localName) || el.localName === "button" ||
    parseFloat(style.borderTopWidth) > 0 || parseFloat(style.borderBottomWidth) > 0 || style.boxShadow !== "none" ||
    style.backgroundImage !== "none" || !/^(transparent|rgba\(.*, 0\))$/.test(style.backgroundColor);
  const written = (el, part) => !["none", "normal", '""'].includes(getComputedStyle(el, part).content);
  function readPage() {
    const solid = [];
    const lines = [];
    const keep = (list, r) => {
      if (r.width > 0.5 && r.height > 0.5 && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight) {
        list.push(rect(r.left, r.top, r.right, r.bottom));
      }
    };
    const range = document.createRange();
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child.nodeType === Node.TEXT_NODE) {
          if (!child.data.trim()) continue;
          range.selectNodeContents(child);
          for (const r of range.getClientRects()) keep(solid, r);
        } else if (child.nodeType === Node.ELEMENT_NODE) {
          const tag = child.localName;
          if (tag === "script" || tag === "style" || child.classList.contains("unmaze-mark") || !visible(child)) continue;
          const r = child.getBoundingClientRect();
          if (MEDIA.has(tag)) { keep(solid, r); continue; }
          const style = getComputedStyle(child);
          const wholePage = r.width > innerWidth * 0.6 && r.height > innerHeight * 0.6;
          // A colored block with no words is a bar, a dot or a swatch: something to see, not empty space.
          const shape = !child.textContent.trim() && !child.childElementCount && drawn(child, style);
          const icon = written(child, "::before") || written(child, "::after");
          if ((style.backgroundImage.includes("url(") || shape || icon) && !wholePage) keep(solid, r);
          for (const side of ["Top", "Right", "Bottom", "Left"]) {
            if (!parseFloat(style[`border${side}Width`]) || style[`border${side}Style`] === "none") continue;
            keep(lines, side === "Top" ? new DOMRect(r.left, r.top, r.width, 1)
              : side === "Bottom" ? new DOMRect(r.left, r.bottom - 1, r.width, 1)
              : side === "Left" ? new DOMRect(r.left, r.top, 1, r.height) : new DOMRect(r.right - 1, r.top, 1, r.height));
          }
          walk(child.shadowRoot || child);
        }
      }
    };
    walk(document.body);
    return { solid, lines };
  }

  // Where an element's own words and pictures are; a plain heading is as wide as the page around it.
  function extent(el, solid) {
    const r = el.getBoundingClientRect();
    const whole = rect(r.left, r.top, r.right, r.bottom);
    const parts = drawn(el) ? [] : solid.filter((s) => inside(s, whole, -1));
    if (parts.length) {
      for (const child of [...el.querySelectorAll("*")].slice(0, 400)) {
        const c = child.getBoundingClientRect();
        if (c.width > 1 && c.height > 1 && visible(child) && drawn(child)) parts.push(rect(c.left, c.top, c.right, c.bottom));
      }
    }
    if (!parts.length) return whole;
    return rect(Math.min(...parts.map((s) => s.l)), Math.min(...parts.map((s) => s.t)),
      Math.max(...parts.map((s) => s.r)), Math.max(...parts.map((s) => s.b)));
  }

  // An outline a few pixels out, pulled in on any side where it would run through a neighbour.
  function outline(target, solid) {
    const others = solid.filter((s) => !inside(s, target, -1) && hit(s, target, 10));
    const box = { ...target };
    for (const [side, sign] of [["l", -1], ["t", -1], ["r", 1], ["b", 1]]) {
      for (const gap of [6, 5, 4, 3, 2]) {
        box[side] = target[side] + sign * gap;
        const strip = { ...box };
        const inner = { l: "r", r: "l", t: "b", b: "t" }[side];
        strip[inner] = box[side] - sign * 3;
        if (!others.some((s) => hit(s, strip))) break;
      }
    }
    return rect(clamp(box.l, 1, innerWidth - 1), clamp(box.t, 1, innerHeight - 1),
      clamp(box.r, 1, innerWidth - 1), clamp(box.b, 1, innerHeight - 1));
  }

  // The empty spot closest to a mark, or null.
  function freeSpot(mark, w, h, boxes, taken, page) {
    const zone = rect(mark.box.l - REACH - w, mark.box.t - REACH - h, mark.box.r + REACH + w, mark.box.b + REACH + h);
    const solid = page.solid.filter((s) => hit(s, zone));
    const lines = page.lines.filter((s) => hit(s, zone));
    const others = boxes.filter((b) => b !== mark.box);
    const want = middle(mark.box);
    let best = null;
    const consider = (l, t) => {
      const spot = rect(l, t, l + w, t + h);
      if (spot.l < EDGE || spot.t < EDGE || spot.r > innerWidth - EDGE || spot.b > innerHeight - EDGE) return;
      const gap = distance(spot, mark.box);
      const within = inside(spot, mark.box, 5);
      if (gap > REACH || (gap < 3 && !within)) return;
      const at = middle(spot);
      let score = gap + 0.06 * Math.hypot(at.x - want.x, at.y - want.y) + (within ? 20 : 0);
      if (best && score >= best.score) return;
      if (solid.some((s) => hit(spot, s, 2)) || taken.some((s) => hit(spot, s, 4))) return;
      if (others.some((b) => hit(spot, b, 4) && !inside(spot, b, 5))) return;
      const nextOther = Math.min(REACH, ...others.map((b) => distance(spot, b)));
      // Straight beside its mark, a label can only be read as that mark's.
      const beside = Math.abs(at.y - want.y) < 3 && gap < 9;
      score += (beside ? 0 : Math.max(0, 16 - Math.max(0, nextOther - gap))) + (lines.some((s) => hit(spot, s)) ? 12 : 0);
      // On another row, right beside that row's words, a label reads as theirs.
      const sameRow = spot.t < mark.box.b && spot.b > mark.box.t;
      if (!sameRow && solid.some((s) => !inside(s, mark.box) && s.t < at.y && s.b > at.y && distance(spot, s) < 14)) score += 14;
      if (best && score >= best.score) return;
      let line = null;
      if (gap > 9) {
        const end = { x: clamp(at.x, mark.box.l, mark.box.r), y: clamp(at.y, mark.box.t, mark.box.b) };
        const start = { x: clamp(end.x, spot.l, spot.r), y: clamp(end.y, spot.t, spot.b) };
        const steps = Math.ceil(Math.hypot(end.x - start.x, end.y - start.y) / 3);
        for (let i = 1; i < steps; i += 1) {
          const x = start.x + ((end.x - start.x) * i) / steps;
          const y = start.y + ((end.y - start.y) * i) / steps;
          const dot = rect(x - 1.5, y - 1.5, x + 1.5, y + 1.5);
          if (solid.some((s) => hit(dot, s)) || others.some((b) => hit(dot, b)) || taken.some((s) => hit(dot, s))) return;
        }
        line = { start, end };
      }
      best = { score, spot, line };
    };
    for (const l of [mark.box.r + 5, mark.box.l - w - 5]) consider(l, want.y - h / 2);
    for (const t of [mark.box.t - h - 4, mark.box.b + 4]) for (const l of [want.x - w / 2, mark.box.l, mark.box.r - w]) consider(l, t);
    for (let t = zone.t; t <= zone.b - h; t += 4) for (let l = zone.l; l <= zone.r - w; l += 4) consider(l, t);
    return best;
  }

  function place(marks, tags, page) {
    const boxes = marks.map((m) => m.box);
    const labelled = marks.map((m, i) => i).filter((i) => tags[i]);
    for (const order of [labelled, [...labelled].reverse()]) {
      const spots = [];
      const taken = [];
      const done = order.every((i) => {
        const found = freeSpot(marks[i], Math.ceil(tags[i].offsetWidth), Math.ceil(tags[i].offsetHeight), boxes, taken, page);
        if (found) { spots[i] = found; taken.push(found.spot); }
        return Boolean(found);
      });
      if (done) return spots;
    }
    return null;
  }

  // No empty spot even for a number: the corner of the mark that covers the fewest things.
  function cornerSpots(marks, tags, page) {
    const taken = [];
    return marks.map((m, i) => {
      if (!tags[i]) return undefined;
      const [w, h] = [tags[i].offsetWidth, tags[i].offsetHeight];
      const { l, t, r, b } = m.box;
      const spots = [[l - w - 3, (t + b - h) / 2], [r + 3, (t + b - h) / 2], [r, t - h], [l - w, t - h], [r, b], [l - w, b]]
        .map(([x, y]) => [clamp(x, EDGE, innerWidth - w - EDGE), clamp(y, EDGE, innerHeight - h - EDGE)])
        .map(([x, y]) => rect(x, y, x + w, y + h));
      const cost = (s) => page.solid.filter((o) => hit(s, o)).length + 100 * taken.filter((o) => hit(s, o)).length;
      const spot = spots.reduce((a, s) => (cost(s) < cost(a) ? s : a));
      taken.push(spot);
      return { spot, line: null };
    });
  }

  const percent = (v, whole) => Math.round((v / whole) * 1000) / 10;

  window.__unmazeMark = (items) => {
    window.__unmazeUnmark();
    const found = (items || [])
      .map((it) => ({ el: it.sel ? document.querySelector(it.sel) : byText(it.text || ""), label: (it.label || "").trim() }))
      .filter((it) => it.el);
    // Scroll first: a later mark can move the page under an earlier one.
    for (const { el } of [...found].reverse()) el.scrollIntoView({ block: "nearest", behavior: "instant" });
    const page = readPage();
    const marks = [];
    for (const { el, label } of found) {
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2 || r.right < 2 || r.bottom < 2 || r.left > innerWidth - 2 || r.top > innerHeight - 2) continue;
      marks.push({ label, box: outline(extent(el, page.solid), page.solid) });
    }
    if (!marks.length) return JSON.stringify({ drawn: 0, numbered: false, marks: [] });

    const host = document.createElement("div");
    host.className = "unmaze-mark";
    host.setAttribute("aria-hidden", "true");
    document.body.appendChild(host);
    // An open <dialog> sits above every z-index; a popover can sit above the dialog.
    try { host.popover = "manual"; host.showPopover(); } catch { /* older browser: the z-index has to do */ }
    const add = (cls, text) => {
      const el = document.createElement("div");
      el.className = cls;
      if (text) el.textContent = text;
      host.appendChild(el);
      return el;
    };
    for (const { box } of marks) {
      Object.assign(add("um-box").style, { left: `${box.l}px`, top: `${box.t}px`, width: `${box.r - box.l}px`, height: `${box.b - box.t}px` });
    }
    let tags = marks.map((m) => (m.label ? add("um-tag", m.label) : null));
    let spots = place(marks, tags, page);
    const numbered = !spots;
    let covers = false;
    if (numbered) {
      tags.forEach((tag) => tag && tag.remove());
      let n = 0;
      tags = marks.map((m) => (m.label ? add("um-tag um-num", String((n += 1))) : null));
      spots = place(marks, tags, page);
      if (!spots) {
        spots = cornerSpots(marks, tags, page);
        covers = spots.some((s) => s && page.solid.some((o) => hit(s.spot, o)));
      }
    }
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    spots.forEach((s, i) => {
      if (!s) return;
      Object.assign(tags[i].style, { left: `${s.spot.l}px`, top: `${s.spot.t}px` });
      if (!s.line) return;
      for (const [color, width] of [["#fff", 4], [RED, 2]]) {
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        const at = { x1: s.line.start.x, y1: s.line.start.y, x2: s.line.end.x, y2: s.line.end.y, stroke: color, "stroke-width": width };
        for (const [k, v] of Object.entries(at)) line.setAttribute(k, v);
        svg.appendChild(line);
      }
    });
    host.prepend(svg);
    const out = {
      drawn: marks.length,
      numbered,
      marks: marks.map(({ label, box }) => ({
        kind: "box",
        x: percent(box.l, innerWidth), y: percent(box.t, innerHeight),
        w: percent(box.r - box.l, innerWidth), h: percent(box.b - box.t, innerHeight),
        ...(label ? { label } : {}),
      })),
    };
    if (covers) out.covers = true;
    return JSON.stringify(out);
  };
  window.__unmazeUnmark = () => document.querySelectorAll(".unmaze-mark").forEach((m) => m.remove());
  return "ready";
})();
