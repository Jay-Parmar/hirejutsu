// Today: the day's picks and what you do with each, by button or by key.
import { get, post } from "../api.js";
import { enso, icon } from "../icons.js";
import { setStatus } from "../mark.js";
import { badge, button, card, empty, fill, h, head, keys, linkify, monogram, toast } from "../parts.js";
import { STAGES, STATES } from "../stages.js";

const READINESS = { ...STATES, unprepared: "To prepare", prepared: "Ready to fill", unsupported: "Manual" };

// The status each button gives a pick, the name and icon of the button and what the toast then says about the pick.
const MARKS = [
  ["applied", "Applied", "marked as applied", "check"],
  ["skipped", "Skip", "skipped", "skip"],
  ["saved", "Later", "saved for later", "later"],
];
// The keys and what each does, as the line under the picks says it.
const KEYS = [
  ["j", "next"],
  ["k", "previous"],
  ["a", "applied"],
  ["s", "skip"],
  ["l", "later"],
  ["o", "open"],
  ["Enter", "details"],
];
// The place of the pick the keys acted on last, kept for when you come back from another screen.
let place = 0;

export async function show(root, { query }) {
  const screen = { root, picks: [], items: [], selected: place, newOnly: query.has("new"), last: Promise.resolve() };
  await load(screen, place > 0);
  const on = (does) => () => {
    const focused = document.activeElement?.closest(".pick");
    if (focused && !screen.items.includes(focused)) return;
    queue(screen, () => does(screen.selected));
  };
  const stop = keys({
    j: on((index) => move(screen, index + 1)),
    k: on((index) => move(screen, index - 1)),
    a: on((index) => mark(screen, index, "applied")),
    s: on((index) => mark(screen, index, "skipped")),
    l: on((index) => mark(screen, index, "saved")),
    o: on((index) => open(screen.picks[index])),
    Enter: on((index) => details(screen.picks[index])),
  });
  // Picks made while the window was in the back, by hirejutsu run or watch, show when you come back to it.
  const refresh = () => queue(screen, () => load(screen));
  window.addEventListener("focus", refresh);
  return () => {
    stop();
    window.removeEventListener("focus", refresh);
  };
}

// Do one thing at a time, in the order asked for. A key pressed while a pick is being marked then acts on
// the picks as that left them, so two quick presses of a mark two picks and never one pick twice.
function queue(screen, action) {
  screen.last = screen.last.then(action, action);
}

async function load(screen, reveal = false) {
  const data = await get("/api/today");
  draw(screen, data, reveal);
}

function draw(screen, data, reveal = false) {
  const { picks, todo } = data;
  const active = picks.filter((pick) => !pick.closed);
  // Keep closed postings in the history, outside the list that the keys act on.
  screen.picks = screen.newOnly ? active.filter((pick) => pick.status === "new") : active;
  const visible = screen.newOnly ? screen.picks : picks;
  const rows = visible.map((pick) => pickItem(screen, pick));
  screen.items = rows.filter((_, index) => !visible[index].closed);
  const count = picks.length === 1 ? "1 pick" : `${picks.length} picks`;
  const closed = picks.length - active.length;
  const intro = head("Today", data.date, count, closed > 0 && `${closed} closed`, goalLink(data.goals));
  const all = h("a", { href: "#/followups" }, "See the full list on Follow-ups");
  const tasks = todo.length > 0 && card("To do", h("ul", {}, todo.map((line) => h("li", {}, line))),
    h("p", { class: "more" }, all));
  const toggle = picks.length > 0 && button("New only", () => queue(screen, () => {
    if (!toggle.isConnected) return;
    screen.newOnly = !screen.newOnly;
    screen.selected = 0;
    history.replaceState(null, "", screen.newOnly ? "#/today?new" : "#/today");
    draw(screen, data);
    screen.root.querySelector(".new-only")?.focus();
  }), { kind: "new-only", pressed: screen.newOnly });
  const inbox = (picks.length > 0 || data.queue.counts.all > 0) &&
    h("a", { class: "primary-link", href: "#/applications" }, "Review applications", icon("arrow"));
  const header = h("div", { class: "today-head" }, intro, inbox && h("div", { class: "today-tools" }, toggle, inbox));
  const summary = data.queue.counts.all > 0 && applicationQueue(data.queue);
  if (!picks.length) {
    fill(screen.root, header, summary, resumeApplications(data.queue.preview), tasks, noPicks());
    return;
  }
  const list = rows.length ? h("ol", { class: "picks" }, rows)
    : empty(active.length ? "All picks reviewed" : "No open picks", "Turn off New only to see your earlier picks.");
  fill(screen.root, header, summary,
    active.length || tasks ? h("div", { class: "today-grid" },
      h("aside", { class: "daily" }, active.length > 0 && progress(active), tasks, screen.items.length > 0 && keysLine()),
      list,
    ) : list,
  );
  select(screen, screen.selected, reveal);
}

function goalLink(goals) {
  const link = { href: "#/insights" };
  if (!goals) return h("a", link, "Set daily goals");
  const { reviews, applications } = goals.targets;
  return h("a", link, "Daily goals",
    reviews > 0 && ` · ${goals.reviews}/${reviews} reviewed`,
    applications > 0 && ` · ${goals.applications}/${applications} applied`);
}

function applicationQueue({ counts, earlier }) {
  const stages = STAGES.map(([key, label]) => {
    const count = counts[key];
    const content = [h("strong", {}, count), h("span", {}, label)];
    return count ? h("a", { class: key, href: `#/applications?stage=${key}` }, content) : h("span", {}, content);
  });
  return h("nav", { class: "application-queue", "aria-label": "Application queue" },
    h("div", { class: "queue-heading" }, h("h2", {}, "Application queue"),
      h("span", {}, `${counts.all} open`, earlier > 0 && ` · ${earlier} from earlier`)),
    h("div", { class: "queue-stages" }, stages));
}

function resumeApplications(items) {
  if (!items.length) return null;
  return h("section", { class: "resume-applications" },
    h("h2", {}, "Pick up where you left off"),
    items.map((item) => h("a", { href: `#/applications?q=%23${item.id}` },
      monogram(item.company), h("div", {}, h("strong", {}, item.title), h("span", {}, item.company)),
      h("span", { class: `stage ${item.stage}` }, READINESS[item.stage]), icon("arrow"))));
}

function progress(picks) {
  const count = (status) => picks.filter((pick) => pick.status === status).length;
  const reviewed = picks.length - count("new");
  const totals = [["applied", "Applied"], ["saved", "Saved"], ["skipped", "Skipped"]];
  return h("section", { class: "daily-progress" },
    h("img", { src: "/ridge.svg", alt: "", width: 420, height: 156 }),
    h("div", { class: "daily-body" },
      h("h2", {}, "Daily progress"),
      h("p", {}, h("strong", {}, reviewed), ` of ${picks.length} reviewed`),
      h("progress", { value: reviewed, max: picks.length, "aria-label": "Picks reviewed" }),
      h("dl", {}, totals.map(([key, label]) => h("div", {}, h("dt", {}, label), h("dd", {}, count(key))))),
    ),
  );
}

function keysLine() {
  return h("p", { class: "keys" }, KEYS.map(([key, does]) => h("span", {}, h("kbd", {}, key), ` ${does}`)));
}

// How to get the day's picks when there are none yet: a run, from the Run screen.
function noPicks() {
  return empty(
    "No picks for today yet",
    h("p", {}, "To fetch jobs and pick today's best, ", h("a", { href: "#/run" }, "go to Run"), " and click Run now."),
    "The picks show here once the run ends.",
  );
}

function pickItem(screen, pick) {
  const marked = pick.status !== "new";
  const choose = () => select(screen, screen.picks.indexOf(pick), false);
  return h(
    "li",
    { class: marked || pick.closed ? "pick marked" : "pick", onClick: !pick.closed && choose,
      onFocusin: !pick.closed && choose },
    monogram(pick.company),
    h("div", { class: "pick-title" }, title(pick), h("span", { class: "number" }, pick.number),
      marked && badge(pick.status), pick.closed && badge("Closed"), !pick.closed && readiness(pick)),
    score(pick.score), facts(pick), reasons(pick), !pick.closed && actions(screen, pick),
  );
}

function readiness(pick) {
  if (!pick.stage) return null;
  const label = READINESS[pick.stage];
  return h("a", { class: `stage ${pick.stage}`, href: `#/applications?q=%23${pick.id}`,
    "aria-label": `${label} for ${pick.title} at ${pick.company}` }, label, icon("arrow"));
}

// The title leads to the Job screen, with everything about the job.
function title(pick) {
  return h("h2", {}, h("a", { href: `#/jobs/${pick.id}` }, pick.title));
}

// The company, then where, what it pays, when it was posted and the site it came from, leaving out what is not known.
function facts(pick) {
  return h(
    "p",
    { class: "facts" },
    h("span", { class: "company" }, pick.company),
    pick.place && h("span", {}, icon("pin"), pick.place),
    pick.remote && pick.place !== "Remote" && h("span", { class: "remote" }, "Remote"),
    pick.salary && h("span", {}, icon("pay"), pick.salary),
    pick.posted && h("span", {}, icon("later"), `posted ${pick.posted}`),
    h("span", {}, `via ${pick.source}`),
  );
}

// Why the job was picked. Links in a reason, like the company's careers page, can be clicked.
function reasons(pick) {
  if (!pick.reasons.length) return null;
  return h("ul", { class: "reasons" }, pick.reasons.map((reason) => h("li", {}, linkify(reason))));
}

function actions(screen, pick) {
  return h(
    "div",
    { class: "actions" },
    // A job whose link is not a web link has "#" for it and nothing to open.
    button("Open", () => queue(screen, () => open(pick)),
      { kind: "primary", disabled: pick.url === "#", icon: "open" }),
    MARKS.map(([status, name, , drawing]) => {
      const pressed = pick.status === status;
      const markPick = () => mark(screen, screen.picks.findIndex((job) => job.id === pick.id), status);
      return button(name, () => queue(screen, markPick), { pressed, icon: drawing });
    }),
  );
}

// Make the pick at a place in the list the one the keys act on, staying inside the list, and bring it in view.
function select(screen, index, reveal) {
  screen.selected = Math.max(0, Math.min(index, screen.picks.length - 1));
  place = screen.selected;
  screen.items.forEach((item, place) => item.classList.toggle("selected", place === screen.selected));
  if (reveal && screen.items.length) screen.items[screen.selected].scrollIntoView({ block: "nearest" });
}

function move(screen, index) {
  select(screen, index, true);
  screen.items[screen.selected]?.querySelector("h2 a").focus({ preventScroll: true });
}

// Go to the Job screen of a pick.
function details(pick) {
  if (pick) location.hash = `#/jobs/${pick.id}`;
}

// Show the job on its site in your own browser, to read it and apply there.
async function open(pick) {
  if (!pick || pick.url === "#") return;
  await post("/api/open", { url: pick.url });
  toast(`Opened #${pick.number} in your browser`);
}

// Give a pick a status, show the picks as they are now and go on to the next one.
async function mark(screen, index, status) {
  const pick = screen.picks[index];
  if (!pick || pick.status === status) return;
  const result = await setStatus(pick, status, `#${pick.number}`, { undoable: true });
  if (!result) return;
  screen.selected = screen.newOnly ? index : index + 1;
  await load(screen, true);
  const [, , said] = MARKS.find(([name]) => name === status);
  const undo = result.event_id && (() => queue(screen, () => restore(screen, pick.id, result.event_id)));
  toast(`#${pick.number} ${said}`, { undo });
}

// Give a pick back the status it had before it was marked, after a slip of the hand.
async function restore(screen, id, event) {
  try {
    await post(`/api/jobs/${id}/undo`, { event_id: event });
  } finally {
    window.dispatchEvent(new Event("marked"));
    if (screen.root.isConnected) await load(screen);
  }
}

// The score as a number inside a ring that goes as far round as the score, full at 1.
function score(value) {
  return h("div", { class: "score", title: "Match score", role: "img", "aria-label": `Match score ${value.toFixed(2)}` },
    enso(value, { size: 52 }), h("strong", {}, value.toFixed(2)));
}
