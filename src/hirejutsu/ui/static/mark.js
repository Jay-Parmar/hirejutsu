// Marking a job, the same from every screen.
import { post } from "./api.js";
import { ask, button, h, toast } from "./parts.js";

// Give a job a status. A skip first asks why, which you may leave empty, and name is what the question calls
// the job, like "#3" or "this job". It gives false when you cancel.
export async function setStatus(job, status, name, { undoable = false } = {}) {
  const change = { status };
  if (undoable) change.undoable = true;
  if (status === "skipped") {
    const text = `${job.title} at ${job.company}`;
    change.reason = await ask({ title: `Skip ${name}?`, text, field: "Reason (optional)", confirm: "Skip" });
    if (change.reason === null) return false;
  }
  const result = await post(`/api/jobs/${job.id}/status`, change);
  window.dispatchEvent(new Event("marked"));
  return result;
}

export async function recordSubmission(item) {
  const workday = item.workday_revision;
  const documents = [item.resume, item.cover_letter].filter(Boolean);
  const files = h("input", { type: "checkbox" });
  const heading = workday ? "Did you submit on Workday?" : "Did you submit this application?";
  const note = workday ? "Only record a submission if you sent the form yourself. This updates your local history."
    : "This only updates your records. Leave the box clear if you changed any attachments.";
  const dialog = h("dialog", { class: "record-submission", "aria-label": heading },
    h("h2", {}, heading),
    h("p", {}, h("strong", {}, item.title), " at ", item.company, ` · #${item.id}`),
    h("p", {}, note),
    documents.length > 0 && h("label", {}, files, h("span", {}, "I sent these exact files",
      h("strong", {}, documents.join(", ")))),
    h("div", { class: "buttons" },
      button("Continue later", () => dialog.close()),
      button(workday ? "I submitted" : "Record submission", () => dialog.close("submitted"), { kind: "primary" })));
  document.body.append(dialog);
  dialog.showModal();
  await new Promise((resolve) => dialog.addEventListener("close", resolve, { once: true }));
  dialog.remove();
  if (dialog.returnValue !== "submitted") return;
  const body = { status: "applied" };
  if (workday) body.workday_revision = workday;
  if (files.checked) body.confirm_plan = item.plan_revision;
  await post(`/api/jobs/${item.id}/status`, body);
  window.dispatchEvent(new Event("marked"));
  toast(`${item.title} marked as applied`);
  return true;
}
