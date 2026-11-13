// The pieces screens are built from.

// An element with attributes and children, like h("a", { href: "#/jobs" }, "Jobs"). An attribute that is null
// or false is left out, onClick and the like listen for events, and text is added as text, never as HTML.
export function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) element.addEventListener(name.slice(2).toLowerCase(), value);
    else element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...shown(children));
  return element;
}

// Puts new children in an element in place of what it holds.
export function fill(element, ...children) {
  element.replaceChildren(...shown(children));
  return element;
}

// The children worth adding: lists are flattened, and null, false and "" are left out.
function shown(children) {
  return children.flat().filter((child) => child !== null && child !== undefined && child !== false && child !== "");
}

// What a screen shows when it has nothing to list: a title and lines under it. A line can be an element.
export function empty(title, ...lines) {
  return h(
    "div",
    { class: "empty" },
    h("h2", {}, title),
    lines.map((line) => (typeof line === "string" ? h("p", {}, line) : line)),
  );
}

// A short message at the bottom of the window that goes away by itself.
export function toast(message, { error = false } = {}) {
  const item = h("div", { class: error ? "toast error" : "toast", role: error ? "alert" : null }, message);
  document.getElementById("toasts").append(item);
  setTimeout(() => item.remove(), error ? 8000 : 5000);
}

// Shows text in the status area of the header.
export function status(text) {
  document.getElementById("status").textContent = text;
}
