// Standalone e2e_results.render_script() embeds this on boards built by earlier versions.
(() => {
  const main = document.getElementById("steps-main");
  if (!main) return;
  const { panelIndex, nextLabel } = document.currentScript.dataset;
  const buttons = '.step-next-wrap [data-goto-index="' + panelIndex + '"]';
  const update = () => main.querySelectorAll(buttons).forEach((button) => {
    if (button.textContent !== nextLabel) button.textContent = nextLabel;
  });
  new MutationObserver(update).observe(main, { childList: true, subtree: true });
  update();
})();
