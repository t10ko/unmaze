// ---------- fresher snapshot from the board's shared db (no rebuild, no republish) ----------
function newerThan(a, b) {
  const ta = Date.parse(a || ""), tb = Date.parse(b || "");
  return isFinite(ta) && (!isFinite(tb) || ta > tb);
}
function adoptSnapshot(raw) {
  if (!raw || typeof raw !== "object") return;
  const want = (PR.owner + "/" + PR.repo + "#" + PR.number).toLowerCase();
  if (String(raw.pr || "").toLowerCase() !== want || !newerThan(raw.fetched_at, snap && snap.fetched_at)) return;
  let doc; try { doc = JSON.parse(JSON.stringify(raw)); } catch (_) { return; }
  const arr = (v) => (Array.isArray(v) ? v : []);
  doc.reviews = arr(doc.reviews); doc.requested_reviewers = arr(doc.requested_reviewers);
  doc.threads = arr(doc.threads); doc.conversation = arr(doc.conversation);
  if (!doc.checks || typeof doc.checks !== "object" || !doc.checks.summary) doc.checks = null;
  snap = doc;
  const fresh = fromSnapshot();
  // Sections a live connector already feeds stay live; the rest take the newer snapshot.
  if (!liveAt.pr) { model.prState = fresh.prState; model.isDraft = fresh.isDraft; }
  model.requested = fresh.requested;
  if (!liveAt.checks) model.checks = fresh.checks;
  if (!liveAt.reviews) {
    model.reviews = fresh.reviews; model.decision = fresh.decision;
    document.dispatchEvent(new CustomEvent("unmaze:gh-reviews", { detail: { reviews: fresh.reviews } }));
  }
  if (!liveAt.reviews && !liveAt.conversation) model.conversation = fresh.conversation;
  if (!liveAt.threads) { model.threads = fresh.threads; model.threadsTruncated = fresh.threadsTruncated; renderThreads(); }
  renderHeader();
  if (dialog.open) renderDialog();
}
async function watchSnapshotDoc() {
  const api = window.claude;
  if (!api || typeof api.use !== "function") return;
  let db = null;
  try { db = await api.use("db"); } catch (_) { db = null; }
  if (!db) return;  // a board published without `db`, or a viewer who can't read it: keep the built-in snapshot
  try {
    db.doc("github/snapshot").onSnapshot((d) => { if (d && d.exists) adoptSnapshot(d.data()); }, () => {});
  } catch (_) {}
}
