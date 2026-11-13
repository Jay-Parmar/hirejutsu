// Insights: what works, as hirejutsu stats shows it.
import { get } from "../api.js";
import { badge, card, fill, h, head, table } from "../parts.js";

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

export async function show(root) {
  const data = await get("/api/stats");
  fill(
    root,
    head("Insights", data.applied === 1 ? "1 application" : `${data.applied} applications`),
    h(
      "div",
      { class: "columns" },
      applications(data),
      card("Jobs by status", table(STATUSES, data.statuses)),
      data.answers.length > 0 && answers(data),
      weeks(data),
      data.skips.length > 0 && skips(data),
    ),
  );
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
  const about = "An answer is an interview, offer or rejection. Fewer than 5 applications are too few to tell.";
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

// How many jobs you applied to each week of the last eight, with a bar against the busiest week.
function weeks(data) {
  const most = Math.max(1, ...data.weeks.map((week) => week.applied));
  const columns = [
    ["Week of", (week) => week.week, "short"],
    ["Applied", (week) => week.applied, "number"],
    ["", (week) => bar(week.applied / most)],
  ];
  return card("Applications per week", table(columns, data.weeks));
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
