// Your details: applicant.yaml, which application forms and the emails hirejutsu drafts use.
import { get, post } from "../api.js";
import { button, card, changes, editForm, empty, field, fill, h, head, toast } from "../parts.js";

export function show(root, { protect }) {
  return editForm({
    protect,
    read: () => get("/api/details", { quiet: true }),
    save: (body) => post("/api/details", body),
    invalid: "Nothing was saved. Fix the details marked below.",
    failed(error) {
      fill(root, head("Your details"), empty("Your details did not load", error.message, h("p", {}, openButton())));
    },
    render(data) {
      const groups = h("div", {}, data.groups.map(group));
      const lists = data.lists.map(list);
      const form = h(
        "form",
        { novalidate: true },
        data.new && start(data.found, groups),
        groups,
        lists.map(({ element }) => element),
        bar(openButton()),
      );
      fill(root, head("Your details", data.file), form);
      return { form, pending: () => unsaved(groups, lists) };
    },
  });
}

// A card for a group of details.
export function group(data) {
  const hint = data.hint && h("p", { class: "hint" }, data.hint);
  return card(data.name, hint, h("div", { class: "fields" }, data.fields.map(field)));
}

// For details not saved yet, a way to start from what your resume says, as hirejutsu applicant --edit does. It
// fills in the boxes, for you to check and save.
function start(found, groups) {
  if (!Object.keys(found).length) return card("New details", h("p", {}, "Nothing is saved yet."));
  const fillIn = () => {
    for (const [key, value] of Object.entries(found)) groups.querySelector(`[name="${key}"]`).value = value;
    toast("Filled in from your resume. Check them and save.");
  };
  return card(
    "New details",
    h("p", {}, "Nothing is saved yet. Your resume has your name, email or phone to start from."),
    h("div", { class: "actions" }, button("Start from my resume", fillIn, { kind: "primary" })),
  );
}

// Jobs or schools: the boxes of each entry with a button that removes it, and a button that adds one. read() gives
// the entries as the server takes them, and names each box for its place, so what is wrong shows next to it.
function list(data) {
  const entries = h("div", { class: "entries" });
  const add = (values) => entries.append(entry(data.fields, values));
  data.entries.forEach(add);
  const more = button(data.add, () => {
    const now = new Date();
    const today = new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    add(data.key === "confirmed_answers" ? { confirmed_on: today } : {});
    entries.lastElementChild.querySelector("[data-field]").focus();
  });
  const hint = data.hint && h("p", { class: "hint" }, data.hint);
  const element = card(data.name, hint, entries, h("div", { class: "actions" }, more));
  const read = () => [...entries.children].map((item, number) => {
    const boxes = [...item.querySelectorAll("[data-field]")];
    for (const box of boxes) box.name = `${data.key}.${number}.${box.dataset.field}`;
    return Object.fromEntries(boxes.map((box) => [box.dataset.field, box.value]));
  });
  return { key: data.key, element, read, before: JSON.stringify(read()) };
}

// The boxes of a job or a school, and a button that removes it.
function entry(fields, values) {
  const boxes = fields.map((item) => field({ ...item, value: values[item.key] || "" }));
  boxes.forEach((element, index) => {
    const box = element.querySelector("[data-start]");
    box.dataset.field = fields[index].key;
    if (fields[index].key === "confirmed_on") box.type = "date";
  });
  const item = h("div", { class: "entry" }, h("div", { class: "fields" }, boxes));
  item.append(h("div", { class: "actions" }, button("Remove", () => item.remove())));
  return item;
}

// The buttons of the form, which stay in view at the bottom.
function bar(...more) {
  return h("div", { class: "bar" }, h("button", { type: "submit", class: "primary" }, "Save"), more);
}

function openButton() {
  return button("Open applicant.yaml", async () => {
    await post("/api/details/open");
    toast("Opened applicant.yaml in your editor");
  });
}

// Send only changed details and lists.
function unsaved(groups, lists) {
  const body = { values: changes(groups) };
  for (const { key, read, before } of lists) {
    const entries = read();
    if (JSON.stringify(entries) !== before) body[key] = entries;
  }
  return Object.keys(body.values).length || Object.keys(body).length > 1 ? body : null;
}
