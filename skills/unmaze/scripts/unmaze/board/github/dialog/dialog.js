function sourceNote(key) {
  if (liveShapeErr[key]) return "Live data for this part couldn't be read; showing the snapshot.";
  return !liveAt[key] && snap ? "From the snapshot taken " + ago(snap.fetched_at) + "." : "";
}

function reviewState(state) {
  return el("span", "gh-chip " + (STATE_CLASS[state] || "gh-muted"), STATE_LABEL[state] || state);
}

function reviewRow(review) {
  return boardElement("gh-review", {
    author: review.author, state: reviewState(review.state),
    time: timeEl(review.submitted_at), link: link(review.url, "↗"),
  });
}

const CHECK_ICONS = {
  passed: ["✓", "gh-ok"], failed: ["✕", "gh-bad"], pending: ["●", "gh-wait"], skipped: ["–", "gh-muted"],
};
function checkRow(check) {
  const [icon, tone] = CHECK_ICONS[check.state] || ["?", "gh-muted"];
  const row = boardElement("gh-check", {
    icon, name: check.name, group: check.group, link: link(check.url, "Details ↗"),
  });
  const badge = row.querySelector(".gh-ico");
  badge.classList.add(tone);
  badge.setAttribute("aria-label", check.state);
  return row;
}

function threadSummary(thread, index) {
  const first = thread.comments[0] || {};
  const text = String(first.body || "").replace(/\s+/g, " ").trim();
  const hasRow = placed.has(index);
  const row = boardElement("gh-thread-summary", {
    location: thread.path.split("/").pop() + ":" + lineLabel(thread).replace(/^L/, ""),
    author: first.author || "someone", age: ago(first.created_at),
    excerpt: text.length > 140 ? text.slice(0, 139) + "…" : text,
    outdated: thread.is_outdated, placed: hasRow, link: hasRow ? null : link(first.url, "Open ↗"),
  });
  row.querySelector("code").title = thread.path;
  if (hasRow) row.querySelector("[data-gh-jump]").dataset.ghJump = String(index);
  return row;
}

function conversationItem(item) {
  return boardElement("gh-conversation-item", {
    author: item.author, state: item.kind === "review" && item.state ? reviewState(item.state) : null,
    time: timeEl(item.created_at), link: link(item.url, "↗"), body: item.body ? renderBody(item.body) : null,
  });
}

function renderDialog() {
  const draft = dialogBody.querySelector(".gh-general textarea")?.value || "";
  const decision = reviewPillFor(model, false);
  const checks = model.checks;
  const checkRows = (checks?.items || []).map(checkRow);
  const summary = checks?.summary;
  const threads = allThreads();
  const openRows = threads.flatMap((thread, index) => thread.is_resolved ? [] : [threadSummary(thread, index)]);
  const resolved = threads.length - openRows.length;

  const view = boardFragment("gh-sections", {
    connection: connectionBox(),
    decision: [el("span", "gh-ico " + decision.cls, decision.ico + " "), el("strong", decision.cls, decision.text)],
    reviews: model.reviews.map(reviewRow), noReviews: !model.reviews.length,
    requested: model.requested.map((reviewer) => reviewer.replace(/^team:/, "team ")).join(", "),
    reviewsSource: sourceNote("reviews"),
    checks: checkRows, noChecks: !checkRows.length,
    checkSummary: summary ? [summary.passed + " passed", summary.failed + " failed", summary.pending + " running", summary.skipped + " skipped"].join(" · ") : "",
    checksTruncated: checkRows.length && checks.truncated, checksSource: sourceNote("checks"),
    threads: openRows, noThreads: !threads.length, resolved: resolved ? plural(resolved, "resolved thread") : "",
    threadsTruncated: model.threadsTruncated, threadsSource: sourceNote("threads"),
    conversation: model.conversation.slice().reverse().map(conversationItem), noConversation: !model.conversation.length,
    postButton: postButton("general"), conversationSource: sourceNote("conversation"),
  });
  view.querySelector(".gh-general textarea").value = draft;
  dialogBody.replaceChildren(view);
}

function openDialog(sectionId) {
  renderDialog();
  if (!dialog.open) { try { dialog.showModal(); } catch (_) { dialog.setAttribute("open", ""); } }
  const target = document.getElementById("gh-sec-" + sectionId);
  if (sectionId === "connection" || !target) dialog.scrollTop = 0;
  else target.scrollIntoView({ block: "start" });
}

dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
const WIDTH_KEY = "unmaze-gh-panel-width";
function setWide(on) {
  dialog.classList.toggle("is-wide", on);
  dialog.style.removeProperty("--gh-w");
  const btn = dialog.querySelector("[data-gh-wide]");
  if (btn) { btn.textContent = on ? "Narrower" : "Wider"; btn.setAttribute("aria-pressed", String(on)); }
  try { localStorage.setItem(WIDTH_KEY, on ? "wide" : "normal"); } catch (_) {}
}
try {
  const saved = localStorage.getItem(WIDTH_KEY);
  if (saved === "wide") setWide(true);
  else if (saved && /^\d+$/.test(saved)) dialog.style.setProperty("--gh-w", saved + "px");
} catch (_) {}
const grip = dialog.querySelector("[data-gh-resize]");
if (grip) {
  grip.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    grip.classList.add("is-dragging");
    grip.setPointerCapture(e.pointerId);
    const move = (ev) => {
      const w = Math.max(320, Math.min(window.innerWidth, window.innerWidth - ev.clientX));
      dialog.classList.remove("is-wide");
      dialog.style.setProperty("--gh-w", w + "px");
    };
    const up = () => {
      grip.classList.remove("is-dragging");
      grip.removeEventListener("pointermove", move);
      const w = parseInt(getComputedStyle(dialog).getPropertyValue("--gh-w"), 10);
      try { if (w) localStorage.setItem(WIDTH_KEY, String(w)); } catch (_) {}
      const btn = dialog.querySelector("[data-gh-wide]");
      if (btn) { btn.textContent = "Wider"; btn.setAttribute("aria-pressed", "false"); }
    };
    grip.addEventListener("pointermove", move);
    grip.addEventListener("pointerup", up, { once: true });
  });
}
