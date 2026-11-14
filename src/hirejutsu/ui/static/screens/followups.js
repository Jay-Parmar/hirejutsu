// Follow-ups: the day's to-do list, with a message to copy for each follow-up due, and noting that you sent it.
import { get, post } from "../api.js";
import { button, card, draft, empty, fill, h, head, toast } from "../parts.js";

export async function show(root) {
  const load = async () => {
    const data = await get("/api/followups");
    fill(root, head("Follow-ups", data.date, data.count), parts(data, load));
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

// A job with follow-ups due: what you did and what to do now, with the message to send for each, then a button
// for when you have followed up.
function dueItem(due, load) {
  const followed = button("Followed up", () => done(due, followed, load));
  return h(
    "li",
    {},
    h("h3", {}, jobLink(due), ` at ${due.company}`),
    due.steps.map((step) => h("div", { class: "step" }, h("p", {}, step.note), step.text && draft(step, "message"))),
    h("div", { class: "actions" }, followed, due.url !== "#" && button("Open", () => open(due))),
  );
}

// Note that you followed up on a job, which then waits for an answer and leaves the list.
async function done(due, followed, load) {
  followed.disabled = true;
  try {
    await post(`/api/followups/${due.id}/done`);
  } finally {
    followed.disabled = false;
  }
  await load();
  toast(`Noted that you followed up on ${due.title} at ${due.company}`);
}

// Show the job on its site in your own browser, where you can check how your application stands.
async function open(due) {
  await post("/api/open", { url: due.url });
  toast("Opened in your browser");
}
