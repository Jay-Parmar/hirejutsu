// Add an application submitted outside the inbox, without making a request to the employer.
import { post } from "../api.js";
import { button, h, toast } from "../parts.js";

export function recordButton(root) {
  return button("Log an application", () => open(root));
}

function open(root) {
  const title = "Log an application";
  const error = h("p", { role: "alert", class: "wrong" });
  const save = h("button", { type: "submit", class: "primary" }, "Save as applied");
  const cancel = button("Cancel", () => dialog.close());
  const form = h("form", { autocomplete: "off" },
    h("h2", {}, title),
    h("p", {}, "Already submitted on a job site? This saves a local record for today. Nothing is sent to the employer."),
    h("label", {}, "Company", h("input", { name: "company", required: true, autofocus: true })),
    h("label", {}, "Job title", h("input", { name: "title", required: true })),
    h("label", {}, "Public job URL", h("input", { type: "url", name: "url", required: true, maxlength: 2048,
      placeholder: "https://example.com/jobs/123" })),
    h("label", {}, "Note (optional)", h("textarea", { name: "note", rows: 2 })),
    error, h("div", { class: "buttons" }, cancel, save));
  const dialog = h("dialog", { class: "log-application", "aria-label": title }, form);
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  dialog.addEventListener("cancel", (event) => { if (save.disabled) event.preventDefault(); });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    const data = Object.fromEntries(new FormData(form));
    save.disabled = cancel.disabled = true;
    error.textContent = "";
    try {
      const result = await post("/api/jobs/record-applied", data, { quiet: true });
      if (!dialog.isConnected) return;
      dialog.close();
      toast(result.recorded ? "Application saved." : "Already recorded. Your history is unchanged.");
      location.hash = "#/jobs/" + result.id;
    } catch (problem) {
      error.textContent = problem.message;
      save.disabled = cancel.disabled = false;
    }
  });
  root.append(dialog);
  dialog.showModal();
}
