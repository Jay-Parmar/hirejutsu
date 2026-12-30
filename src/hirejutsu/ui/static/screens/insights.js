// Insights: what works, as hirejutsu stats shows it, and what hirejutsu read from your resume, as hirejutsu resume
// shows it, with your bullet bank, each on a tab of its own.
import { get, post } from "../api.js";
import { badge, button, card, fill, h, head, table, toast } from "../parts.js";

// The tabs: the part of Insights each shows, which the address keeps, and its name.
const TABS = [
  ["", "What works"],
  ["resume", "Your resume"],
  ["automation", "Automation"],
];
const ANSWERS = [
  ["Applied", (group) => group.label],
  ["Jobs", (group) => group.jobs, "number"],
  ["Answers", (group) => group.answers, "number"],
  ["Rate", (group) => rate(group), "short"],
];
const STATUSES = [
  ["Status", (row) => badge(row.status)],
  ["Jobs", (row) => row.jobs, "number"],
];
const SKIPS = [
  ["Reason", (row) => row.reason],
  ["Skips", (row) => row.skips, "number"],
  ["Setting to try", (row) => row.tip],
];

export async function show(root, { query }) {
  if (query.get("part") === "resume") await showResume(root);
  else if (query.get("part") === "automation") await showAutomation(root);
  else await showWorks(root);
}

function share(value, total) {
  return total ? `${Math.round(value / total * 100)}%` : "No data";
}

function successStrip(coverage, ready, runs, weeks) {
  const measure = (title, value, total, note) => h("div", {},
    h("strong", {}, title), h("span", {}, share(value, total)),
    h("progress", { max: total || 1, value, "aria-label": title }), h("small", {}, note));
  const [now, previous] = weeks;
  const comparison = previous.runs ? `${share(previous.ready, previous.runs)} the prior week` : "No prior week data";
  return h("div", { class: "handoff-metrics" },
    measure("Playbook coverage", coverage.supported, coverage.picks, `${coverage.picks} recent picks`),
    measure("Ready on first handoff", ready, runs, runs ? `${runs - ready} needed help` : "No attempts yet"),
    measure("Last 7 days", now.ready, now.runs, comparison));
}

function nextStep(reason) {
  switch (reason) {
    case "required_fields": return "Review unanswered questions";
    case "invalid_fields": return "Check the highlighted fields";
    case "resume_needs_review":
    case "existing_resume":
    case "cover_letter_needs_review": return "Check the attached documents";
    case "identity_mismatch": return "Check the signed-in account";
    case "unexpected_destination":
    case "unexpected_form_action": return "Verify the employer and destination";
    case "plan_changed": return "Check documents and prepare again";
    default: return "Inspect the form manually";
  }
}

async function showAutomation(root) {
  const { days, tasks, portals, coverage, weeks, interventions } = await get("/api/automation");
  const manual = Object.entries(coverage.manual_hosts || {});
  if (coverage.other_manual) manual.push(["Other destinations", coverage.other_manual]);
  const count = (key) => tasks.reduce((total, row) => total + row[key], 0);
  const ready = portals.reduce((total, row) => total + row.ready, 0);
  const runs = portals.reduce((total, row) => total + row.runs, 0);
  fill(root, head("Insights", `Last ${days} days`), tabs("automation"),
    successStrip(coverage, ready, runs, weeks),
    card("Form handoffs",
      h("p", { class: "total" }, `${ready} of ${runs}`, h("span", {}, " ready for review")),
      portals.length > 0 && table([
        ["Portal", (row) => row.portal, "short"],
        ["Ready", (row) => row.ready, "number"],
        ["Ready rate", (row) => share(row.ready, row.runs), "number"],
        ["Needs attention", (row) => row.runs - row.ready, "number"],
        ["Average wait", (row) => `${row.seconds}s`, "number"],
        ["Top issue", (row) => row.issue.replaceAll("_", " ") || "None"],
      ], portals),
      h("p", { class: "more" }, "Counts each fill attempt up to handoff. Review time and submissions are separate.")),
    interventions.length > 0 && card("Where forms stopped",
      table([
        ["Portal", (row) => row.portal],
        ["Reason", (row) => row.reason.replaceAll("_", " ")],
        ["Attempts", (row) => row.attempts, "number"],
        ["Next step", (row) => nextStep(row.reason)],
      ], interventions),
      h("a", { href: "#/applications?stage=attention" }, "View applications still needing attention")),
    card("Recent picks",
      h("p", {}, `${coverage.supported} supported by a verified playbook, ` +
        (coverage.assisted ? `${coverage.assisted} with assisted steps, ` : "") +
        `${coverage.manual} with other destinations.`),
      manual.length > 0 && table([
        ["Manual destination", ([host]) => host],
        ["Picks", ([, jobs]) => jobs, "number"],
      ], manual),
      coverage.manual > 0 && h("a", { href: "#/applications?stage=manual" }, "View manual applications")),
    card("Model usage",
      h("p", { class: "total" }, count("calls"), h("span", {}, " requests")),
      tasks.length > 0 && table([
        ["Task", (row) => row.task, "short"],
        ["Calls", (row) => row.calls, "number"],
        ["Failed", (row) => row.failed, "number"],
        ["Reused results", (row) => row.reused, "number"],
        ["Input characters", (row) => row.input_chars.toLocaleString(), "number"],
        ["Input tokens", (row) => row.metered ? row.input_tokens.toLocaleString() : "Unknown", "number"],
        ["Output tokens", (row) => row.metered ? row.output_tokens.toLocaleString() : "Unknown", "number"],
      ], tasks),
      h("p", { class: "more" }, `Providers reported tokens for ${count("metered")} of ${count("calls")} requests. ` +
        "External agent sessions are excluded.")));
}

// The tabs, with the one that shows marked.
function tabs(current) {
  const links = TABS.map(([part, name]) => {
    const address = part ? `#/insights?part=${part}` : "#/insights";
    return h("a", { href: address, "aria-current": part === current && "page" }, name);
  });
  return h("nav", { class: "tabs", "aria-label": "Insights" }, links);
}

// What works: how your applications went, by status, by week and by what gets answers, and why you skip jobs.
async function showWorks(root) {
  const data = await get("/api/stats");
  const gaps = h("div", { "aria-live": "polite" }, h("p", {}, "Checking your shortlist..."));
  fill(
    root,
    head("Insights", data.applied === 1 ? "1 application" : `${data.applied} applications`),
    tabs(""),
    h(
      "div",
      { class: "columns" },
      dailyGoals(data.goals),
      applications(data),
      weeks(data),
      card("Jobs by status", table(STATUSES, data.statuses)),
      card("Skill gaps", gaps),
      data.comparison.channels.length > 0 && channelOutcomes(data.comparison),
      data.resumes.length > 0 && resumeOutcomes(data.resumes, data.comparison),
      data.answers.length > 0 && answers(data),
      data.skips.length > 0 && skips(data),
    ),
  );
  showGaps(gaps);
}

// A long shortlist or an unreadable resume should not delay the weekly results.
async function showGaps(panel) {
  const data = await get("/api/skill-gaps", { quiet: true }).catch(() => ({ problem: "Could not check the shortlist." }));
  if (data.problem) {
    fill(panel, h("p", { class: "none" }, data.problem, " ", h("a", { href: "#/insights?part=resume" }, "Review resume")));
    return;
  }
  if (!data.jobs) {
    fill(panel, h("p", { class: "none" }, "Save a ", h("a", { href: "#/jobs" }, "job"),
      " or make today's picks to compare skills."));
    return;
  }
  const examples = (row) => h("details", { class: "gap-examples" }, h("summary", {}, row.skill),
    h("ul", {}, row.examples.map((job) => h("li", {},
      h("a", { href: `#/jobs/${job.id}` }, `${job.title} at ${job.company}`)))));
  const jobs = data.jobs === 1 ? "1 open job" : `${data.jobs} open jobs`;
  fill(panel,
    h("p", { class: "about" }, `Checked ${jobs} from saved jobs and today's picks against your main resume and `,
      h("a", { href: "#/settings" }, "Extra skills"), ". Optional mentions are excluded."),
    data.skills.length ? [
      table([
        ["Skill", examples],
        ["Jobs", (row) => row.jobs, "number"],
        ["Required", (row) => row.required, "number"],
      ], data.skills),
      h("p", { class: "more" }, "Expand a skill to check the wording in example jobs. Required counts come from headings."),
    ] : h("p", { class: "more" }, "No missing skills detected in the available text."));
}

function dailyGoals(goals) {
  const fields = [["reviews", "Picks reviewed"], ["applications", "Applications recorded"]];
  const panel = h("div", {});
  const meter = ([key, label]) => {
    const value = goals[key];
    const target = goals.targets[key];
    return h("div", { class: "goal" },
      h("span", {}, label), h("strong", {}, value, target > 0 && ` / ${target}`),
      target > 0 && h("progress", { value: Math.min(value, target), max: target, "aria-label": label }));
  };
  function draw() {
    const active = Object.values(goals.targets).some(Boolean);
    fill(panel, fields.map(meter), h("div", { class: "actions" },
      button(active ? "Edit goals" : "Set goals", edit), h("a", { href: "#/today" }, "Go to Today")));
  }
  function edit() {
    const boxes = fields.map(([key, label]) => h("label", {}, label,
      h("input", { type: "number", name: key, min: 0, max: goals.maximum, step: 1, value: goals.targets[key] || "" })));
    const save = h("button", { type: "submit", class: "primary" }, "Save goals");
    const form = h("form", { class: "daily-goals" }, boxes,
      h("p", { class: "about" }, "Leave a target blank to turn it off. Goals only track progress."),
      h("div", { class: "actions" }, save, button("Cancel", draw)));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (save.disabled) return;
      const targets = Object.fromEntries([...new FormData(form)].map(([key, value]) => [key, Number(value)]));
      const controls = [...form.elements];
      controls.forEach((element) => { element.disabled = true; });
      try {
        const result = await post("/api/goals", targets);
        goals.targets = result.targets;
        draw();
        toast("Daily goals saved");
      } finally {
        controls.forEach((element) => { element.disabled = false; });
      }
    });
    fill(panel, form);
    form.querySelector("input").focus();
  }
  draw();
  return card("Daily goals", h("p", { class: "about" }, "Today's open picks and submissions across all jobs."), panel);
}

function comparison(first, rows, { days, minimum }) {
  const duration = days === 1 ? "1 day" : `${days} days`;
  const result = (key) => (row) => {
    const percentage = row.window.rates[key];
    return [row.window[key], percentage && h("span", { class: "few" }, ` (${percentage})`)];
  };
  return [
    h("p", { class: "about" }, `Results from the first ${duration} for jobs submitted at least ${duration} ago. ` +
      `Rates appear after ${minimum} jobs. Either counts each job once.`),
    table([
      first,
      ["Compared / total", (row) => `${row.window.mature} / ${row.jobs}`, "number"],
      ["Interviews", result("interviews"), "number"],
      ["Offers", result("offers"), "number"],
      ["Either", result("positive"), "number"],
    ], rows),
  ];
}

function channelOutcomes(data) {
  const note = data.enabled
    ? `Ranking needs ${data.channel_minimum} qualifying jobs each on career pages and job boards. ` +
      "A channel earns a boost if its interview or offer rate is positive and at least twice the other rate."
    : "Learning is off. These results have no effect on picks.";
  return h("div", { class: "wide insight-table" }, card("Interviews and offers",
    comparison(["Applied", (row) => row.label], data.channels, data),
    h("p", { class: "more" }, note)));
}

function resumeOutcomes(rows, data) {
  const file = ["Resume", (row) => [row.name, " ", h("code", {}, row.version)]];
  return h("div", { class: "wide insight-table" }, card("Resume versions",
    h("p", {}, "Only files you confirmed sending count. Identical files share a row, even after a rename."),
    comparison(file, rows, data),
    h("details", { class: "resume-history" }, h("summary", {}, "All confirmed submissions"),
      table([
        file,
        ["Applications", (row) => row.jobs, "number"],
        ["Waiting", (row) => row.waiting, "number"],
        ["Interviews", (row) => row.interviews, "number"],
        ["Offers", (row) => row.offers, "number"],
      ], rows))));
}

// How many of your applications got an interview or offer, the picks shown, where you applied most and how long
// answers took.
function applications(data) {
  const response = data.applied > 0
    ? [h("p", { class: "total" }, data.rate, h("span", {}, " response rate")), h("p", {}, data.response)]
    : [h("p", { class: "none" }, "No applications yet. Mark the jobs you apply to on Today or on their own screen.")];
  return card(
    "Applications",
    ...response,
    h("p", {}, `Picks shown: ${data.picks}`),
    data.top.length > 0 && h("p", {}, `Top companies: ${data.top.join(", ")}`),
    data.median && h("p", {}, data.median),
  );
}

// Which ways of applying get answers: where and how you applied, how soon and at what score, each part under a line.
function answers(data) {
  const about = "All current attempts, including recent submissions. An answer is an interview, offer or rejection. " +
    "Fewer than 5 applications are too few to tell.";
  const found = card("What gets answers", h("p", { class: "about" }, about), parts(data.answers));
  return h("div", { class: "wide" }, found);
}

// A table of ANSWERS whose rows come in parts, with a line between two parts.
function parts(groups) {
  const titles = ANSWERS.map(([title, , kind]) => h("th", { class: kind, scope: "col" }, title));
  const bodies = groups.map((rows) => {
    return h("tbody", {}, rows.map((row) => h("tr", {}, ANSWERS.map(([, cell, kind]) => {
      return h("td", { class: kind }, cell(row));
    }))));
  });
  return h("div", { class: "table" }, h("table", { class: "parts" }, h("thead", {}, h("tr", {}, titles)), bodies));
}

// The answer rate of a group with a bar for it, or that the group is too small to tell.
function rate(group) {
  if (group.share === null) return h("span", { class: "few" }, group.rate);
  return [bar(group.share), ` ${group.rate}`];
}

// Submission and outcome dates can fall in different weeks.
function weeks(data) {
  const most = Math.max(1, ...data.weeks.map((week) => week.applied));
  const current = data.weeks.at(-1);
  const columns = [
    ["Week of", (week) => week === current ? h("strong", {}, week.week, " (so far)") : week.week, "short"],
    ["Applied", (week) => week.applied, "number"],
    ["", (week) => bar(week.applied / most)],
    ["Interviews", (week) => week.interview, "number"],
    ["Offers", (week) => week.offer, "number"],
    ["Rejections", (week) => week.rejected, "number"],
  ];
  return h("div", { class: "wide insight-table weekly" }, card("Applications per week",
    h("p", { class: "about" }, "Weeks start on Monday. Each outcome appears in the week you first recorded it, " +
      "even if you applied earlier."),
    table(columns, data.weeks)));
}

// A bar that is full at 1.
function bar(share) {
  const part = h("span", {});
  part.style.width = `${Math.round(share * 100)}%`;
  return h("span", { class: "share" }, part);
}

// The reasons you gave for skipping jobs lately, with a setting to try for the clear ones.
function skips(data) {
  const about = `Why you skipped jobs in the last ${data.recent} days. hirejutsu never changes your settings itself.`;
  return card(
    "Skip reasons",
    h("p", { class: "about" }, about),
    table(SKIPS, data.skips),
    h("p", { class: "more" }, "Change them in ", h("a", { href: "#/settings" }, "Settings"), "."),
  );
}

// Your resume: the skills, titles, years and places hirejutsu has from it, the other versions of it and your bank.
async function showResume(root) {
  const data = await get("/api/resume");
  const bank = h("div", {});
  fill(
    root,
    head("Insights", data.read.file),
    tabs("resume"),
    h("div", { class: "columns" }, read(data.read), versions(data.versions), bank),
  );
  fill(bank, bankCard(bank, data.bank));
}

// What hirejutsu read from your resume, as hirejutsu resume shows it, or why it can't read it.
function read(found) {
  if (found.problem) {
    const fix = h("p", { class: "more" }, "Choose your resume in the ", h("a", { href: "#/setup" }, "setup"), ".");
    return h("div", { class: "wide" }, card("What hirejutsu read", h("p", { class: "none" }, found.problem), fix));
  }
  const skills = found.skills.map((skill) => h("li", {}, skill));
  const facts = [
    ["Resume", `${found.path} (${found.characters} characters)`],
    [`Skills (${found.skills.length})`, skills.length > 0 ? h("ul", { class: "skills" }, skills) : "none found"],
    ["Titles", found.titles.join(", ") || "none found"],
    ["Years of experience", found.years],
    ["Places", found.places.join(", ") || "none"],
  ];
  const few = h("p", { class: "more" }, "Few skills were found. Add yours as Extra skills in ", settings(), ".");
  return h(
    "div",
    { class: "wide" },
    card(
      "What hirejutsu read",
      h("dl", { class: "details" }, facts.flatMap(([label, value]) => [h("dt", {}, label), h("dd", {}, value)])),
      found.few && few,
      h("p", { class: "about more" }, "What you set in ", settings(), " counts first: target titles, extra skills, "
        + "years and places."),
    ),
  );
}

// A link to Settings, where the target titles, extra skills, years and places are.
function settings() {
  return h("a", { href: "#/settings" }, "Settings");
}

// The other versions of your resume under resumes in the config, each with the skills it shows.
function versions(found) {
  const about = "Each pick names the version that fits it best, and Fill application uploads that one.";
  const none = "None. List them under resumes in config.yaml, like [backend.pdf, data.pdf].";
  const items = found.files.map((file) => {
    const skills = file.skills.length === 1 ? "1 skill" : `${file.skills.length} skills`;
    const shows = file.skills.length > 0 ? `${skills}: ${file.skills.join(", ")}` : "no skills found";
    return h("li", {}, h("strong", {}, file.name), `: ${file.problem || shows}`);
  });
  const list = items.length > 0 ? h("ul", { class: "versions" }, items) : h("p", { class: "none" }, none);
  const shown = found.problem ? h("p", { class: "none" }, found.problem) : list;
  return card("Other versions", h("p", { class: "about" }, about), shown);
}

// Your bullet bank, which Tailor resume picks from: what is in it and a button that opens it, or a button that starts
// it from your resume, as tailor --init does. said is what starting it said.
function bankCard(element, bank, said = []) {
  const about = "Tailor resume on a job's screen picks the bullets that fit the job from your bank.";
  const content = [h("p", { class: "about" }, about), ...said.map((line) => h("p", {}, line))];
  if (bank.problem) content.push(h("p", { class: "none" }, bank.problem));
  if (bank.there) {
    content.push(bank.line && h("p", {}, bank.line));
    content.push(h("div", { class: "actions" }, button(`Open ${bank.name}`, () => openBank(bank.name))));
  } else if (bank.name) {
    const begin = button("Start from my resume", () => startBank(element, bank, begin));
    content.push(h("p", {}, `No ${bank.name} yet. Start it from your resume, then check where each line went.`));
    content.push(h("div", { class: "actions" }, begin));
  }
  return card("Bullet bank", ...content);
}

// Start the bank from your resume. The button is off until the answer comes, so a second click writes nothing.
async function startBank(element, bank, control) {
  control.disabled = true;
  let data;
  try {
    data = await post("/api/bank/start");
  } finally {
    control.disabled = false;
  }
  fill(element, bankCard(element, { ...bank, there: true }, data.lines));
  toast(`Started ${data.name} from your resume`);
}

async function openBank(name) {
  await post("/api/bank/open");
  toast(`Opened ${name} in your editor`);
}
