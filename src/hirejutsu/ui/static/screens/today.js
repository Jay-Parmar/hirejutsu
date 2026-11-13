// Today: the day's picks and what you do with each.
import { get, post } from "../api.js";
import { ask, badge, button, fill, h, linkify, toast } from "../parts.js";

// The status each button gives a pick, the name of the button and what the toast then says about the pick.
const MARKS = [
  ["applied", "Applied", "marked as applied"],
  ["skipped", "Skip", "skipped"],
  ["saved", "Later", "saved for later"],
];

export async function show(root) {
  await load(root);
}

// Get the day's picks and show them.
async function load(root) {
  const data = await get("/api/today");
  const count = data.picks.length === 1 ? "1 pick" : `${data.picks.length} picks`;
  fill(
    root,
    h("div", { class: "head" }, h("h1", {}, "Today"), h("p", { class: "sub" }, h("span", {}, data.date), h("span", {}, count))),
    h("ol", { class: "picks" }, data.picks.map((pick) => pickItem(root, pick))),
  );
}

function pickItem(root, pick) {
  const marked = pick.status !== "new";
  return h(
    "li",
    { class: marked ? "pick marked" : "pick" },
    h("span", { class: "number" }, pick.number),
    h("div", {}, h("h2", {}, pick.title), facts(pick), reasons(pick), actions(root, pick)),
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

function actions(root, pick) {
  return h(
    "div",
    { class: "actions" },
    // A job whose link is not a web link has "#" for it and nothing to open.
    button("Open", () => open(pick), { kind: "primary", disabled: pick.url === "#" }),
    MARKS.map(([status, name]) => button(name, () => mark(root, pick, status), { pressed: pick.status === status })),
  );
}

// Show the job on its site in your own browser, to read it and apply there.
async function open(pick) {
  await post("/api/open", { url: pick.url });
  toast(`Opened #${pick.number} in your browser`);
}

// Give a pick a status, then show the picks as they are now. A skip first asks why, which you may leave empty.
async function mark(root, pick, status) {
  if (pick.status === status) return;
  const change = { status };
  if (status === "skipped") {
    const title = `Skip #${pick.number}?`;
    change.reason = await ask({ title, text: `${pick.title} at ${pick.company}`, field: "Reason (optional)", confirm: "Skip" });
    if (change.reason === null) return;
  }
  await post(`/api/jobs/${pick.id}/status`, change);
  await load(root);
  const [, , said] = MARKS.find(([name]) => name === status);
  toast(`#${pick.number} ${said}`, { undo: () => restore(root, pick) });
}

// Give a pick back the status it had before it was marked, after a slip of the hand.
async function restore(root, pick) {
  await post(`/api/jobs/${pick.id}/status`, { status: pick.status });
  await load(root);
}

// The score as a number and as a bar that is full at 1.
function score(value) {
  const bar = h("span", {});
  bar.style.width = `${Math.round(value * 100)}%`;
  return h("div", { class: "score" }, h("strong", {}, value.toFixed(2)), h("span", { class: "meter" }, bar));
}
