// Clone trusted board markup. Slots accept text, DOM nodes, or lists of either.
function boardFragment(name, fields = {}) {
  const template = document.getElementById("tpl-" + name);
  const view = document.importNode(template.content, true);
  for (const part of view.querySelectorAll("[data-if]")) {
    const value = fields[part.dataset.if];
    if (Array.isArray(value) ? value.length : value) part.removeAttribute("data-if");
    else part.remove();
  }
  for (const slot of view.querySelectorAll("slot[name]")) {
    const value = fields[slot.name];
    if (value == null) slot.remove();
    else if (Array.isArray(value)) slot.replaceWith(...value);
    else slot.replaceWith(value);
  }
  return view;
}

function boardElement(name, fields) {
  return boardFragment(name, fields).firstElementChild;
}
