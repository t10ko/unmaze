// ---------- live connection through the viewer's claude.ai connector ----------
function codeOf(e) { return (e && typeof e.code === "string") ? e.code : "upstream_error"; }
function setConn(state, reason) {
  conn.state = state; conn.reason = reason || "";
  if (state === "live") rememberNoConnector(false);
  else if (conn.fromClick && ["not-added", "server_not_connected", "server_not_found", "no-connectors"].includes(conn.reason)) rememberNoConnector(true);
  renderHeader();
  if (dialog.open) renderDialog();
}
const AUTHZ = new Set(["needs_reauth", "server_not_connected", "blocked_by_policy", "approval_required", "not_in_manifest", "selection_required", "server_not_found", "not_granted", "capability_disabled", "capability_removed"]);
function baseInput() { return { owner: PR.owner, repo: PR.repo, pullNumber: PR.number }; }
async function schemaEnum(tool, prop) {
  try {
    const d = await conn.mcp.describeTool(SERVER, tool);
    const p = d && d.inputSchema && d.inputSchema.properties && d.inputSchema.properties[prop];
    if (p && Array.isArray(p.enum)) return p.enum.map(String);
  } catch (_) {}
  return null;
}
function pick(list, wanted, pattern) {
  if (!list) return wanted[0];
  for (const w of wanted) if (list.includes(w)) return w;
  return (pattern && list.find((m) => pattern.test(m))) || null;
}

// Live payloads: GitHub REST-style objects; anything unrecognised returns null (keep the snapshot).
function asList(p, keys) {
  if (Array.isArray(p)) return p;
  if (p && typeof p === "object") for (const k of keys) if (Array.isArray(p[k])) return p[k];
  return null;
}
function who(o) {
  const u = o && (o.user || o.author);
  if (u && typeof u === "object") return String(u.login || u.name || "ghost");
  if (typeof u === "string") return u;
  return "ghost";
}
function when(o) { return (o && (o.created_at || o.createdAt || o.submitted_at || o.submittedAt || o.updated_at)) || null; }
function urlOf(o) { return safeUrl(o && (o.html_url || o.url)); }
const norm = {
  pr(p) {
    if (!p || typeof p !== "object" || Array.isArray(p)) return null;
    const st = String(p.state || "").toUpperCase();
    if (!st) return null;
    const merged = !!(p.merged || p.merged_at || p.mergedAt);
    return {
      prState: merged ? "MERGED" : (st === "CLOSED" ? "CLOSED" : "OPEN"),
      isDraft: !!(p.draft || p.isDraft),
      head: (p.head && p.head.sha) || p.headRefOid || null,
    };
  },
  reviews(p) {
    const list = asList(p, ["reviews", "items", "nodes", "data"]);
    if (!list) return null;
    const latest = new Map();
    const conv = [];
    list.forEach((r) => {
      const st = String((r && r.state) || "").toUpperCase();
      if (!STATE_LABEL[st]) return;
      const a = who(r);
      const prev = latest.get(a);
      if (st !== "COMMENTED" || !prev) {
        if (!prev || String(when(r)) >= String(prev.submitted_at)) latest.set(a, { author: a, state: st, submitted_at: when(r), url: urlOf(r) });
      }
      const body = String(r.body || "").trim();
      if (body) conv.push({ kind: "review", author: a, state: st, body, created_at: when(r), url: urlOf(r) });
    });
    const reviews = Array.from(latest.values());
    let decision = null;
    if (reviews.some((r) => r.state === "CHANGES_REQUESTED")) decision = "CHANGES_REQUESTED";
    else if (reviews.some((r) => r.state === "APPROVED")) decision = "APPROVED";
    return { reviews, decision, reviewConversation: conv };
  },
  threads(p) {
    const list = asList(p, ["threads", "reviewThreads", "comments", "items", "nodes", "data"]);
    if (!list) return null;
    const known = new Map();
    model.threads.forEach((t) => { const u = t.comments[0] && t.comments[0].url; if (u) known.set(u, t); });
    if (list.length && list.every((x) => x && Array.isArray(x.comments || (x.comments && x.comments.nodes)))) {
      return list.map((x) => {
        const cs = Array.isArray(x.comments) ? x.comments : x.comments.nodes;
        const comments = cs.map((c) => ({ author: who(c), body: String(c.body || ""), created_at: when(c), url: urlOf(c) }));
        const side = String(x.diffSide || x.side || "RIGHT").toUpperCase() === "LEFT" ? "LEFT" : "RIGHT";
        return {
          path: String(x.path || ""), line: x.line || null, start_line: x.startLine || x.start_line || null,
          original_line: x.originalLine || x.original_line || null, side,
          is_resolved: !!(x.isResolved || x.is_resolved), is_outdated: !!(x.isOutdated || x.is_outdated),
          is_file: String(x.subjectType || x.subject_type || "").toUpperCase() === "FILE", comments,
        };
      }).filter((t) => t.path && t.comments.length);
    }
    const roots = new Map(), order = [];
    const byId = new Map(list.map((c) => [c && c.id, c]));
    list.forEach((c) => {
      if (!c || !c.path) return;
      let root = c;
      let guard = 0;
      while (root.in_reply_to_id && byId.get(root.in_reply_to_id) && guard++ < 50) root = byId.get(root.in_reply_to_id);
      const key = root.id != null ? root.id : c.id;
      if (!roots.has(key)) {
        const side = String(root.side || "RIGHT").toUpperCase() === "LEFT" ? "LEFT" : "RIGHT";
        const prior = known.get(urlOf(root));
        roots.set(key, {
          path: String(root.path), line: root.line || null, start_line: root.start_line || null,
          original_line: root.original_line || null, side,
          is_resolved: prior ? prior.is_resolved : false,
          is_outdated: root.line == null && root.position == null,
          is_file: String(root.subject_type || "").toLowerCase() === "file", comments: [],
        });
        order.push(key);
      }
      roots.get(key).comments.push({ author: who(c), body: String(c.body || ""), created_at: when(c), url: urlOf(c) });
    });
    return order.map((k) => roots.get(k));
  },
  conversation(p) {
    const list = asList(p, ["comments", "items", "nodes", "data"]);
    if (!list) return null;
    return list.filter((c) => c && typeof c === "object").map((c) => ({ kind: "comment", author: who(c), state: null, body: String(c.body || ""), created_at: when(c), url: urlOf(c) }));
  },
  checks(p) {
    let items = null;
    const runs = asList(p, ["check_runs", "checkRuns", "items"]);
    if (runs) {
      // A cancelled run that a newer run of the same name replaced (a re-run or a re-triggered workflow) is not
      // counted. These runs carry no workflow name, so same-named runs of different workflows all stay.
      const named = runs.filter((r) => r && r.name);
      const at = (r) => String(r.started_at || r.startedAt || "~");
      const newest = new Map();
      named.forEach((r) => { if (!newest.has(r.name) || at(r) > newest.get(r.name)) newest.set(r.name, at(r)); });
      const replaced = (r) => String(r.conclusion || "").toLowerCase() === "cancelled" && at(r) < newest.get(r.name);
      items = named.filter((r) => !replaced(r)).map((r) => {
        const status = String(r.status || "").toLowerCase(), concl = String(r.conclusion || "").toLowerCase();
        let state = "pending";
        if (status === "completed") {
          if (concl === "success") state = "passed";
          else if (["skipped", "neutral", "stale"].includes(concl)) state = "skipped";
          else if (concl) state = "failed";
        }
        return { name: String(r.name), state, url: safeUrl(r.html_url || r.details_url || r.detailsUrl), group: "" };
      });
    } else if (p && Array.isArray(p.statuses)) {
      items = p.statuses.map((s) => {
        const st = String(s.state || "").toLowerCase();
        return { name: String(s.context || "status"), state: st === "success" ? "passed" : (st === "failure" || st === "error") ? "failed" : "pending", url: safeUrl(s.target_url), group: "" };
      });
    }
    if (!items) return null;
    const order = { failed: 0, pending: 1, passed: 2, skipped: 3 };
    items.sort((a, b) => (order[a.state] - order[b.state]) || a.name.localeCompare(b.name));
    const summary = { passed: 0, failed: 0, pending: 0, skipped: 0 };
    items.forEach((i) => { summary[i.state] += 1; });
    summary.total = items.length;
    return { summary, items, truncated: false };
  },
};
let reviewConv = null, commentConv = null;
function applySection(key, payload, storedAt) {
  const out = norm[key](payload);
  if (out == null) { liveShapeErr[key] = true; return; }
  liveShapeErr[key] = false;
  liveAt[key] = storedAt || Date.now();
  conn.lastUpdate = Math.max(conn.lastUpdate || 0, liveAt[key]);
  if (key === "pr") { model.prState = out.prState; model.isDraft = out.isDraft; if (out.head) PR.head_sha = out.head; }
  else if (key === "reviews") {
    model.reviews = out.reviews;
    document.dispatchEvent(new CustomEvent("unmaze:gh-reviews", { detail: { reviews: out.reviews } }));
    model.decision = out.decision || (model.decision === "APPROVED" || model.decision === "CHANGES_REQUESTED" ? "REVIEW_REQUIRED" : model.decision);
    reviewConv = out.reviewConversation;
  } else if (key === "threads") { model.threads = out; model.threadsTruncated = false; localThreads.length = 0; renderThreads(); }
  else if (key === "conversation") { commentConv = out; }
  else if (key === "checks") { model.checks = out; }
  if ((key === "reviews" || key === "conversation") && (reviewConv || commentConv)) {
    const merged = (commentConv || model.conversation.filter((c) => c.kind === "comment"))
      .concat(reviewConv || model.conversation.filter((c) => c.kind === "review"));
    merged.sort((a, b) => String(a.created_at || "").localeCompare(String(b.created_at || "")));
    model.conversation = merged;
  }
  renderHeader();
  if (dialog.open) renderDialog();
}
function stopWatches() { conn.unsubs.forEach((u) => { try { u(); } catch (_) {} }); conn.unsubs = []; }
function retract(reason) {
  stopWatches();
  Object.keys(liveAt).forEach((k) => delete liveAt[k]);
  model = fromSnapshot();
  renderThreads();
  setConn("offline", reason);
}
async function startLive() {
  const mcp = conn.mcp;
  const methods = await schemaEnum(READ_TOOL, "method");
  const plan = {
    pr: pick(methods, ["get"]),
    reviews: pick(methods, ["get_reviews"], /review(?!_comment)s?$/),
    threads: pick(methods, ["get_review_threads", "get_review_comments"], /review_(thread|comment)/),
    conversation: pick(methods, ["get_comments"], /^get_comments$/),
    checks: pick(methods, ["get_check_runs", "get_status"], /check|status/),
  };
  Object.entries(plan).forEach(([key, method]) => {
    if (!method) { liveShapeErr[key] = true; return; }
    const input = Object.assign({ method }, baseInput());
    try {
      const unsub = mcp.watchTool(SERVER, READ_TOOL, input, (ev) => {
        if (!ev) return;
        if (ev.type === "data") {
          const r = ev.result || {};
          applySection(key, r.payload !== undefined ? r.payload : r.structuredContent, r.cache && r.cache.storedAt);
        } else if (ev.type === "error") {
          const code = codeOf(ev.error);
          if (AUTHZ.has(code)) retract(code);
          else if (code === "tool_error" || code === "bad_request") { liveShapeErr[key] = true; renderHeader(); }
        }
      }, { refetchInterval: REFRESH_MS });
      conn.unsubs.push(unsub);
    } catch (_) { liveShapeErr[key] = true; }
  });
  setConn("live");
}
async function connect(fromClick) {
  conn.fromClick = !!fromClick;
  if (!cfg.live_supported) return setConn("offline", "unsupported-host");
  const api = window.claude;
  if (!api || typeof api.use !== "function") return setConn("offline", "outside");
  let mcp = null;
  try { mcp = await api.use("mcp"); } catch (_) { mcp = null; }
  if (!mcp) return setConn("offline", "no-connectors");
  conn.mcp = mcp;
  let listed = null;
  try { listed = await mcp.listTools(SERVER); } catch (e) { return setConn("offline", codeOf(e)); }
  const srv = ((listed && listed.servers) || []).find((s) => s && s.server === SERVER);
  if (!srv || !Array.isArray(srv.tools) || !srv.tools.length) return setConn("offline", "not-added");
  if (srv.authStatus === "needs_reauth") return setConn("offline", "needs_reauth");
  let perm = "prompt";
  try {
    const perms = await api.use("permissions");
    if (perms) perm = await perms.state("mcp:" + SERVER).catch(() => "prompt");
  } catch (_) {}
  if (perm === "denied") return setConn("offline", "denied");
  if (perm !== "granted" && !fromClick) return setConn("ready");
  setConn("connecting");
  try {
    const res = await mcp.callTool(SERVER, READ_TOOL, Object.assign({ method: "get" }, baseInput()));
    applySection("pr", res && (res.payload !== undefined ? res.payload : res.structuredContent), res && res.cache && res.cache.storedAt);
  } catch (e) {
    const code = codeOf(e);
    if (code === "tool_error" || code === "bad_request") return setConn("offline", "bad-shape");
    return setConn("offline", code);
  }
  await startLive();
}
