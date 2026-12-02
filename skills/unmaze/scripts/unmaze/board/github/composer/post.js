async function postLine(box) {
  const ta = box.querySelector("textarea");
  const body = ta.value.trim();
  if (!body) { setMsg(box, "Write something first.", "error"); return; }
  const btn = box.querySelector('[data-gh-action="post-line"]');
  btn.disabled = true; setMsg(box, "Posting…");
  const mcp = conn.mcp, base = baseInput();
  const line = parseInt(box.dataset.line, 10), side = box.dataset.side, path = box.dataset.path;
  try {
    const methods = await schemaEnum(REVIEW_WRITE_TOOL, "method");
    const create = pick(methods, ["create"], /^create/);
    const submit = pick(methods, ["submit_pending"], /submit/);
    const discard = pick(methods, ["delete_pending"], /delete/);
    if (!create || !submit) throw { code: "bad-shape" };
    let created = false;
    const createInput = Object.assign({ method: create }, base);
    if (PR.head_sha) createInput.commitID = PR.head_sha;
    try { await mcp.callTool(SERVER, REVIEW_WRITE_TOOL, createInput); created = true; }
    catch (e) {
      // A pending review this viewer already has on GitHub gets the comment instead.
      if (!(codeOf(e) === "tool_error" && /pending/i.test(String(e.message || "")))) throw e;
    }
    try {
      await mcp.callTool(SERVER, LINE_COMMENT_TOOL, Object.assign({ path, body, subjectType: "LINE", line, side }, base));
    } catch (e) {
      if (created && discard) { try { await mcp.callTool(SERVER, REVIEW_WRITE_TOOL, Object.assign({ method: discard }, base)); } catch (_) {} }
      throw e;
    }
    await mcp.callTool(SERVER, REVIEW_WRITE_TOOL, Object.assign({ method: submit, event: "COMMENT" }, base));
    localThreads.push({ local: true, path, line, side, start_line: null, original_line: line, is_resolved: false, is_outdated: false, is_file: false,
      comments: [{ author: "you", body, created_at: new Date().toISOString(), url: null }] });
    box.remove();
    renderThreads(); renderHeader();
    try { await mcp.invalidate(SERVER); } catch (_) {}
  } catch (e) {
    btn.disabled = false;
    const code = codeOf(e);
    if (code === "server_unavailable" || code === "upstream_error" || code === "cancelled")
      setMsg(box, "GitHub didn't confirm the comment. Check the PR before trying again.", "error");
    else if (code === "bad-shape")
      setMsg(box, "This GitHub connector can't post line comments. Use “Open in PR” instead.", "error");
    else setMsg(box, "Couldn't post (" + code + "): " + String((e && e.message) || "").slice(0, 160), "error");
  }
}
async function postGeneral(container) {
  const ta = container.querySelector("textarea");
  const body = ta.value.trim();
  if (!body) { setMsg(container, "Write something first.", "error"); return; }
  const btn = container.querySelector('[data-gh-action="post-general"]');
  btn.disabled = true; setMsg(container, "Posting…");
  try {
    await conn.mcp.callTool(SERVER, ISSUE_COMMENT_TOOL, { owner: PR.owner, repo: PR.repo, issue_number: PR.number, body });
    ta.value = "";
    model.conversation = model.conversation.concat([{ kind: "comment", author: "you", state: null, body, created_at: new Date().toISOString(), url: null }]);
    try { await conn.mcp.invalidate(SERVER); } catch (_) {}
    renderDialog();
    setMsg(dialogBody.querySelector(".gh-general"), "Posted to the PR conversation.", "ok");
  } catch (e) {
    btn.disabled = false;
    const code = codeOf(e);
    setMsg(container, (code === "server_unavailable" || code === "upstream_error")
      ? "GitHub didn't confirm the comment. Check the PR before trying again."
      : "Couldn't post (" + code + ").", "error");
  }
}
