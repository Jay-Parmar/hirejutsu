// Prepare today's picks and follow each form until it is yours to review.
import { get, post } from "../api.js";
import { icon } from "../icons.js";
import { setStatus } from "../mark.js";
import { button, copy, empty, fill, h, head, keys, monogram, toast } from "../parts.js";
import { follow, start } from "../tasks.js";
import { progress } from "./run.js";

const PATH = "/api/applications";
const PORTALS = { lever: "Lever", greenhouse: "Greenhouse", ashby: "Ashby" };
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

const FILTERS = [
  ["all", "All", null],
  ["prepare", "To prepare", ["unprepared"]],
  ["fill", "To fill", ["prepared", "filling"]],
  ["attention", "Needs attention", ["needs_input", "needs_user", "blocked"]],
  ["review", "To review", ["ready_for_review"]],
  ["manual", "Manual", ["unsupported"]],
];

export async function show(root, { query }) {
  const { items } = await get(PATH);
  const search = h("input", { type: "search", "aria-label": "Search applications",
    placeholder: "Job, company, portal or #ID", value: query.get("q") || "" });
  const stage = FILTERS.find(([key]) => key === query.get("stage"))?.[0] || "all";
  const screen = { items, stage, search, task: null, pending: false, request: 0,
    bulk: h("div"), progress: h("div"), list: h("div", { class: "applications" }) };
  screen.filters = FILTERS.map(([key, label, states]) => {
    const count = h("span");
    const control = button([label, count], () => filter(screen, key));
    return { key, states, count, control };
  });
  search.addEventListener("input", () => filter(screen, screen.stage));
  fill(root,
    h("div", { class: "inbox-head" },
      head("Applications", "Review and submit each form yourself in the browser."), screen.bulk),
    h("div", { class: "inbox-tools" },
      h("div", { role: "group", "aria-label": "Application stage" }, screen.filters.map((item) => item.control)),
      h("div", { class: "inbox-search" }, icon("search"), search)),
    screen.progress, screen.list,
  );
  const refresh = () => load(screen);
  window.addEventListener("focus", refresh);
  const stopKeys = keys({ "/": () => search.focus() });
  const stop = follow((task, ended) => {
    screen.task = task;
    render(screen);
    // The form can be ready for review while the task waits for you to close its window.
    if ((task?.running || ended) && task?.name === "Fill application") refresh();
  });
  return () => {
    stop();
    stopKeys();
    window.removeEventListener("focus", refresh);
  };
}

function filter(screen, stage) {
  screen.stage = stage;
  const query = new URLSearchParams();
  if (stage !== "all") query.set("stage", stage);
  if (screen.search.value.trim()) query.set("q", screen.search.value.trim());
  history.replaceState(null, "", query.size ? `#/applications?${query}` : "#/applications");
  render(screen);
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
  const { items, task, search, stage } = screen;
  const term = search.value.trim().toLowerCase();
  const byId = /^#\d+$/.test(term);
  const matches = items.filter((item) => byId ? item.id === Number(term.slice(1))
    : [item.company, item.title, item.portal].some((text) => text.toLowerCase().includes(term)));
  let visible = matches;
  for (const { key, states, count, control } of screen.filters) {
    const group = states ? matches.filter((item) => states.includes(item.status)) : matches;
    control.setAttribute("aria-pressed", String(key === stage));
    count.textContent = group.length;
    if (key === stage) visible = group;
  }
  const prepare = !term && visible.some((item) => item.status === "unprepared");
  const clear = () => {
    search.value = "";
    filter(screen, "all");
    search.focus();
  };
  fill(screen.bulk, byId && visible.length > 0 && button("Show all applications", clear),
    prepare && action(screen, "Prepare today's picks", prepareToday, { kind: "primary", icon: "fill" }));
  fill(screen.progress, task?.running && task.name === "Fill application" && progress(task));
  if (visible.length) {
    fill(screen.list, visible.map((item) => application(screen, item)));
  } else if (term || stage !== "all") {
    fill(screen.list, empty("No applications match", button("Clear filters", clear)));
  } else {
    fill(screen.list, empty("No open applications", "New picks will appear here after a run."));
  }
}

function application(screen, item) {
  const title = h("a", { href: `#/jobs/${item.id}` }, item.title);
  const state = h("span", { class: `badge ${item.status}` }, STATES[item.status]);
  const questions = item.questions.map((question) => h("li", {}, question.label || question.id || question.kind));
  const filled = item.filled === 1 ? "1 field filled" : `${item.filled} fields filled`;
  const facts = [item.company, PORTALS[item.portal], item.filled > 0 && filled].filter(Boolean);
  const ready = item.status === "ready_for_review";
  const actions = controls(screen, item);
  const note = ready ? (item.running ? "Check the form in the browser and close it when done."
    : "Mark applied only if you submitted the form.") : item.reason;
  const brief = () => copy(JSON.stringify({ job_id: item.id, title: item.title, company: item.company,
    questions: item.questions.map(({ id, kind, label }) => ({ id, kind, label })) }));
  return h("section", { class: "card" },
    monogram(item.company),
    h("div", { class: "application-info" },
      h("div", { class: "application-title" }, h("h2", {}, title), state),
      h("p", { class: "about" }, facts.join(" · ")),
      item.status === "unsupported" && h("p", {}, "Open the job to see how to apply."),
      (item.resume || item.cover_letter) && h("div", { class: "attachments" },
        item.resume && h("span", {}, icon("fill"), "Resume", h("strong", {}, item.resume)),
        item.cover_letter && h("span", {}, icon("tailor"), "Cover letter", h("strong", {}, item.cover_letter))),
      note && h("p", { class: "review-note" }, note),
      questions.length > 0 && h("div", { class: "questions" },
        h("div", {}, h("h3", {}, "Questions for you"), button("Copy questions", brief)),
        h("ul", {}, questions)),
    ),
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
    action(screen, label, () => start(`${path}/fill`), { icon: "fill", kind: "primary" }),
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
