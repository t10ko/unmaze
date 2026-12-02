"use strict";
const dataEl = document.getElementById("gh-data");
const statusEl = document.getElementById("gh-status");
const dialog = document.getElementById("gh-dialog");
const dialogBody = document.getElementById("gh-dialog-body");
if (!dataEl || !statusEl || !dialog || !dialogBody) return;
let cfg;
try { cfg = JSON.parse(dataEl.textContent || "{}"); } catch (_) { return; }
const PR = cfg.pr || {};
const SERVER = cfg.connector || "GitHub";
const READ_TOOL = "pull_request_read";
const REVIEW_WRITE_TOOL = "pull_request_review_write";
const LINE_COMMENT_TOOL = "add_comment_to_pending_review";
const ISSUE_COMMENT_TOOL = "add_issue_comment";
const REFRESH_MS = 60000;

let snap = cfg.snapshot || null;  // replaced by a newer `github/snapshot` doc from the board's db
const fromSnapshot = () => ({
  prState: snap ? snap.state : null,
  isDraft: snap ? !!snap.is_draft : false,
  decision: snap ? snap.review_decision : null,
  reviews: snap ? (snap.reviews || []) : [],
  requested: snap ? (snap.requested_reviewers || []) : [],
  checks: snap ? (snap.checks || null) : null,
  threads: snap ? (snap.threads || []) : [],
  threadsTruncated: snap ? !!snap.threads_truncated : false,
  conversation: snap ? (snap.conversation || []) : [],
});
let model = fromSnapshot();
const liveAt = {};        // section -> ms when live data last arrived
const liveShapeErr = {};  // section -> true when live data came back in a shape we can't read
const localThreads = [];  // comments posted from this page, shown until the next live refresh
const conn = { state: "checking", reason: "", mcp: null, unsubs: [], lastUpdate: null };
