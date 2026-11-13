// Your details: applicant.yaml, which application forms and the emails hirejutsu drafts use.
import { get, post } from "../api.js";
import { button, card, changes, empty, field, fill, h, head, mistakes, toast } from "../parts.js";

export async function show(root) {
  // The boxes that show, to tell whether you changed any.
  let shown = null;
  // Shows your details as applicant.yaml has them now: at first, after each save, and when you come back to the
  // window with nothing changed here, as you may have changed applicant.yaml in your editor.
  const load = async () => {
    let data;
    try {
      data = await get("/api/details", { quiet: true });
    } catch (error) {
      // An applicant.yaml hirejutsu can't use is mended in an editor.
      shown = null;
      fill(root, head("Your details"), empty("Your details did not load", error.message, h("p", {}, openButton())));
      return;
    }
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
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      save(form, groups, lists, load);
    });
    shown = { groups, lists };
    fill(root, head("Your details", data.file), form);
  };
  await load();
  const refresh = () => {
    if (!shown || !unsaved(shown.groups, shown.lists)) load();
  };
  window.addEventListener("focus", refresh);
  return () => window.removeEventListener("focus", refresh);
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
    add({});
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
    element.querySelector("[data-start]").dataset.field = fields[index].key;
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

// True when you changed a detail, a job or a school since they were shown.
function unsaved(groups, lists) {
  return Object.keys(changes(groups)).length > 0 || lists.some(({ read, before }) => JSON.stringify(read()) !== before);
}

// Save the details you changed, and the jobs or schools when you changed any. What is wrong shows next to each box,
// and then nothing is saved.
async function save(form, groups, lists, load) {
  if (!unsaved(groups, lists)) {
    toast("Nothing to save");
    return;
  }
  const body = { values: changes(groups) };
  for (const { key, read, before } of lists) {
    const entries = read();
    if (JSON.stringify(entries) !== before) body[key] = entries;
  }
  const answer = await post("/api/details", body);
  if (mistakes(form, answer.errors || {})) {
    toast("Nothing was saved. Fix the details marked below.", { error: true });
    return;
  }
  await load();
  toast("Saved");
}
