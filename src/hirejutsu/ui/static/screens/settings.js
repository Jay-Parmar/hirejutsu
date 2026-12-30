// Settings: the settings people change most, saved in config.yaml without losing anything else in it.
import { get, post } from "../api.js";
import { ask, button, card, changes, editForm, empty, field, fill, h, head, mistakes, toast } from "../parts.js";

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
      const form = h("form", { novalidate: true }, data.groups.map(group));
      form.append(savedAnswers(), bar(previewButton(form), openButton()));
      fill(root, head("Settings", data.file), form);
      const pending = () => {
        const values = changes(form);
        return Object.keys(values).length ? { values } : null;
      };
      return { form, pending };
    },
  });
}

function savedAnswers() {
  const clear = button("Forget saved answers", async () => {
    if (!await ask({
      title: "Forget all saved answers?",
      text: "This clears reusable suggestions from this data folder. Earlier form answers stay in place.",
      confirm: "Forget all",
    })) return;
    clear.disabled = true;
    try {
      const { forgotten } = await post("/api/writing/forget", { all: true });
      toast(forgotten ? "Saved suggestions cleared." : "No saved suggestions to clear.");
    } finally {
      clear.disabled = false;
    }
  });
  return card("Saved answers", h("p", { class: "hint" },
    "Only answers you choose to save appear as suggestions. Each application still needs your approval."), clear);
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

function previewButton(form) {
  const edits = () => Object.fromEntries(Object.entries(changes(form))
    .filter(([key]) => /^(profile|ranking|search)\./.test(key)));
  const control = button("Preview picks", async () => {
    const values = edits();
    if (!Object.keys(values).length) return toast("Change a profile or ranking setting first.");
    control.disabled = true;
    control.textContent = "Comparing picks...";
    try {
      const result = await post("/api/settings/preview", { values });
      if (!form.isConnected || form.inert) return;
      if (JSON.stringify(values) !== JSON.stringify(edits())) return toast("Settings changed. Preview again.");
      if (mistakes(form, result.errors || {})) return toast("Check the highlighted settings.", { error: true });
      showPreview(result);
    } finally {
      control.disabled = false;
      control.textContent = "Preview picks";
    }
  });
  return control;
}

function showPreview(data) {
  const title = "Pick preview";
  const dialog = h("dialog", { class: "pick-preview", "aria-label": title }, h("h2", {}, title));
  if (!data.available) {
    dialog.append(h("p", {}, "No recent openings to compare. Fetch jobs and try again."));
  } else {
    const jobs = data.available === 1 ? "1 recent job" : `${data.available} recent jobs`;
    dialog.append(h("p", {}, `Local ranking of ${jobs}, before referrals, learning and AI.`),
      h("div", { class: "preview-totals" }, total("Saved settings", data.before), total("With changes", data.after)));
    if (!data.added.count && !data.removed.count) dialog.append(h("p", {}, "The same jobs make the list."));
    for (const [label, group] of [["New picks", data.added], ["No longer picked", data.removed]]) {
      if (!group.count) continue;
      const count = group.count > group.examples.length ? `${group.examples.length} of ${group.count}` : group.count;
      dialog.append(h("h3", {}, `${label} (${count})`));
      for (const item of group.examples) {
        const when = group === data.added ? "Previously" : "Now";
        dialog.append(h("p", {}, h("strong", {}, `#${item.id} ${item.title} at ${item.company}`),
          h("br"), `${when} excluded · ${item.reason}.`));
      }
    }
  }
  dialog.append(h("div", { class: "buttons" }, button("Back to settings", () => dialog.close(), { kind: "primary" })));
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  document.body.append(dialog);
  dialog.showModal();
}

function total(label, count) {
  return h("div", {}, label, h("strong", {}, `${count} ${count === 1 ? "pick" : "picks"}`));
}
