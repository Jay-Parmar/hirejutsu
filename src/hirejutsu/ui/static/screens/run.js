// Run: hirejutsu run and watch from a button, and how they go. A task goes on when you leave the screen.
import { button, fill, h, head } from "../parts.js";
import { follow, start } from "../tasks.js";

// Each way to run: the name of its button, what it does, and the route and body that start it.
const RUNS = [
  ["Run now", "Fetch jobs from every source that is on, pick today's best and write the reports.", "/api/run", {}],
  ["Pick again without fetching", "Pick from the jobs already saved.", "/api/run", { fetch: false }],
  ["Check for new jobs", "Check the company career pages for new matches, as the watch does.", "/api/watch", {}],
];

export async function show(root) {
  const buttons = RUNS.map(([name, , path, body], index) => {
    return button(name, () => start(path, body), { kind: index === 0 ? "primary" : null });
  });
  const ways = RUNS.map(([, does], index) => h("li", {}, buttons[index], h("p", {}, does)));
  const shown = h("div", {});
  fill(root, head("Run"), h("ul", { class: "runs" }, ways), shown);
  // One task runs at a time, so the buttons wait while one does.
  return follow((task) => {
    for (const each of buttons) each.disabled = Boolean(task && task.running);
    fill(shown, task && progress(task));
  });
}

// The task: its name, when it started or ended, and each step it has said.
function progress(task) {
  const when = task.running ? `Started at ${task.started}` : `${task.error ? "Failed" : "Done"} at ${task.ended}`;
  return h(
    "section",
    { class: task.running ? "card task running" : "card task" },
    h("div", { class: "head" }, h("h2", {}, task.name), h("p", { class: "sub" }, when)),
    task.lines.length && h("ul", { class: "lines" }, task.lines.map((line) => h("li", {}, line))),
    task.error && h("p", { class: "failed" }, task.error),
  );
}
