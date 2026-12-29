// Ctrl+K, from anywhere in the app: a box to go to a screen by typing part of its name, or to search the jobs.
import { icon } from "./icons.js";
import { fill, h } from "./parts.js";

// Listen for Ctrl+K. Each screen is [path, name, icon].
export function palette(screens) {
  const jump = document.getElementById("jump");
  jump.prepend(icon("search"));
  jump.addEventListener("click", () => open(screens));
  document.addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "k") return;
    event.preventDefault();
    if (!document.querySelector("dialog[open]")) open(screens);
  });
}

function open(screens) {
  const box = h("input", { type: "text", "aria-label": "Go to", autocomplete: "off", spellcheck: "false", maxlength: 256,
    placeholder: "Go to a screen, or type a company or title to search the jobs" });
  const list = h("ul", { class: "choices", role: "listbox", "aria-label": "Where to go" });
  const find = h("div", { class: "find" }, icon("search"), box);
  const dialog = h("dialog", { class: "palette", "aria-label": "Go to" }, find, list);
  let choices = [];
  let chosen = 0;
  const go = (choice) => {
    dialog.close();
    location.hash = choice.hash;
  };
  const show = () => {
    const typed = box.value.trim();
    choices = screens.filter(([, name]) => name.toLowerCase().includes(typed.toLowerCase()))
      .map(([path, name, mark]) => ({ hash: `#${path}`, name, mark }));
    if (typed) choices.push({ hash: `#/jobs?scope=all&q=${encodeURIComponent(typed)}`, name: `Search jobs for "${typed}"`,
      mark: "search" });
    chosen = Math.max(0, Math.min(chosen, choices.length - 1));
    fill(list, choices.map((choice, index) => h(
      "li",
      { role: "option", "aria-selected": String(index === chosen), onClick: () => go(choice),
        onMousemove: () => pick(index) },
      icon(choice.mark),
      choice.name,
    )));
  };
  // Move the choice the arrow keys and Enter act on, keeping it in view.
  const pick = (index) => {
    chosen = (index + choices.length) % choices.length;
    list.querySelectorAll("li").forEach((item, place) => item.setAttribute("aria-selected", String(place === chosen)));
    list.children[chosen].scrollIntoView({ block: "nearest" });
  };
  box.addEventListener("input", () => {
    chosen = 0;
    show();
  });
  box.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (choices.length) pick(chosen + (event.key === "ArrowDown" ? 1 : -1));
    } else if (event.key === "Enter" && choices[chosen]) {
      event.preventDefault();
      go(choices[chosen]);
    }
  });
  // A click outside the box closes it, as Escape does.
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  show();
  box.focus();
}
