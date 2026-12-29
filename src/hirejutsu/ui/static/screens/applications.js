// Prepare today's picks and follow each form until it is yours to review.
import { get, post } from "../api.js";
import { setStatus } from "../mark.js";
import { button, card, empty, fill, h, head, toast } from "../parts.js";
import { follow, start } from "../tasks.js";
import { progress } from "./run.js";

const PATH = "/api/applications";
const PORTALS = { lever: "Lever", greenhouse: "Greenhouse" };
const STATES = {
  unsupported: "Unsupported",
  unprepared: "Not prepared",
  prepared: "Prepared",
  filling: "Filling",
  needs_input: "Needs input",
  needs_user: "Needs your attention",
  blocked: "Blocked",
  ready_for_review: "Ready for review",
};

export async function show(root) {
  const { items } = await get(PATH);
  const screen = { root, items, task: null, pending: false, request: 0 };
  const refresh = () => load(screen);
  window.addEventListener("focus", refresh);
  const stop = follow((task, ended) => {
    screen.task = task;
    render(screen);
    // The form can be ready for review while the task waits for you to close its window.
    if ((task?.running || ended) && task?.name === "Fill application") refresh();
  });
  return () => {
    stop();
    window.removeEventListener("focus", refresh);
  };
}

async function load(screen) {
  const request = ++screen.request;
  const data = await get(PATH);
  if (request !== screen.request) return;
  screen.items = data.items;
  render(screen);
}

async function prepareToday() {
  const { prepared, issues } = await post(`${PATH}/prepare`);
  const count = prepared === 1 ? "1 application" : `${prepared} applications`;
  const help = issues ? ` ${issues} failed. Choose Prepare on each to see why.` : "";
  toast(`Prepared ${count}.${help}`);
}

function render(screen) {
  const { items, task } = screen;
  const prepare = items.some((item) => item.status === "unprepared");
  const all = prepare && action(screen, "Prepare today's picks", prepareToday, { kind: "primary" });
  fill(
    screen.root,
    head("Applications", "Review and submit each form yourself in the browser."),
    task?.running && task.name === "Fill application" && progress(task),
    all && h("div", { class: "actions" }, all),
    h("div", { class: "applications" },
      items.map((item) => application(screen, item)),
      !items.length && empty("No open applications", "New picks will appear here after a run."),
    ),
  );
}

function application(screen, item) {
  const title = h("a", { href: `#/jobs/${item.id}` }, `${item.title} at ${item.company}`);
  const state = [PORTALS[item.portal], STATES[item.status]].filter(Boolean).join(" · ");
  const questions = item.questions.map((question) => h("li", {}, question.label || question.id || question.kind));
  const filled = item.filled === 1 ? "1 field filled" : `${item.filled} fields filled`;
  const ready = item.status === "ready_for_review";
  const actions = controls(screen, item);
  return card(
    title,
    h("p", {}, h("strong", {}, state), item.filled > 0 && ` · ${filled}`),
    !ready && item.reason && h("p", {}, item.reason),
    item.status === "unsupported" && h("p", {}, "Open the job to see how to apply."),
    item.resume && h("p", { class: "about" }, "Resume: ", item.resume),
    item.cover_letter && h("p", { class: "about" }, "Cover letter: ", item.cover_letter),
    questions.length > 0 && [h("h3", {}, "Questions for you"), h("ul", {}, questions)],
    ready && h("p", {}, item.running ? "Check the form in the browser and close it when done."
      : "Mark applied only if you submitted the form."),
    actions.length > 0 && h("div", { class: "actions" }, actions),
  );
}

function controls(screen, item) {
  if (item.status === "unsupported") return [];
  const path = `${PATH}/${item.id}`;
  const prepare = () => post(`${path}/prepare`);
  if (item.status === "unprepared") return [action(screen, "Prepare", prepare)];
  // A saved running flag can outlive the browser. Only a live task should stop another attempt.
  if (screen.task?.running && screen.task.job === item.id) return [];
  const label = item.status === "prepared" ? "Fill application" : "Fill again";
  const actions = [
    action(screen, label, () => start(`${path}/fill`), { icon: "fill" }),
    action(screen, "Prepare again", prepare),
  ];
  if (item.status === "ready_for_review") {
    actions.push(action(screen, "Mark applied", async () => {
      await setStatus(item, "applied", item.title);
      toast(`${item.title} marked as applied`);
    }, { icon: "check" }));
  }
  return actions;
}

function action(screen, label, run, options) {
  return button(label, async () => {
    screen.pending = true;
    render(screen);
    try {
      await run();
      await load(screen);
    } finally {
      screen.pending = false;
      render(screen);
    }
  }, { ...options, disabled: screen.pending || screen.task?.running });
}
