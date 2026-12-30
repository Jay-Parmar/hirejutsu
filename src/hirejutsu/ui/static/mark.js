// Marking a job, the same from every screen.
import { post } from "./api.js";
import { ask } from "./parts.js";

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
