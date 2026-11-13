// Today: the day's picks and what you do with each.
import { get, post } from "../api.js";
import { button, fill, h, linkify, toast } from "../parts.js";

export async function show(root) {
  const data = await get("/api/today");
  const count = data.picks.length === 1 ? "1 pick" : `${data.picks.length} picks`;
  fill(
    root,
    h("div", { class: "head" }, h("h1", {}, "Today"), h("p", { class: "sub" }, h("span", {}, data.date), h("span", {}, count))),
    h("ol", { class: "picks" }, data.picks.map(pickItem)),
  );
}

function pickItem(pick) {
  return h(
    "li",
    { class: "pick" },
    h("span", { class: "number" }, pick.number),
    h("div", {}, h("h2", {}, pick.title), facts(pick), reasons(pick), actions(pick)),
    score(pick.score),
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

function actions(pick) {
  // A job whose link is not a web link has "#" for it and nothing to open.
  return h("div", { class: "actions" }, button("Open", () => open(pick), { kind: "primary", disabled: pick.url === "#" }));
}

// Show the job on its site in your own browser, to read it and apply there.
async function open(pick) {
  await post("/api/open", { url: pick.url });
  toast(`Opened #${pick.number} in your browser`);
}

// The score as a number and as a bar that is full at 1.
function score(value) {
  const bar = h("span", {});
  bar.style.width = `${Math.round(value * 100)}%`;
  return h("div", { class: "score" }, h("strong", {}, value.toFixed(2)), h("span", { class: "meter" }, bar));
}
