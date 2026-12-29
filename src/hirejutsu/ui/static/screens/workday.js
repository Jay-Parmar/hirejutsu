// Workday uses an assisted window. The applicant controls sign-in, progression and submission.
import { ask, toast } from "../parts.js";
import { start } from "../tasks.js";

export const guidance = "Sign in and check each step before continuing. Hirejutsu fills recognized fields and stops at Review. You decide whether to submit.";

export function fillWorkday(job) {
  return start(`/api/jobs/${job.id}/fill`, { workday_revision: job.workday_revision });
}

export async function fillWorkdayLink() {
  const url = await ask({
    title: "Fill a Workday form",
    field: "Workday job link",
    text: "Paste a public job posting from myworkdayjobs.com or myworkdaysite.com. " + guidance,
    confirm: "Fill Workday form",
  });
  if (url === null) return;
  if (!url) return toast("Paste a Workday job link first.", { error: true });
  await start("/api/applications/workday/fill", { url });
}
