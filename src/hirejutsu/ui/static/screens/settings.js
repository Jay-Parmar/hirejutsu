// Settings: the settings people change most, saved in config.yaml without losing anything else in it.
import { get, post } from "../api.js";
import { button, card, changes, empty, field, fill, h, head, mistakes, toast } from "../parts.js";

// What the box of a secret's variable says under it. The app only knows whether the secret is set.
const SECRETS = {
  set: "Set on this computer.",
  missing: "Not set on this computer.",
  config: "Written in config.yaml. Keep it in this variable instead.",
};

export async function show(root) {
  let form = null;
  // Shows the settings as config.yaml has them now: at first, after each save, and when you come back to the
  // window with nothing changed here, as you may have changed config.yaml in your editor.
  const load = async () => {
    let data;
    try {
      data = await get("/api/settings", { quiet: true });
    } catch (error) {
      // A config.yaml that can't be read is mended in an editor.
      form = null;
      fill(root, head("Settings"), empty("The settings did not load", error.message, h("p", {}, openButton())));
      return;
    }
    form = h("form", { novalidate: true }, data.groups.map(group), bar(openButton()));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      save(form, load);
    });
    fill(root, head("Settings", data.file), form);
  };
  await load();
  const refresh = () => {
    if (!form || !Object.keys(changes(form)).length) load();
  };
  window.addEventListener("focus", refresh);
  return () => window.removeEventListener("focus", refresh);
}

// A card for a group of settings, with a heading over the settings of each part, like Email in Notifications.
export function group(data) {
  const fields = [];
  let part = "";
  for (const item of data.fields) {
    if (item.part && item.part !== part) fields.push(h("h3", {}, item.part));
    part = item.part || "";
    fields.push(item.kind === "secret" ? secret(item) : field(item));
  }
  return card(data.name, data.hint && h("p", { class: "hint" }, data.hint), h("div", { class: "fields" }, fields));
}

// The box of the environment variable that holds a secret, saying under it whether the secret is set.
function secret(item) {
  const element = field({ ...item, kind: "text" });
  const said = SECRETS[item.status];
  if (!said) return element;
  const box = element.querySelector("input");
  const note = h("p", { class: `secret ${item.status}`, id: `${box.id}-secret` }, said);
  box.setAttribute("aria-describedby", `${note.id} ${box.getAttribute("aria-describedby")}`);
  box.after(note);
  return element;
}

// The buttons of the form, which stay in view at the bottom.
function bar(...more) {
  return h("div", { class: "bar" }, h("button", { type: "submit", class: "primary" }, "Save"), more);
}

function openButton() {
  return button("Open config.yaml", async () => {
    await post("/api/settings/open");
    toast("Opened config.yaml in your editor");
  });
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
