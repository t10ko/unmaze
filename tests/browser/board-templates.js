// Supply only the board's read-only snapshot subscription, without a live account.
let pushSnapshot;
window.claude = {
  async use(name) {
    if (name !== "db") return null;
    return { doc: () => ({ onSnapshot: (callback) => { pushSnapshot = callback; } }) };
  },
};

const errors = [];
window.addEventListener("error", (event) => errors.push(event.message));
window.addEventListener("load", () => {
  const result = document.createElement("pre");
  result.id = "result";
  function check(value, message) {
    if (!value) throw new Error(message);
  }

  try {
    const find = (selector) => document.querySelector(selector);
    const area = find("[data-only-area]");
    area.click();
    const checked = document.querySelectorAll(".scope-area-cb:checked");
    check(checked.length === 1 && checked[0].dataset.areaId === area.dataset.onlyArea, "solo an area");
    find("#scope-reset-top").click();
    check(!find(".scope-area-cb:not(:checked)"), "reset the area filter");

    const concept = find("#step-overview [data-concept]");
    concept.click();
    check(find("#concept-dialog").open && find("#concept-modal-body .concept-sec"), "open a concept primer");
    find("#concept-dialog").close();
    const visual = find("#step-overview .visual-stage");
    visual.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    check(find("#zoom-dialog").open && find("#zoom-stage img"), "zoom a screenshot with the keyboard");
    find("#zoom-dialog").close();
    find(".dg-zoom").click();
    check(find("#zoom-dialog").open && find("#zoom-stage .dg-svg"), "zoom the diagram");
    find("#zoom-dialog").close();

    const dialog = find("#gh-dialog");
    const cfg = JSON.parse(find("#gh-data").textContent);
    check(find("[data-appr-chip]") && !find('[data-gh-open="reviews"]'), "owners chip handles header review status");
    find('[data-gh-open="connection"]').click();
    check(dialog.open && find("#gh-sec-reviews").textContent.includes("Review required"), "review summary in dialog");
    check(find("#gh-sec-checks li") && find("#gh-sec-threads li"), "lists render");
    check(!find("[data-probe]") && dialog.textContent.includes("<b data-probe>"), "comment markup stays text");
    check(find(".gh-general [data-gh-action='copy-general']"), "offline comment action");
    find(".gh-general textarea").value = "draft to keep";

    const fresh = { ...cfg.snapshot, pr: "acme/payments#142", fetched_at: "2099-01-01T00:00:00Z",
      review_decision: "APPROVED", reviews: [{ state: "APPROVED", author: "maya" }], checks: null,
      requested_reviewers: [], threads: [], conversation: [] };
    pushSnapshot({ exists: true, data: () => fresh });
    check(find(".gh-general textarea").value === "draft to keep", "draft survives refresh");
    check(find("#gh-sec-reviews li strong").textContent === "maya", "new reviewer rendered");
    check(find("#gh-sec-checks ul") === null && find("#gh-sec-checks .gh-sub"), "empty checks replace old list");
    check(!find(".gh-thread") && !find("#gh-sec-threads li"), "stale threads removed");
    check(find("[data-appr-summary]").textContent.includes("Every group of code owners has approved."), "live approvals");
    find("[data-gh-close]").click();

    find("#overview-start-btn").click();
    check(!document.querySelector('.step-panel[data-panel-index="1"]').hidden, "start the walkthrough");
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "]", bubbles: true }));
    check(!document.querySelector('.step-panel[data-panel-index="2"]').hidden, "advance with the keyboard");
    document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "[", bubbles: true }));
    const note = find(".hl-note-head");
    note.click();
    check(note.getAttribute("aria-expanded") === "true", "expand a code note");
    note.click();
    const snapshot = find(".snapshot-toggle-btn");
    snapshot.click();
    check(!snapshot.closest(".hunk-card").querySelector(".snapshot-view").hidden, "show a file snapshot");
    snapshot.click();
    const row = find(".step-panel[aria-labelledby]:not([hidden]) .dl-add[data-pn]");
    row.dispatchEvent(new MouseEvent("mouseover", { bubbles: true }));
    row.querySelector("[data-gh-add]").click();
    const composer = row.nextElementSibling;
    check(composer.querySelector("[data-gh-action='copy-line']"), "inline composer action");
    check(document.activeElement === composer.querySelector("textarea"), "composer receives focus");
    composer.querySelector("[data-gh-action='cancel']").click();
    check(!composer.isConnected, "composer closes");
    check(errors.length === 0, errors.join("\n"));
    result.textContent = "PASS";
  } catch (error) {
    result.textContent = error.stack;
  }
  document.body.replaceChildren(result);
});
