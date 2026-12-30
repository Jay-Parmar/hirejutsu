// The pieces screens are built from.
import { icon as drawn } from "./icons.js";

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

// The children worth adding: lists, and lists in them, are flattened, and null, false and "" are left out.
function shown(children) {
  return children.flat(Infinity).filter((child) => ![null, undefined, false, ""].includes(child));
}

// A button that calls onClick. kind "primary" is for the main action, pressed is true or false for a button
// that shows a choice, disabled greys it out and icon names an icon from icons.js to show before the label.
export function button(label, onClick, { kind = null, pressed = null, disabled = false, icon = null } = {}) {
  const state = pressed === null ? null : String(pressed);
  return h("button", { type: "button", class: kind, "aria-pressed": state, disabled, onClick }, icon && drawn(icon),
    label);
}

// The top of a screen: its name, and a few short facts on the right. A fact is text or an element, like a badge.
export function head(title, ...facts) {
  const parts = shown(facts).map((fact) => (typeof fact === "string" ? h("span", {}, fact) : fact));
  return h("div", { class: "head" }, h("h1", {}, title), h("p", { class: "sub" }, parts));
}

// A titled box for one part of a screen.
export function card(title, ...children) {
  return h("section", { class: "card" }, h("h2", {}, title), children);
}

// A table. Each column is [title, cell], where cell(row) gives the text or element of a cell. A third part
// says what the column holds: "number" lines it up on the right, and "short" keeps it on one line, like a date.
export function table(columns, rows) {
  const titles = columns.map(([title, , kind]) => h("th", { class: kind, scope: "col" }, title));
  const lines = rows.map((row) => h("tr", {}, columns.map(([, cell, kind]) => h("td", { class: kind }, cell(row)))));
  return h("div", { class: "table" }, h("table", {}, h("thead", {}, h("tr", {}, titles)), h("tbody", {}, lines)));
}

// A small label for the status of a job.
export function badge(status) {
  return h("span", { class: `badge ${status}` }, status);
}

export function monogram(company) {
  const initials = company.trim().split(/\s+/).slice(0, 2).map((word) => Array.from(word)[0]).join("");
  const tone = (company.codePointAt(0) || 0) % 5;
  return h("span", { class: `monogram tone-${tone}`, "aria-hidden": "true" }, initials.toUpperCase());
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

// Asks before something is done, in a dialog of the app's own. It gives true, or false when you cancel.
// With field, the label of a box to type in, it gives the text typed, or null when you cancel. The box starts
// with value in it.
export function ask({ title, text = "", confirm = "OK", field = "", value = "" }) {
  const box = field && h("input", { type: "text", autocomplete: "off", value });
  const buttons = h(
    "div",
    { class: "buttons" },
    button("Cancel", () => dialog.close("")),
    h("button", { type: "submit", class: "primary" }, confirm),
  );
  const form = h("form", {}, h("h2", {}, title), text && h("p", {}, text), box && h("label", {}, field, box), buttons);
  const dialog = h("dialog", { "aria-label": title }, form);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    dialog.close("yes");
  });
  document.body.append(dialog);
  dialog.showModal();
  return new Promise((resolve) => {
    // Escape closes the dialog too, with nothing chosen.
    dialog.addEventListener("close", () => {
      const yes = dialog.returnValue === "yes";
      dialog.remove();
      if (box) resolve(yes ? box.value.trim() : null);
      else resolve(yes);
    });
  });
}

// A short message at the bottom of the window that goes away by itself. undo, a function, adds an Undo
// button that calls it.
export function toast(message, { error = false, undo = null } = {}) {
  const kind = error ? { class: "toast error", role: "alert" } : { class: "toast" };
  const item = h("div", kind, h("span", {}, message));
  if (undo) {
    const act = () => {
      item.remove();
      undo();
    };
    item.append(button("Undo", act));
  }
  document.getElementById("toasts").append(item);
  setTimeout(() => item.remove(), error ? 8000 : 5000);
}

// Puts text on the clipboard, to paste where you send it, and says so in a toast.
export async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    toast("Could not copy. Select the text and copy it yourself.", { error: true });
    return;
  }
  toast("Copied");
}

// A short text, like an email address or a subject, that a click copies.
export function copyable(text) {
  const named = { type: "button", class: "copyable", title: "Copy", "aria-label": `Copy ${text}` };
  return h("button", { ...named, onClick: () => copy(text) }, text);
}

// A message for you to send: who it goes to and its subject when it has them, then its text, a button that copies
// it, named like "Copy email", and the buttons in actions.
export function draft({ to = "", subject = "", text, copy_text = text }, name, ...actions) {
  const lines = [to && ["To", to], subject && ["Subject", subject]].filter(Boolean);
  const facts = lines.flatMap(([label, value]) => [h("dt", {}, label), h("dd", {}, copyable(value))]);
  return h(
    "div",
    { class: "draft" },
    facts.length > 0 && h("dl", {}, facts),
    h("pre", {}, text),
    h("div", { class: "actions" }, button(`Copy ${name}`, () => copy(copy_text)), actions),
  );
}

// Calls the handler of each key pressed, like keys({ j: next, k: previous }), unless you are typing in a box,
// a dialog is open or Ctrl, Alt or the Windows key is held. It gives a function that stops listening, for a
// screen to return from show.
export function keys(handlers) {
  const listen = (event) => {
    const handler = handlers[event.key];
    if (!handler || event.ctrlKey || event.altKey || event.metaKey) return;
    if (document.querySelector("dialog[open]") || event.target.closest("input, select, textarea")) return;
    // Enter on a link or a button is for that link or button.
    if (event.key === "Enter" && event.target.closest("a, button")) return;
    event.preventDefault();
    if (!event.repeat || event.key === "j" || event.key === "k") handler();
  };
  document.addEventListener("keydown", listen);
  return () => document.removeEventListener("keydown", listen);
}

// Shows text in the status area of the header.
export function status(text) {
  document.getElementById("status").textContent = text;
}

// How many boxes fields have made, so each gets an id its label and notes can point to.
let boxes = 0;

// A field of a form for a setting or a detail the server describes: { key, label, kind, value, hint, choices }.
// kind is text, list, number, whole, long for text over lines, choice or toggle. The box remembers the value it
// started with, for changes(), and under it is a line for what is wrong with it, for mistakes().
export function field(item) {
  const box = input(item);
  const id = `box-${++boxes}`;
  Object.assign(box, { id, name: item.key });
  box.dataset.start = valueOf(box);
  box.setAttribute("aria-describedby", `${id}-hint ${id}-wrong`);
  const label = h("label", { for: id }, item.label);
  const notes = [h("p", { class: "hint", id: `${id}-hint` }, item.hint), h("p", { class: "wrong", id: `${id}-wrong` })];
  if (item.kind === "toggle") return h("div", { class: "field toggle" }, box, label, notes);
  return h("div", { class: item.kind === "long" ? "field long" : "field" }, label, box, notes);
}

// The box of a field: a check box for a toggle, a list to choose from for a choice, else a box to type in.
function input(item) {
  if (item.kind === "toggle") return h("input", { type: "checkbox", checked: item.value });
  if (item.kind === "choice") {
    const options = item.choices.map(([value, name]) => h("option", { value, selected: value === item.value }, name));
    return h("select", {}, options);
  }
  const box = item.kind === "long" ? h("textarea", { rows: "3" }) : h("input", { type: "text", autocomplete: "off" });
  if (item.kind === "number") box.inputMode = "decimal";
  if (item.kind === "whole") box.inputMode = "numeric";
  box.value = item.value || "";
  return box;
}

// What a box holds, as the server takes it: true or false for a check box, else its text.
function valueOf(box) {
  return box.type === "checkbox" ? box.checked : box.value;
}

// The values of the boxes in an element that you changed since they were shown, by key.
export function changes(element) {
  const changed = {};
  for (const box of element.querySelectorAll("[data-start]")) {
    if (String(valueOf(box)) !== box.dataset.start) changed[box.name] = valueOf(box);
  }
  return changed;
}

// A refresh can finish after the user starts typing or a newer save reloads the file.
export async function editForm({ protect, read, render, failed, save, invalid }) {
  let pending = () => null;
  let version = 0;
  protect(() => Boolean(pending()));
  const load = async (refreshing = false) => {
    const request = ++version;
    const stale = () => request !== version || (refreshing && pending());
    let data;
    try {
      data = await read();
    } catch (error) {
      if (stale()) return;
      pending = () => null;
      failed(error);
      return;
    }
    if (stale()) return;
    const screen = render(data);
    pending = screen.pending;
    screen.form.addEventListener("submit", submit);
  };
  const submit = async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    if (form.inert) return;
    const body = pending();
    if (!body) return toast("Nothing to save");
    form.inert = true;
    let answer;
    try {
      answer = await save(body);
      if (!Object.keys(answer.errors || {}).length) {
        await load();
        toast("Saved");
        return;
      }
    } finally {
      form.inert = false;
    }
    if (form.isConnected) {
      mistakes(form, answer.errors);
      toast(invalid, { error: true });
    }
  };
  const refresh = () => {
    if (!pending()) load(true);
  };
  await load();
  window.addEventListener("focus", refresh);
  return () => window.removeEventListener("focus", refresh);
}

// Shows what the server found wrong with the boxes in an element next to each, by key, and moves to the first.
// It gives true when something was wrong.
export function mistakes(element, errors) {
  let first = null;
  for (const box of element.querySelectorAll("[data-start]")) {
    const wrong = errors[box.name] || "";
    document.getElementById(`${box.id}-wrong`).textContent = wrong;
    if (wrong) box.setAttribute("aria-invalid", "true");
    else box.removeAttribute("aria-invalid");
    if (wrong && !first) first = box;
  }
  if (first) first.focus();
  return first !== null;
}
