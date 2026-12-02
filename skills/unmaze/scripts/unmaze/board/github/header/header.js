// ---------- header pills ----------
function reviewPill() { return reviewPillFor(model, !!document.querySelector("[data-appr-chip]")); }
function checksPill() {
  const c = model.checks;
  if (!c || !c.summary || !c.summary.total) return null;
  const s = c.summary;
  if (s.failed) return { cls: "gh-bad", ico: "✕", text: s.failed + " failed", long: " of " + plural(s.total, "check") };
  if (s.pending) return { cls: "gh-wait", ico: "●", text: s.pending + " running", long: " of " + plural(s.total, "check") };
  return { cls: "gh-ok", ico: "✓", text: s.total === 1 ? "Check passed" : "Checks passed", long: " · " + s.total };
}
function pill(info, section) {
  const button = boardElement("gh-pill", {
    connection: section === "connection", icon: info.ico, label: info.text, detail: info.long,
  });
  button.dataset.ghOpen = section;
  button.classList.add(info.cls);
  button.setAttribute("aria-label", info.text + (info.long || "") + " — open GitHub panel");
  return button;
}
function connPill() {
  let text = "GitHub…", long = "";
  if (conn.state === "checking") text = "GitHub…";
  else if (conn.state === "live") { text = "Live"; long = conn.lastUpdate ? " · " + ago(new Date(conn.lastUpdate).toISOString()) : ""; }
  else if (conn.state === "connecting") text = "Connecting to GitHub…";
  else if (conn.state === "offline" || conn.state === "ready") {
    text = snap ? "Snapshot" : "No snapshot";
    long = snap ? " · " + ago(snap.fetched_at) : "";
  }
  const button = pill({ cls: "gh-conn", text, long }, "connection");
  button.classList.add("is-" + (conn.state === "ready" ? "offline" : conn.state));
  button.querySelector(".gh-long")?.classList.add("gh-age");
  return button;
}
function renderHeader() {
  const haveData = !!snap || Object.keys(liveAt).length > 0;
  if (!haveData) {
    statusEl.replaceChildren(connPill());
    return;
  }
  const open = openThreads().length;
  const threadStatus = {
    cls: open ? "gh-wait" : "gh-muted", ico: "💬", text: String(open),
    long: open === 1 ? " open thread" : " open threads",
  };
  const statuses = [[reviewPill(), "reviews"], [checksPill(), "checks"], [threadStatus, "threads"]];
  const buttons = statuses.filter(([info]) => info).map(([info, section]) => pill(info, section));
  statusEl.replaceChildren(...buttons, connPill());
}
