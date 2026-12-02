const REASONS = {
  outside: "This copy of the board isn't open on claude.ai, so it can't reach GitHub.",
  "no-connectors": "This view can't use claude.ai connectors. Open the board on claude.ai, signed in to the board owner's organization.",
  "not-added": "Your claude.ai account has no connector named “" + SERVER + "”.",
  server_not_connected: "Your claude.ai account has no connector named “" + SERVER + "”.",
  server_not_found: "The “" + SERVER + "” connector no longer exists in your claude.ai account.",
  needs_reauth: "Your “" + SERVER + "” connector needs to sign in to GitHub again (claude.ai → Settings → Connectors).",
  denied: "GitHub is turned off for this board.",
  not_in_manifest: "GitHub is turned off for this board.",
  selection_required: "You have more than one connector named “" + SERVER + "”; pick one in the prompt claude.ai shows, then reload.",
  blocked_by_policy: "Your organization blocks the GitHub connector for this board.",
  approval_required: "GitHub needs your approval before this board can read it.",
  "unsupported-host": "Live updates work only for PRs on github.com.",
  "bad-shape": "The GitHub connector answered in a shape this board can't read.",
};
const NOCONN_KEY = "unmaze-gh-no-connector";
function rememberNoConnector(on) {
  try { if (on) localStorage.setItem(NOCONN_KEY, "1"); else localStorage.removeItem(NOCONN_KEY); } catch (_) {}
}
function knownNoConnector() {
  try { return localStorage.getItem(NOCONN_KEY) === "1"; } catch (_) { return false; }
}
function connectionBox() {
  const setupSteps = () => boardElement("gh-setup-steps", { server: SERVER });
  const noSnapshot = "No snapshot of reviews, checks or comments was saved for this board.";
  if (conn.state === "live") {
    return boardElement("gh-live", {
      updated: conn.lastUpdate ? " Last update: " + ago(new Date(conn.lastUpdate).toISOString()) + "." : "",
    });
  }
  if (conn.state === "ready") {
    const retry = knownNoConnector();
    return boardElement("gh-ready", {
      heading: snap ? "Showing a snapshot from " + ago(snap.fetched_at) : "No GitHub snapshot",
      snapshot: snap ? "Reviews, checks and comments as of " + absTime(snap.fetched_at) + "." : noSnapshot,
      steps: setupSteps(), server: SERVER, retry, firstTry: !retry,
    });
  }
  if (conn.state === "checking" || conn.state === "connecting") {
    return boardElement("gh-connecting", {
      heading: conn.state === "checking" ? "Checking for a GitHub connection…" : "Connecting to GitHub…",
    });
  }
  const reason = conn.reason;
  const needsSetup = ["not-added", "server_not_connected", "server_not_found", "no-connectors"].includes(reason);
  return boardElement("gh-offline", {
    reason: REASONS[reason] || "GitHub didn't answer (" + (reason || "unknown") + ").",
    snapshot: snap ? "You're seeing a snapshot taken " + ago(snap.fetched_at) + " (" + absTime(snap.fetched_at) + ")." : noSnapshot,
    steps: needsSetup ? setupSteps() : null,
    permissions: reason === "denied" || reason === "not_in_manifest",
    retry: reason === "approval_required" || (reason && !REASONS[reason]),
  });
}
