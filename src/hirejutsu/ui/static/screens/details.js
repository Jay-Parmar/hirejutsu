// Your details: applicant.yaml, which application forms and the emails hirejutsu drafts use.
import { get, post } from "../api.js";
import { button, card, changes, field, fill, h, head, mistakes, toast } from "../parts.js";

export async function show(root) {
  // Shows your details as applicant.yaml has them now, at first and after each save.
  const load = async () => {
    const data = await get("/api/details");
    const groups = h("div", {}, data.groups.map(group));
    const lists = data.lists.map(list);
    const form = h("form", { novalidate: true }, groups, lists.map(({ element }) => element), bar());
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      save(form, groups, lists, load);
    });
    fill(root, head("Your details", data.file), form);
  };
  await load();
}

// A card for a group of details.
export function group(data) {
  const hint = data.hint && h("p", { class: "hint" }, data.hint);
  return card(data.name, hint, h("div", { class: "fields" }, data.fields.map(field)));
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
  return { key: data.key, element, read, start: JSON.stringify(read()) };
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

// True when you changed a detail, a job or a school since they were shown.
function unsaved(groups, lists) {
  return Object.keys(changes(groups)).length > 0 || lists.some(({ read, start }) => JSON.stringify(read()) !== start);
}

// Save the details you changed, and the jobs or schools when you changed any. What is wrong shows next to each box,
// and then nothing is saved.
async function save(form, groups, lists, load) {
  if (!unsaved(groups, lists)) {
    toast("Nothing to save");
    return;
  }
  const body = { values: changes(groups) };
  for (const { key, read, start } of lists) {
    const entries = read();
    if (JSON.stringify(entries) !== start) body[key] = entries;
  }
  const answer = await post("/api/details", body);
  if (mistakes(form, answer.errors || {})) {
    toast("Nothing was saved. Fix the details marked below.", { error: true });
    return;
  }
  await load();
  toast("Saved");
}
