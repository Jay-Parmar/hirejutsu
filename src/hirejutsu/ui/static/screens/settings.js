// Settings: the settings people change most, saved in config.yaml without losing anything else in it.
import { get, post } from "../api.js";
import { button, card, changes, editForm, empty, field, fill, h, head, toast } from "../parts.js";

// What the box of a secret's variable says under it. The app only knows whether the secret is set.
const SECRETS = {
  set: "Set on this computer.",
  missing: "Not set on this computer.",
  config: "Written in config.yaml. Keep it in this variable instead.",
};

export function show(root, { protect }) {
  return editForm({
    protect,
    read: () => get("/api/settings", { quiet: true }),
    save: (body) => post("/api/settings", body),
    invalid: "Nothing was saved. Fix the settings marked below.",
    failed(error) {
      fill(root, head("Settings"), empty("The settings did not load", error.message, h("p", {}, openButton())));
    },
    render(data) {
      const form = h("form", { novalidate: true }, data.groups.map(group), bar(openButton()));
      fill(root, head("Settings", data.file), form);
      const pending = () => {
        const values = changes(form);
        return Object.keys(values).length ? { values } : null;
      };
      return { form, pending };
    },
  });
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
