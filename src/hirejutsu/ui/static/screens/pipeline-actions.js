// A drag, a key press and a tap all use the same confirmation.
import { post } from "../api.js";
import { button, h, toast } from "../parts.js";

export const STAGES = { saved: "Saved", applied: "Applied", interview: "Interview", offer: "Offer", rejected: "Rejected" };

function edit(screen, job, title, fields, confirm, save) {
  const error = h("p", { role: "alert" });
  const cancel = button("Cancel", () => dialog.close());
  const form = h("form", {}, h("h2", {}, title),
    h("p", {}, job.title, " at ", job.company, ` · #${job.id}`), fields, error,
    h("div", { class: "buttons" }, cancel, confirm));
  const dialog = h("dialog", { class: "pipeline-edit", "aria-label": title }, form);
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  dialog.addEventListener("cancel", (event) => {
    if (confirm.disabled) event.preventDefault();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (confirm.disabled) return;
    confirm.disabled = cancel.disabled = true;
    try {
      const { path, values, message } = save();
      await post(`/api/pipeline/${job.id}/${path}`, { revision: job.revision, ...values }, { quiet: true });
      dialog.close();
      toast(message);
      window.dispatchEvent(new Event("marked"));
    } catch (problem) {
      error.textContent = problem.message;
      confirm.disabled = cancel.disabled = false;
      return;
    }
    await screen.load(job.id);
  });
  screen.root.append(dialog);
  dialog.showModal();
}

export function move(screen, job, target = job.moves[0]) {
  const choice = h("select", {}, job.moves.map((status) =>
    h("option", { value: status, selected: status === target }, STAGES[status])));
  const summary = h("p", { "aria-live": "polite" });
  const confirm = h("button", { type: "submit", class: "primary" });
  function explain() {
    const status = choice.value;
    confirm.textContent = status === "applied" ? "I submitted it" : `Move to ${STAGES[status]}`;
    summary.textContent = {
      applied: "Only record a form you submitted yourself. To confirm sent files, use Applications instead.",
      saved: "Start a fresh review. Past applications stay in your history. Upcoming rounds leave the schedule.",
      interview: "Schedule the date and time on the application timeline when you have them.",
      offer: "Record an offer. This ends any upcoming rounds.",
      rejected: "Record a rejection. This ends any upcoming rounds.",
    }[status];
  }
  choice.addEventListener("change", explain);
  explain();
  edit(screen, job, `Move from ${STAGES[job.status]}`, [h("label", {}, "Move to", choice), summary], confirm,
    () => ({ path: "move", values: { status: choice.value, confirmed: true },
      message: `${job.title} moved to ${STAGES[choice.value]}` }));
}

// datetime-local has no offset. Preserve the intended wall time across changes in daylight saving.
function clock(date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function schedule(screen, job, round) {
  const name = h("input", { required: true, maxlength: 100, value: round?.round || "", placeholder: "Technical interview" });
  const starts = h("input", { type: "datetime-local", required: true, min: clock(new Date()),
    value: round ? clock(new Date(round.starts_at)) : "" });
  const note = h("textarea", { rows: 3, maxlength: 1000, placeholder: "People, topics or meeting details" }, round?.note);
  const title = round ? "Reschedule round" : "Schedule round";
  const fields = [
    job.status === "applied" && h("p", {}, "Scheduling a round moves this application to Interview."),
    h("label", {}, "Round name", name),
    h("label", {}, `Date and time · ${Intl.DateTimeFormat().resolvedOptions().timeZone}`, starts),
    h("label", {}, "Notes (optional)", note),
  ];
  edit(screen, job, title, fields, h("button", { type: "submit", class: "primary" }, title), () => {
    const date = new Date(starts.value);
    if (clock(date) !== starts.value) throw new Error("Choose an available time in this time zone.");
    return { path: "rounds",
      values: { round: name.value, starts_at: date.toISOString(), note: note.value, replaces: round?.id },
      message: round ? "Round rescheduled" : "Round scheduled" };
  });
}

export function cancelRound(screen, job, round) {
  const summary = h("p", {}, `Remove ${round.round} from the schedule? Your timeline keeps the original entry.`);
  edit(screen, job, "Cancel round", summary, h("button", { type: "submit", class: "primary" }, "Remove round"),
    () => ({ path: `rounds/${round.id}/cancel`, message: "Round cancelled" }));
}
