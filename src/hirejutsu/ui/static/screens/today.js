// Today: the day's picks and what you do with each, by button or by key.
import { get, post } from "../api.js";
import { ask, badge, button, fill, h, keys, linkify, toast } from "../parts.js";

// The status each button gives a pick, the name of the button and what the toast then says about the pick.
const MARKS = [
  ["applied", "Applied", "marked as applied"],
  ["skipped", "Skip", "skipped"],
  ["saved", "Later", "saved for later"],
];
// The keys and what each does, as the line under the picks says it.
const KEYS = [["j", "next"], ["k", "previous"], ["a", "applied"], ["s", "skip"], ["l", "later"], ["o", "open"]];

export async function show(root) {
  // The picks, the list item of each and the place of the one the keys act on.
  const screen = { root, picks: [], items: [], selected: 0 };
  await load(screen);
  const act = (does) => () => screen.picks.length && does(screen.selected);
  return keys({
    j: act((index) => select(screen, index + 1)),
    k: act((index) => select(screen, index - 1)),
    a: act((index) => mark(screen, index, "applied")),
    s: act((index) => mark(screen, index, "skipped")),
    l: act((index) => mark(screen, index, "saved")),
    o: act((index) => open(screen.picks[index])),
  });
}

// Get the day's picks and show them.
async function load(screen) {
  const data = await get("/api/today");
  screen.picks = data.picks;
  screen.items = data.picks.map((pick, index) => pickItem(screen, pick, index));
  const count = data.picks.length === 1 ? "1 pick" : `${data.picks.length} picks`;
  fill(
    screen.root,
    h("div", { class: "head" }, h("h1", {}, "Today"), h("p", { class: "sub" }, h("span", {}, data.date), h("span", {}, count))),
    h("ol", { class: "picks" }, screen.items),
    h("p", { class: "keys" }, KEYS.map(([key, does]) => h("span", {}, h("kbd", {}, key), ` ${does}`))),
  );
  select(screen, screen.selected);
}

function pickItem(screen, pick, index) {
  const marked = pick.status !== "new";
  return h(
    "li",
    { class: marked ? "pick marked" : "pick", onClick: () => select(screen, index) },
    h("span", { class: "number" }, pick.number),
    h("div", {}, h("h2", {}, pick.title), facts(pick), reasons(pick), actions(screen, pick, index)),
    h("div", { class: "aside" }, score(pick.score), marked && badge(pick.status)),
  );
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
    button("Open", () => open(pick), { kind: "primary", disabled: pick.url === "#" }),
    MARKS.map(([status, name]) => button(name, () => mark(screen, index, status), { pressed: pick.status === status })),
  );
}

// Make the pick at a place in the list the one the keys act on, staying inside the list, and bring it in view.
function select(screen, index) {
  screen.selected = Math.max(0, Math.min(index, screen.picks.length - 1));
  screen.items.forEach((item, place) => item.classList.toggle("selected", place === screen.selected));
  if (screen.items.length) screen.items[screen.selected].scrollIntoView({ block: "nearest" });
}

// Show the job on its site in your own browser, to read it and apply there.
async function open(pick) {
  if (pick.url === "#") return;
  await post("/api/open", { url: pick.url });
  toast(`Opened #${pick.number} in your browser`);
}

// Give a pick a status, show the picks as they are now and go on to the next one. A skip first asks why,
// which you may leave empty.
async function mark(screen, index, status) {
  const pick = screen.picks[index];
  if (pick.status === status) return;
  const change = { status };
  if (status === "skipped") {
    const title = `Skip #${pick.number}?`;
    change.reason = await ask({ title, text: `${pick.title} at ${pick.company}`, field: "Reason (optional)", confirm: "Skip" });
    if (change.reason === null) return;
  }
  await post(`/api/jobs/${pick.id}/status`, change);
  screen.selected = index + 1;
  await load(screen);
  const [, , said] = MARKS.find(([name]) => name === status);
  toast(`#${pick.number} ${said}`, { undo: () => restore(screen, pick) });
}

// Give a pick back the status it had before it was marked, after a slip of the hand.
async function restore(screen, pick) {
  await post(`/api/jobs/${pick.id}/status`, { status: pick.status });
  await load(screen);
}

// The score as a number and as a bar that is full at 1.
function score(value) {
  const bar = h("span", {});
  bar.style.width = `${Math.round(value * 100)}%`;
  return h("div", { class: "score" }, h("strong", {}, value.toFixed(2)), h("span", { class: "meter" }, bar));
}
