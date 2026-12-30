// Add an application submitted outside the inbox, without making a request to the employer.
import { post } from "../api.js";
import { button, h, toast } from "../parts.js";

export function recordButton(root, job = null, reload = null) {
  return button(job ? "Log submission" : "Log an application", () => open(root, job, reload));
}

function open(root, job, reload) {
  const title = "Log an application";
  const now = new Date();
  const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const error = h("p", { role: "alert", class: "wrong" });
  const save = h("button", { type: "submit", class: "primary" }, "Save as applied");
  const cancel = button("Cancel", () => dialog.close());
  const form = h("form", { autocomplete: "off" },
    h("h2", {}, title),
    h("p", {}, "Save a submission for your records and follow-ups. Nothing is sent to the employer."),
    h("label", {}, "Company", h("input", { name: "company", required: true, autofocus: !job,
      value: job?.company, readonly: Boolean(job) })),
    h("label", {}, "Job title", h("input", { name: "title", required: true, value: job?.title, readonly: Boolean(job) })),
    h("label", {}, "Public job URL", h("input", { type: "url", name: "url", required: true,
      value: job?.url, readonly: Boolean(job), placeholder: "Paste the full posting link" })),
    h("div", { class: "submission" },
      h("label", {}, "Applied on", h("input", { name: "date", type: "date", value: today, max: today,
        required: true, autofocus: Boolean(job) })),
      h("label", {}, "How you applied", h("select", { name: "channel" },
        h("option", { value: "" }, "Unknown"),
        h("option", { value: "career" }, "Career page"),
        h("option", { value: "board" }, "Job board"),
        h("option", { value: "referral" }, "Referral"),
        h("option", { value: "email" }, "Email"),
        h("option", { value: "other" }, "Other")))),
    h("label", {}, "Note (optional)", h("textarea", { name: "note", rows: 2 })),
    error, h("div", { class: "buttons" }, cancel, save));
  const dialog = h("dialog", { class: "log-application", "aria-label": title }, form);
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  dialog.addEventListener("cancel", (event) => { if (save.disabled) event.preventDefault(); });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    const data = Object.fromEntries(new FormData(form));
    if (job) data.job_id = job.id;
    if (data.url.length > 2048) {
      error.textContent = "Use a job URL of at most 2048 characters.";
      return;
    }
    save.disabled = cancel.disabled = true;
    error.textContent = "";
    try {
      const result = await post("/api/jobs/record-applied", data, { quiet: true });
      if (result.recorded) window.dispatchEvent(new Event("marked"));
      if (!dialog.isConnected) return;
      dialog.close();
      toast(result.recorded ? "Application saved." : "Already recorded. Your history is unchanged.");
      if (result.id === job?.id && reload) await reload();
      else location.hash = "#/jobs/" + result.id;
    } catch (problem) {
      error.textContent = problem.message;
      save.disabled = cancel.disabled = false;
    }
  });
  root.append(dialog);
  dialog.showModal();
}
