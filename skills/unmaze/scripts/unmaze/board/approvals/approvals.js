(() => {
  const el = document.getElementById("appr-data");
  if (!el) return;
  let data; try { data = JSON.parse(el.textContent); } catch (_) { return; }
  document.querySelectorAll(".hunk-card[data-path]").forEach((card) => {
    const labels = data.files[card.dataset.path];
    const wrap = card.querySelector(".hunk-title-wrap");
    if (!labels || !wrap || wrap.querySelector(".appr-tag")) return;
    const tag = boardElement("owner-tag", { owners: labels.join(" or ") });
    tag.title = "Needs one approval from " + labels.join(" or ");
    wrap.appendChild(tag);
  });
  const name = (o) => o.replace(/^@/, "");
  const label = (o) => { const n = name(o); return n.includes("/") ? n.slice(n.indexOf("/") + 1) : n; };
  // true / false, or null when the owner is a team whose members can't be read.
  const covers = (owner, login) => {
    const n = name(owner);
    if (!n.includes("/")) return n.toLowerCase() === login.toLowerCase();
    const team = data.members[n];
    return Array.isArray(team) ? team.some((m) => m.toLowerCase() === login.toLowerCase()) : null;
  };
  const size = (o) => { const n = name(o); if (!n.includes("/")) return 1; const t = data.members[n]; return Array.isArray(t) ? t.length : Infinity; };
  // The author's own team first when someone else in it can approve; else the most specific owner.
  const authorsTeam = (o) => {
    const n = name(o); const t = n.includes("/") ? data.members[n] : null;
    if (!data.author || !Array.isArray(t)) return false;
    const logins = new Set(t.map((m) => String(m).toLowerCase()));
    return logins.has(String(data.author).toLowerCase()) && logins.size > 1;
  };
  const onlyAuthor = (o) => {
    const n = name(o); const a = String(data.author || "").toLowerCase();
    if (!a) return false;
    if (!n.includes("/")) return n.toLowerCase() === a;
    const t = data.members[n];
    return Array.isArray(t) && t.length > 0 && t.every((m) => String(m).toLowerCase() === a);
  };
  const shortOf = (owners) => {
    const mine = owners.filter(authorsTeam);
    const others = owners.filter((o) => !onlyAuthor(o));
    const pool = mine.length ? mine : others.length ? others : owners;
    return label(pool.reduce((best, o) => (size(o) < size(best) ? o : best)));
  };
  function classes(pending, exclude) {
    const hits = new Map();
    for (const i of pending) {
      const usable = data.groups[i].owners.filter((o) => !exclude.has(o));
      if (!usable.length) return null;
      usable.forEach((o) => { if (!hits.has(o)) hits.set(o, new Set()); hits.get(o).add(i); });
    }
    const byKey = new Map();
    hits.forEach((set, o) => {
      const key = [...set].sort((a, b) => a - b).join(",");
      if (!byKey.has(key)) byKey.set(key, { owners: [], hits: set });
      byKey.get(key).owners.push(o);
    });
    return [...byKey.values()].sort((a, b) => b.hits.size - a.hits.size);
  }
  function minCover(list, pending) {
    const full = (combo) => pending.every((i) => combo.some((c) => c.hits.has(i)));
    let budget = 200000, found = null;
    const pickFrom = (start, k, combo) => {
      if (found || budget <= 0) return;
      if (combo.length === k) { budget -= 1; if (full(combo)) found = combo.slice(); return; }
      for (let j = start; j < list.length && !found; j++) { combo.push(list[j]); pickFrom(j + 1, k, combo); combo.pop(); }
    };
    for (let k = 1; k <= list.length && !found && budget > 0; k++) pickFrom(0, k, []);
    if (found) return found;
    const left = new Set(pending), picked = [];
    while (left.size) {
      const best = list.reduce((a, b) => ([...b.hits].filter((i) => left.has(i)).length > [...a.hits].filter((i) => left.has(i)).length ? b : a));
      picked.push(best); best.hits.forEach((i) => left.delete(i));
    }
    return picked;
  }
  const out = (cover) => cover.map((c) => ({ labels: c.owners.map(label), short: shortOf(c.owners) }));
  function plan(pending) {
    if (!pending.length) return { needed: 0, plan: [], catchAll: [], alt: null };
    const list = classes(pending, new Set()) || [];
    const best = minCover(list, pending);
    const catchAll = pending.length > 1 ? list.filter((c) => c.hits.size === pending.length).flatMap((c) => c.owners) : [];
    let alt = null;
    if (catchAll.length) { const rest = classes(pending, new Set(catchAll)); alt = rest ? out(minCover(rest, pending)) : null; }
    return { needed: best.length, plan: out(best), catchAll: catchAll.map(label), alt };
  }
  const orText = (labels) => labels.length === 1 ? labels[0] : labels.slice(0, -1).join(", ") + " or " + labels[labels.length - 1];
  const planText = (p) => p.map((c) => c.labels.join(" or ")).join(", plus ");
  function planNodes(plan) {
    return plan.flatMap((group, index) => {
      const owners = boardElement("approval-group", { owners: group.labels.join(" or ") });
      return index ? [", plus ", owners] : [owners];
    });
  }
  function apply(reviews) {
    const approvers = reviews.filter((r) => r && r.state === "APPROVED" && r.author !== data.author).map((r) => String(r.author));
    data.groups.forEach((g, i) => {
      const by = [], maybe = [];
      approvers.forEach((a) => {
        const answers = g.owners.map((o) => covers(o, a));
        if (answers.includes(true)) by.push(a); else if (answers.includes(null)) maybe.push(a);
      });
      g.status = by.length ? "approved" : maybe.length ? "maybe" : "waiting";
      const card = document.querySelector('[data-appr-group="' + i + '"]');
      if (!card) return;
      card.className = "appr-group is-" + g.status;
      const st = card.querySelector("[data-appr-state]");
      if (!st) return;
      st.className = "appr-state is-" + g.status;
      st.textContent = by.length ? "Approved by " + by.join(", ")
        : maybe.length ? "Maybe approved by " + maybe.join(", ") + " (team list unreadable)" : "Waiting";
    });
    if (!data.groups.length) return;
    const pending = data.groups.map((g, i) => (g.status === "approved" ? -1 : i)).filter((i) => i >= 0);
    const anyDone = pending.length < data.groups.length;
    const p = plan(pending);
    const rest = anyDone ? " left" : "";
    const prefix = p.needed === 1 ? "One approval covers everything" + rest + ": "
      : "Fewest approvals that cover everything" + rest + ": " + p.needed + " — ";
    const lead = p.needed ? prefix + planText(p.plan) + "." : "Every group of code owners has approved.";
    const altText = p.alt ? "Without " + orText(p.catchAll) + ": " + planText(p.alt) + "." : "";
    const box = document.querySelector("[data-appr-summary]");
    if (box) {
      box.replaceChildren(boardFragment("approval-summary", {
        lead: p.needed ? [prefix, ...planNodes(p.plan), "."] : lead,
        alternative: p.alt ? planNodes(p.alt) : null,
        catchAll: p.alt ? orText(p.catchAll) : "",
      }));
    }
    const tone = p.needed ? "wait" : "ok";
    const text = !p.needed ? "Owners approved" : p.needed <= 2 ? "Needs " + p.plan.map((c) => c.short).join(" + ") : "Needs " + p.needed + " approvals";
    const chip = document.querySelector("[data-appr-chip]");
    if (chip) {
      chip.className = "appr-chip is-" + tone;
      chip.title = lead + (altText ? " " + altText : "");
      chip.setAttribute("aria-label", text + ": open Who approves what");
      const ico = chip.querySelector(".appr-ico"); if (ico) ico.textContent = p.needed ? "◷" : "✓";
      const t = chip.querySelector(".appr-text"); if (t) t.textContent = text;
    }
    const badge = document.querySelector(".arc-tab-appr .appr-count");
    if (badge) {
      const tip = p.needed ? p.needed + " approval" + (p.needed === 1 ? "" : "s") + " still needed" : "All code owners approved";
      badge.className = "appr-count is-" + tone;
      badge.textContent = p.needed ? String(p.needed) : "✓";
      badge.title = tip; badge.setAttribute("aria-label", tip);
    }
    const eyebrow = document.querySelector("#step-appr .eyebrow");
    if (eyebrow) eyebrow.textContent = p.needed ? "Approvals · " + p.needed + " still needed" : "Approvals · all owners approved";
  }
  // Newer reviews arrive from the GitHub panel (live connector or a fresher snapshot doc).
  document.addEventListener("unmaze:gh-reviews", (ev) => apply((ev.detail && ev.detail.reviews) || []));
})();
