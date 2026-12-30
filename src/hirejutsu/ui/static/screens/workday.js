// Workday uses an assisted window. The applicant controls sign-in, progression and submission.
import { get } from "../api.js";
import { recordSubmission } from "../mark.js";
import { ask, toast } from "../parts.js";
import { finish, start } from "../tasks.js";

export const guidance = "Sign in and check each step before continuing. Hirejutsu fills recognized fields and stops at Review. You decide whether to submit.";

export function fillWorkday(job) {
  return assist(`/api/jobs/${job.id}/fill`, { workday_revision: job.workday_revision });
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
  await assist("/api/applications/workday/fill", { url });
}

async function assist(path, body) {
  const task = await finish(await start(path, body));
  const revision = task?.result?.workday_revision;
  if (!task?.job || task.error || !revision) return;
  const job = await get(`/api/jobs/${task.job}`);
  if (job.workday_revision !== revision) {
    toast("The Workday posting changed. Check the job before recording a submission.", { error: true });
    return;
  }
  return recordSubmission(job);
}
