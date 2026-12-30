// Follow-ups: the day's to-do list, with a message to copy for each follow-up due, and noting that you sent it.
import { get, post } from "../api.js";
import { button, card, draft, empty, fill, h, head, toast } from "../parts.js";

export async function show(root, { query }) {
  const id = query.get("job");
  const single = /^[1-9]\d{0,17}$/.test(id);
  let version = 0;
  const load = async () => {
    const current = ++version;
    const data = await get(single ? `/api/followups/${id}` : "/api/followups");
    if (current !== version) return;
    if (single) {
      fill(root, head("Follow-ups", data.company), more("#/followups", "Today's list"),
        data.unsigned && unsigned(), card("Replies and reminders", h("ul", { class: "due" }, dueItem(data, load, true))));
    } else {
      fill(root, head("Follow-ups", data.date, data.count), parts(data, load));
    }
  };
  await load();
  // What you marked meanwhile, on Today or with hirejutsu in a terminal, shows when you come back to the window.
  window.addEventListener("focus", load);
  return () => window.removeEventListener("focus", load);
}

// The parts of the list, in the order to work through them, leaving out those with nothing in them.
function parts(data, load) {
  if (!data.apply.length && !data.asks.length && !data.due.length && !data.quiet.length) {
    return empty("Nothing to do today", "Picks to apply to, people to ask and follow-ups due show here.");
  }
  const apply = jobs(data.apply, (job) => `#${job.number} `);
  const asks = jobs(data.asks, (ask) => `${ask.person} for `);
  return [
    data.unsigned && unsigned(),
    data.apply.length > 0 && card("Apply", apply, more("#/today", "Mark them on Today")),
    data.asks.length > 0 && card("Ask for a referral", asks, more("#/people", "See the messages on People")),
    data.due.length > 0 && card("Follow up", h("ul", { class: "due" }, data.due.map((due) => dueItem(due, load)))),
    data.quiet.length > 0 && card("No reply", jobs(data.quiet)),
  ];
}

// The messages are signed with the name in Your details.
function unsigned() {
  const fix = h("a", { href: "#/details" }, "Add it in Your details");
  return h("p", { class: "intro" }, "Your name is missing from the sign off. ", fix, ".");
}

// Jobs, each leading to its Job screen, after what before(job) says, like its pick number.
function jobs(list, before = () => "") {
  return h("ul", {}, list.map((job) => h("li", {}, before(job), jobLink(job), ` at ${job.company}`)));
}

function jobLink(job) {
  return h("a", { href: `#/jobs/${job.id}` }, job.title);
}

function more(href, text) {
  return h("p", { class: "more" }, h("a", { href }, text));
}

function dueItem(due, load, single = false) {
  return h("li", {},
    h("div", { class: "followup-title" },
      h("h3", {}, jobLink(due), ` at ${due.company}`),
      !single && h("a", { href: `#/followups?job=${due.id}` }, "All reminders"),
      due.url !== "#" && button("Open", () => open(due), { icon: "open" })),
    !due.steps.length && h("p", { class: "hint" }, "No open reminders. Earlier actions are in the job history."),
    due.steps.map((step) => reminder(due, step, load)));
}

function timing(step) {
  if (step.quiet) return `No reply as of ${step.quiet}`;
  if (step.done) return `Waiting for a reply since ${step.done}`;
  if (step.snoozed) return `Snoozed until ${step.due}`;
  if (step.overdue === undefined) return `Due ${step.due}`;
  if (!step.overdue) return "Due today";
  return step.overdue === 1 ? "1 day overdue" : `${step.overdue} days overdue`;
}

function reminder(job, step, load) {
  const actions = h("div", { class: "actions" },
    !step.done && !step.quiet && button("Followed up", () => record("done"), { kind: "primary" }),
    button("Reply received", () => record("reply")),
    step.earliest && button("Snooze", () => snooze(step, (until) => record("snooze", { until }))));

  async function record(action, extra = {}) {
    const buttons = actions.querySelectorAll("button");
    for (const button of buttons) button.disabled = true;
    try {
      const saved = await post(`/api/followups/${job.id}/${action}`, { step: step.key, ...extra });
      toast(`${saved.note} · ${job.company}`);
    } finally {
      for (const button of buttons) button.disabled = false;
      await load();
    }
  }

  return h("div", { class: "step", role: "group", "aria-label": step.target },
    h("span", { class: `reminder-time${step.overdue ? " overdue" : ""}` }, timing(step)),
    h("p", {}, step.note), step.text && draft(step, "message"), actions);
}

function snooze(step, save) {
  const date = h("input", { type: "date", min: step.earliest, value: step.earliest, required: true });
  const dialog = h("dialog", { "aria-label": "Snooze reminder" },
    h("form", { method: "dialog" },
      h("h2", {}, "Snooze reminder"),
      h("p", {}, step.note),
      h("label", {}, "Remind me on", date),
      h("div", { class: "buttons" },
        button("Cancel", () => dialog.close()),
        h("button", { type: "submit", class: "primary", value: "save" }, "Save reminder"))));
  dialog.addEventListener("close", () => {
    dialog.remove();
    if (dialog.returnValue === "save") save(date.value);
  });
  document.body.append(dialog);
  dialog.showModal();
}

// Show the job on its site in your own browser, where you can check how your application stands.
async function open(due) {
  await post("/api/open", { url: due.url });
  toast("Opened in your browser");
}
