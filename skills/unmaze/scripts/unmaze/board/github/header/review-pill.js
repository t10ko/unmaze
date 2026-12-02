function reviewPillFor(model, ownersChip) {
  if (model.prState === "MERGED") return { cls: "gh-merged", ico: "⇄", text: "Merged", long: "" };
  if (model.prState === "CLOSED") return { cls: "gh-muted", ico: "✕", text: "Closed", long: "" };
  if (model.isDraft) return { cls: "gh-muted", ico: "○", text: "Draft", long: "" };
  const approvals = model.reviews.filter((r) => r.state === "APPROVED").length;
  if (model.decision === "CHANGES_REQUESTED" || (model.decision !== "APPROVED" && model.reviews.some((r) => r.state === "CHANGES_REQUESTED")))
    return { cls: "gh-bad", ico: "✕", text: "Changes requested", long: "" };
  if (ownersChip) return null;
  if (model.decision === "APPROVED" || (!model.decision && approvals))
    return { cls: "gh-ok", ico: "✓", text: "Approved", long: approvals > 1 ? " · " + approvals : "" };
  if (model.decision === "REVIEW_REQUIRED") return { cls: "gh-wait", ico: "●", text: "Review required", long: "" };
  return { cls: "gh-muted", ico: "○", text: "No reviews yet", long: "" };
}
