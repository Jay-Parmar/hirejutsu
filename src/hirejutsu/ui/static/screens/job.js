// Job: one job in full, with what show, explain and fit print about it, and what you do with it.
import { get, post } from "../api.js";
import { enso } from "../icons.js";
import { setStatus } from "../mark.js";
import { ask, badge, button, card, fill, h, head, linkify, table, toast } from "../parts.js";
import { follow, running, start } from "../tasks.js";
import { practice } from "./practice.js";
import { receipts } from "./receipts.js";
import { recordButton } from "./record.js";
import { progress } from "./run.js";
import { fillWorkday, guidance } from "./workday.js";

export async function show(root, { params, query }) {
  const score = card("Score", note("Scoring the job..."));
  const fit = card("Fit", note("Reading your resume..."));
  // What the buttons that write files and fill the form for the job made.
  const made = results();
  const rehearse = query.get("prep") === "1";
  let practiceStatus = null;
  let tools = null;
  // Keep the score, fit and files in place after a change. New attempts can have different interview rounds.
  const load = async () => {
    const job = await get(`/api/jobs/${params.id}`);
    if (!tools || tools.revision !== job.workday_revision) tools = makers(job, made, load);
    fill(
      root,
      h("p", { class: "back" }, h("a", { href: "#/today", onClick: goBack }, "Back")),
      head(job.title, job.company, job.closed && badge("Closed"), badge(job.status)),
      actions(job, load, tools, root, rehearse),
      job.manual_portal && manualGuidance(job),
      job.workday_revision && h("p", { class: "more" }, guidance),
      h("div", { class: "columns" },
        made.element, details(job), timeline(job, load), receipts(job.receipts), score, fit, description(job)),
    );
    if (rehearse && practiceStatus !== job.status) {
      practiceStatus = job.status;
      practice(params.id, made);
    }
  };
  await load();
  showMatch(params.id, score, fit);
  // The form is filled in the background, one task at a time, so its button waits while a task runs. The steps of
  // a fill for this job show here as it goes.
  return follow((task) => {
    if (tools.form) tools.form.disabled = Boolean(task && task.running);
    if (task && task.job === Number(params.id)) made.put("fill", progress(task));
  });
}

function manualGuidance(job) {
  if (!job.prior_application) {
    return h("p", { class: "more" },
      `Complete the form on ${job.manual_portal}. After you submit, log the date here for follow-ups.`);
  }
  if (job.prior_application === job.id) {
    return h("p", { class: "more" },
      "An earlier application is on file. If you submitted again, choose applied and click Set status.");
  }
  return h("p", { class: "more" }, "See the earlier application on ",
    h("a", { href: `#/jobs/${job.prior_application}` }, `job #${job.prior_application}`), ".");
}

// Open the job on its site, write files for it, fill its form, and give it any status.
function actions(job, load, tools, root, rehearse) {
  const options = job.statuses.map((status) => h("option", { selected: status === job.status }, status));
  const choice = h("select", {}, options);
  const set = async () => {
    if (choice.value === job.status || !(await setStatus(job, choice.value, "this job"))) return;
    await load();
    toast(`Marked as ${choice.value}`);
  };
  const prepare = button("Prepare application", () => busy(prepare, async () => {
    await post(`/api/applications/${job.id}/prepare`);
    if (prepare.isConnected) location.hash = `#/applications?q=%23${job.id}`;
  }), { kind: "primary", icon: "jobs" });
  prepare.title = "Choose documents locally and review the plan in Applications";
  return h(
    "div",
    { class: "actions" },
    // A job whose link is not a web link has "#" for it and nothing to open.
    job.can_prepare && prepare,
    job.workday_revision && tools.form,
    button(job.manual_portal ? "Open " + job.manual_portal : "Open", () => open(job), {
      kind: job.can_prepare || job.workday_revision ? null : "primary",
      disabled: job.url === "#", icon: "open" }),
    tools.tailor,
    job.manual_portal && !job.prior_application && recordButton(root, job, load),
    job.can_assist && !job.workday_revision && tools.form,
    !rehearse && h("a", { href: `#/jobs/${job.id}?prep=1` }, "Interview practice"),
    tools.prep,
    h("div", { class: "job-mark" }, h("label", {}, "Status", choice), button("Set status", set)),
  );
}

// The buttons that make something for the job: a resume and cover note tailored to it, its application form
// filled in a browser window of its own, for a form hirejutsu fills, and its interview prep pack.
function makers(job, made, reload) {
  const tailor = button("Tailor resume", () => busy(tailor, () => tailorResume(job, made)), { icon: "tailor" });
  const workday = Boolean(job.workday_revision);
  const assist = async () => {
    if (await fillWorkday(job) && form.isConnected) await reload();
  };
  const form = job.form ? button(workday ? "Fill Workday form" : "Fill application",
    workday ? assist : () => start(`/api/jobs/${job.id}/fill`),
    { icon: "fill", kind: workday ? "primary" : null, disabled: running() }) : null;
  if (form) form.title = `Assisted ${job.form} form. Check the account and destination before filling.`;
  const prep = button("Write prep pack", () => busy(prep, () => writePrep(job, made)), { icon: "prep" });
  return { tailor, form, prep, revision: job.workday_revision };
}

// Do what a button does, with the button off meanwhile, so a second click writes nothing twice.
async function busy(control, work) {
  control.disabled = true;
  try {
    await work();
  } finally {
    control.disabled = false;
  }
}

// The cards of what the buttons made, at the top of the job, newest of each kind only.
function results() {
  const element = h("div", { class: "made wide" });
  const cards = {};
  const put = (name, part) => {
    cards[name] = part;
    fill(element, cards.tailor, cards.fill, cards.prep, cards.practice);
  };
  return { element, put };
}

// Write a resume and cover note for the job from the bullets in your bank, and show what it came to.
async function tailorResume(job, made) {
  const data = await post(`/api/jobs/${job.id}/tailor`);
  if (data.missing) {
    await startBank(data.missing, made);
    return;
  }
  made.put("tailor", card("Resume and cover note", ...lines(data.lines), ...written(data)));
  toast("Wrote a resume and cover note");
}

// Without a bullet bank, offer to start it from your resume as tailor --init does, then say to check it.
async function startBank(path, made) {
  const text = `Tailoring picks from the bullets in ${path}, which is not there yet. Start it from your resume?`;
  if (!(await ask({ title: "Start your bullet bank?", text, confirm: "Start from my resume" }))) return;
  const data = await post("/api/bank/start");
  const open = button(`Open ${data.name}`, () => openBank(data.name));
  made.put("tailor", card("Resume and cover note", ...lines(data.lines), h("div", { class: "actions" }, open)));
}

async function openBank(name) {
  await post("/api/bank/open");
  toast(`Opened ${name} in your editor`);
}

// Write the job's interview prep pack, which opens in your own browser, and show it in short.
async function writePrep(job, made) {
  const data = await post(`/api/jobs/${job.id}/prep`);
  made.put("prep", card("Prep pack", ...lines(data.lines), ...written(data)));
  toast("Opened the prep pack in your browser");
}

function lines(texts) {
  return texts.map((text) => h("p", {}, text));
}

// The files a button wrote, each opened with a click on its name, and the folder they are in.
function written(data) {
  const files = data.files.map((file) => h("li", {}, button(file.name, () => openFile(file), { kind: "file" })));
  const folder = button("Open folder", () => openFolder(data.files[0]));
  return [
    h("h3", {}, "Files"),
    h("ul", { class: "files" }, files),
    h("p", { class: "folder" }, h("span", {}, `In ${data.folder}`), folder),
  ];
}

async function openFile(file) {
  await post(`/api/files/${file.number}/open`);
  toast(`Opened ${file.name}`);
}

async function openFolder(file) {
  await post(`/api/files/${file.number}/folder`);
  toast("Opened the folder");
}

// Show the job on its site in your own browser, to read it and apply there.
async function open(job) {
  await post("/api/open", { url: job.url });
  toast("Opened in your browser");
}

// Back is the screen you came from. A window that opened on the job has none, so there it is Today.
function goBack(event) {
  if (window.history.length > 1) {
    event.preventDefault();
    window.history.back();
  }
}

function details(job) {
  const facts = job.facts.flatMap(([label, value]) => [h("dt", {}, label), h("dd", {}, linkify(value))]);
  return card("Details", h("dl", { class: "details" }, facts));
}

// Each change of status and each note, oldest first, and a box to add a note.
function timeline(job, load) {
  const entries = job.history.map((entry) => {
    return h(
      "li",
      {},
      h("time", {}, entry.at),
      entry.status && badge(entry.status),
      entry.note && h("span", { class: "note" }, entry.note),
    );
  });
  const list = entries.length ? h("ol", { class: "history" }, entries) : note("Nothing yet.");
  return card("History and notes", list, noteForm(job, load),
    h("div", { class: "actions" },
      h("a", { href: `#/pipeline/${job.id}` }, "Application timeline and company history"),
      h("a", { href: `#/followups?job=${job.id}` }, "Replies and follow-ups")));
}

function noteForm(job, load) {
  const box = h("textarea", { rows: "2", "aria-label": "Note", placeholder: "Write a note" });
  const add = async (event) => {
    event.preventDefault();
    await post(`/api/jobs/${job.id}/notes`, { text: box.value });
    await load();
    toast("Note added");
  };
  return h("form", { class: "note-form", onSubmit: add }, box, h("button", { type: "submit" }, "Add note"));
}

function description(job) {
  const text = job.description ? linkify(job.description) : "No description saved.";
  return h("div", { class: "wide" }, card("Description", h("div", { class: "description" }, text)));
}

// Fill the Score and Fit cards. Scoring a job against your resume takes a moment, so the rest shows first.
async function showMatch(id, score, fit) {
  let match;
  try {
    match = await get(`/api/jobs/${id}/match`, { quiet: true });
  } catch (error) {
    // Without a resume, for one, there is nothing to score with. Both cards say why.
    put(score, note(error.message));
    put(fit, note(error.message));
    return;
  }
  put(score, scoreParts(match));
  put(fit, fitParts(match));
}

// Put new content in a card, under its title.
function put(part, content) {
  fill(part, part.firstElementChild, content);
}

// A line in a card that stands in for content: that it is on its way, or why there is none.
function note(text) {
  return h("p", { class: "none" }, text);
}

// What explain prints: the score, the parts it is made of with their weights, the filters and the reasons.
function scoreParts(match) {
  const columns = [
    ["Part", (part) => part.name],
    ["Score", (part) => part.score.toFixed(2), "number"],
    ["Weight", (part) => part.weight.toFixed(2), "number"],
  ];
  const checks = match.checks.map(({ name, problem }) => {
    return problem ? h("li", { class: "failed" }, `${name}: failed, ${problem}`) : h("li", {}, `${name}: passed`);
  });
  const reasons = match.reasons.map((reason) => h("li", {}, linkify(reason)));
  return [
    h("div", { class: "score big" }, enso(match.score, { size: 76 }),
      h("p", { class: "total" }, match.score.toFixed(2))),
    table(columns, match.parts),
    h("h3", {}, "Filters"),
    h("ul", { class: "checks" }, checks),
    reasons.length > 0 && h("h3", {}, "Reasons"),
    reasons.length > 0 && h("ul", { class: "reasons" }, reasons),
  ];
}

// What fit prints: the job's skills your resume shows, each with the line that shows it, and the ones it doesn't.
function fitParts(match) {
  const shown = match.shown.map(({ skill, line }) => h("li", {}, h("strong", {}, skill), `: ${line}`));
  const missing = match.missing.map(({ skill, part }) => h("li", {}, part ? `${skill} (${part})` : skill));
  const none = shown.length ? "Your resume shows every skill the job names." : "No skills found in the job.";
  return [
    h("p", {}, match.resume),
    shown.length > 0 && h("h3", {}, "Skills your resume shows"),
    shown.length > 0 && h("ul", { class: "shown" }, shown),
    missing.length > 0 && h("h3", {}, "The job asks for these and your resume doesn't show them"),
    missing.length > 0 && h("ul", { class: "missing" }, missing),
    !missing.length && h("p", {}, none),
    h("p", {}, match.years),
    h("p", {}, match.title),
  ];
}
