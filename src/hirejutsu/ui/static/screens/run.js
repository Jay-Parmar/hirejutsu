// Run: hirejutsu run and watch from a button, and how they go. A task goes on when you leave the screen.
import { get } from "../api.js";
import { button, card, fill, h, head, table } from "../parts.js";
import { follow, start } from "../tasks.js";

// Each way to run: the name of its button, what it does, and the route and body that start it.
const RUNS = [
  ["Run now", "Fetch jobs from every source that is on, pick today's best and write the reports.", "/api/run", {}],
  ["Pick again without fetching", "Pick from the jobs already saved.", "/api/run", { fetch: false }],
  ["Check for new jobs", "Check the company career pages for new matches, as the watch does.", "/api/watch", {}],
];
const PICKS = [
  ["#", (pick) => pick.number, "number"],
  ["Job", (pick) => h("a", { href: `#/jobs/${pick.id}` }, pick.title)],
  ["Company", (pick) => pick.company],
  ["Location", (pick) => pick.place],
  ["Score", (pick) => pick.score.toFixed(2), "number"],
];
const SOURCES = [
  ["Source", (row) => row.source, "short"],
  ["Found", (row) => row.found, "number"],
  ["New", (row) => row.new, "number"],
  ["Seconds", (row) => row.seconds, "number"],
  ["Note", (row) => row.problem],
];
// What a run came to has each of these. A task of another screen, like Find recruiters on People, has its summary
// and maybe a few of them.
const NOTHING = { picks: [], sources: null, paused: [], closed: 0, taken_down: [], companies: [], files: [], sent: [] };

export async function show(root) {
  const data = await get("/api/run");
  // New picks go to the notify channels that are on, unless you say not to.
  const send = h("input", { type: "checkbox", checked: true });
  const buttons = RUNS.map(([name, , path, body], index) => {
    const run = () => start(path, { ...body, notify: send.checked });
    return button(name, run, { kind: index === 0 ? "primary" : null });
  });
  const ways = RUNS.map(([, does], index) => h("li", {}, buttons[index], h("p", {}, does)));
  if (data.channels.length > 0) {
    ways.push(h("li", { class: "send" }, h("label", {}, send, `Send new picks to ${listed(data.channels)}`)));
  }
  const shown = h("div", {});
  fill(root, head("Run"), h("ul", { class: "runs" }, ways), shown);
  // One task runs at a time, so the buttons wait while one does.
  return follow((task) => {
    for (const each of buttons) each.disabled = Boolean(task && task.running);
    fill(shown, task && progress(task), task && task.result && outcome({ ...NOTHING, ...task.result }));
  });
}

// The task: its name, when it started or ended, each step it has said and what it came to.
export function progress(task) {
  const when = task.running ? `Started at ${task.started}` : `${task.error ? "Failed" : "Done"} at ${task.ended}`;
  const steps = task.lines.length > 0 && h("ul", { class: "lines" }, task.lines.map((line) => h("li", {}, line)));
  return h(
    "section",
    { class: task.running ? "card task running" : "card task" },
    h("div", { class: "head" }, h("h2", {}, task.name), h("p", { class: "sub" }, when)),
    // Once a task is done, what it came to comes first and its steps fold away.
    task.result ? [h("p", { class: "summary" }, task.result.summary), steps && folded(steps)] : steps,
    task.error && h("p", { class: "failed" }, task.error),
  );
}

function folded(steps) {
  return h("details", {}, h("summary", {}, "Steps"), steps);
}

// What a task came to: the picks it added, how each source did, and what it added, saved and sent.
function outcome(result) {
  const today = h("p", { class: "more" }, h("a", { href: "#/today" }, "See them on Today"));
  const fetched = result.sources && result.sources.length > 0;
  const sources = h("div", { class: "sources" }, table(SOURCES, result.sources || []));
  return h(
    "div",
    { class: "outcome" },
    result.picks.length > 0 && card("New picks", table(PICKS, result.picks), today),
    fetched && card("Sources", sources, ...fetchNotes(result)),
    notes(result),
  );
}

// The sites being left alone after asking to slow down, and the postings taken down since the last fetch.
function fetchNotes(result) {
  const closed = result.closed === 1 ? "1 posting was taken down." : `${result.closed} postings were taken down.`;
  const lines = [
    ...result.paused.map((site) => `Left alone after asking to slow down: ${site}`),
    result.closed > 0 && closed,
    ...result.taken_down,
  ];
  return lines.filter(Boolean).map((line) => h("p", {}, line));
}

// The companies the task added from job board picks, the reports it saved and where it sent what is new.
function notes(result) {
  const sent = result.sent.filter((each) => !each.error).map((each) => each.channel);
  const lines = [
    ...result.companies,
    ...result.files.map((file) => `Saved ${file}`),
    sent.length > 0 && `Sent to ${listed(sent)}.`,
    ...result.sent.filter((each) => each.error).map((each) => `Not sent to ${each.channel}: ${each.error}`),
  ].filter(Boolean);
  return lines.length > 0 && card("Saved and sent", ...lines.map((line) => h("p", {}, line)));
}

// Names as they are listed in a sentence, like "email, Telegram and Discord".
function listed(names) {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
}
