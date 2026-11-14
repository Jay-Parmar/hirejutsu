// Today: the day's picks and what you do with each, by button or by key.
import { get, post } from "../api.js";
import { enso } from "../icons.js";
import { setStatus } from "../mark.js";
import { badge, button, card, empty, fill, h, head, keys, linkify, toast } from "../parts.js";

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

export async function show(root) {
  // The picks, the list item of each, the place of the one the keys act on and the last thing asked for.
  const screen = { root, picks: [], items: [], selected: place, last: Promise.resolve() };
  await load(screen);
  const on = (does) => () => queue(screen, () => does(screen.selected));
  const stop = keys({
    j: on((index) => select(screen, index + 1)),
    k: on((index) => select(screen, index - 1)),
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

// Get the day's picks and show them under what to do today.
async function load(screen) {
  const data = await get("/api/today");
  screen.picks = data.picks;
  screen.items = data.picks.map((pick, index) => pickItem(screen, pick, index));
  const count = data.picks.length === 1 ? "1 pick" : `${data.picks.length} picks`;
  const full = h("p", { class: "more" }, h("a", { href: "#/followups" }, "See the full list on Follow-ups"));
  fill(
    screen.root,
    head("Today", data.date, count),
    data.todo.length > 0 && card("To do", h("ul", {}, data.todo.map((line) => h("li", {}, line))), full),
    data.picks.length ? h("ol", { class: "picks" }, screen.items) : noPicks(),
    data.picks.length > 0 && keysLine(),
  );
  select(screen, screen.selected);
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

function pickItem(screen, pick, index) {
  const marked = pick.status !== "new";
  return h(
    "li",
    { class: marked ? "pick marked" : "pick", onClick: () => select(screen, index) },
    h("span", { class: "number" }, pick.number),
    score(pick.score),
    h("div", {}, title(pick), facts(pick), reasons(pick), actions(screen, pick, index)),
    h("div", { class: "aside" }, marked && badge(pick.status)),
  );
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
    pick.place && h("span", {}, pick.place),
    pick.remote && pick.place !== "Remote" && h("span", {}, "Remote"),
    pick.salary && h("span", {}, pick.salary),
    pick.posted && h("span", {}, `posted ${pick.posted}`),
    h("span", {}, `via ${pick.source}`),
  );
}

// Why the job was picked. Links in a reason, like the company's careers page, can be clicked.
function reasons(pick) {
  if (!pick.reasons.length) return null;
  return h("ul", { class: "reasons" }, pick.reasons.map((reason) => h("li", {}, linkify(reason))));
}

function actions(screen, pick, index) {
  return h(
    "div",
    { class: "actions" },
    // A job whose link is not a web link has "#" for it and nothing to open.
    button("Open", () => queue(screen, () => open(pick)),
      { kind: "primary", disabled: pick.url === "#", icon: "open" }),
    MARKS.map(([status, name, , drawing]) => {
      const pressed = pick.status === status;
      return button(name, () => queue(screen, () => mark(screen, index, status)), { pressed, icon: drawing });
    }),
  );
}

// Make the pick at a place in the list the one the keys act on, staying inside the list, and bring it in view.
function select(screen, index) {
  screen.selected = Math.max(0, Math.min(index, screen.picks.length - 1));
  place = screen.selected;
  screen.items.forEach((item, place) => item.classList.toggle("selected", place === screen.selected));
  if (screen.items.length) screen.items[screen.selected].scrollIntoView({ block: "nearest" });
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
  if (!(await setStatus(pick, status, `#${pick.number}`))) return;
  screen.selected = index + 1;
  await load(screen);
  const [, , said] = MARKS.find(([name]) => name === status);
  toast(`#${pick.number} ${said}`, { undo: () => queue(screen, () => restore(screen, pick)) });
}

// Give a pick back the status it had before it was marked, after a slip of the hand.
async function restore(screen, pick) {
  await post(`/api/jobs/${pick.id}/status`, { status: pick.status });
  window.dispatchEvent(new Event("marked"));
  await load(screen);
}

// The score as a number inside a ring that goes as far round as the score, full at 1.
function score(value) {
  return h("div", { class: "score" }, enso(value, { size: 52 }), h("strong", {}, value.toFixed(2)));
}
