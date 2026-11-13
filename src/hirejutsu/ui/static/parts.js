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

// A button that calls onClick. kind "primary" is for the main action, pressed is true or false for a button
// that shows a choice, and disabled greys it out.
export function button(label, onClick, { kind = null, pressed = null, disabled = false } = {}) {
  const state = pressed === null ? null : String(pressed);
  return h("button", { type: "button", class: kind, "aria-pressed": state, disabled, onClick }, label);
}

// A small label for the status of a job.
export function badge(status) {
  return h("span", { class: `badge ${status}` }, status);
}

// A link to another site. A click opens it in your own browser, not in the app window, as app.js arranges.
export function outside(address, label) {
  return h("a", { href: address, "data-outside": true }, label);
}

const ADDRESS = /https?:\/\/[^\s"'<>()[\]]+/gi;

// Text as a list of its parts, with each web address in it as a link, like the reasons in the HTML report.
export function linkify(text) {
  const parts = [];
  let end = 0;
  for (const found of text.matchAll(ADDRESS)) {
    // A full stop or comma right after an address ends the sentence, not the address.
    const address = found[0].replace(/[.,;:!?]+$/, "");
    parts.push(text.slice(end, found.index), outside(address, address));
    end = found.index + address.length;
  }
  return [...parts, text.slice(end)];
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
