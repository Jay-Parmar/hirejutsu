// Settings: the settings people change most, saved in config.yaml without losing anything else in it.
import { get, post } from "../api.js";
import { card, changes, field, fill, h, head, mistakes, toast } from "../parts.js";

export async function show(root) {
  // Shows the settings as config.yaml has them now, at first and after each save.
  const load = async () => {
    const data = await get("/api/settings");
    const form = h("form", { novalidate: true }, data.groups.map(group), bar());
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      save(form, load);
    });
    fill(root, head("Settings", data.file), form);
  };
  await load();
}

// A card for a group of settings, with a heading over the settings of each part, like Email in Notifications.
export function group(data) {
  const fields = [];
  let part = "";
  for (const item of data.fields) {
    if (item.part && item.part !== part) fields.push(h("h3", {}, item.part));
    part = item.part || "";
    fields.push(field(item));
  }
  return card(data.name, data.hint && h("p", { class: "hint" }, data.hint), h("div", { class: "fields" }, fields));
}

// The buttons of the form, which stay in view at the bottom.
function bar(...more) {
  return h("div", { class: "bar" }, h("button", { type: "submit", class: "primary" }, "Save"), more);
}

// Save the settings you changed. What is wrong shows next to each setting, and then nothing is saved.
async function save(form, load) {
  const values = changes(form);
  if (!Object.keys(values).length) {
    toast("Nothing to save");
    return;
  }
  const answer = await post("/api/settings", { values });
  if (mistakes(form, answer.errors || {})) {
    toast("Nothing was saved. Fix the settings marked below.", { error: true });
    return;
  }
  await load();
  toast("Saved");
}
