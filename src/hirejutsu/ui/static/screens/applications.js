// Prepare today's picks and follow each form until it is yours to review.
import { get, post } from "../api.js";
import { icon } from "../icons.js";
import { button, copy, empty, fill, h, head, keys, monogram, outside, toast } from "../parts.js";
import { follow, start } from "../tasks.js";
import { recordButton } from "./record.js";
import { progress } from "./run.js";
import { fillWorkday, fillWorkdayLink, guidance } from "./workday.js";
import { reviewAnswers } from "./writing.js";

const PATH = "/api/applications";
const PORTALS = { lever: "Lever", greenhouse: "Greenhouse", ashby: "Ashby", workday: "Workday" };
const STATES = {
  unsupported: "Unsupported",
  assisted: "Assisted fill",
  unprepared: "Not prepared",
  prepared: "Prepared",
  filling: "Filling",
  needs_input: "Needs input",
  needs_user: "Needs your attention",
  blocked: "Blocked",
  ready_for_review: "Ready for review",
};

const FILTERS = [
  ["all", "All"],
  ["prepare", "To prepare"],
  ["fill", "To fill"],
  ["attention", "Needs attention"],
  ["review", "To review"],
  ["manual", "Manual"],
];

export async function show(root, { query }) {
  const search = h("input", { type: "search", "aria-label": "Search applications", maxlength: 256,
    placeholder: "Job, location, company, portal or #ID", value: (query.get("q") || "").slice(0, 256) });
  const stage = FILTERS.find(([key]) => key === query.get("stage"))?.[0] || "all";
  const page = Number(query.get("page"));
  const screen = { root, stage, search, task: null, pending: false, request: 0, cards: new Map(),
    page: Number.isInteger(page) && page >= 1 && page <= 999999 ? page : 1,
    top: h("div"), bottom: h("div"), total: h("span", { "aria-live": "polite" }),
    bulk: h("div", { class: "today-tools" }), progress: h("div"), list: h("div", { class: "applications" }) };
  screen.filters = FILTERS.map(([key, label]) => {
    const count = h("span");
    const control = button([label, count], () => filter(screen, key));
    return { key, count, control };
  });
  search.addEventListener("input", () => filter(screen, screen.stage, true));
  fill(root,
    h("div", { class: "inbox-head" },
      head("Applications", screen.total, "Review and submit each form yourself in the browser."),
      h("div", { class: "today-tools" }, recordButton(root), screen.bulk)),
    h("div", { class: "inbox-tools" },
      h("div", { role: "group", "aria-label": "Application stage" }, screen.filters.map((item) => item.control)),
      h("div", { class: "inbox-search" }, icon("search"), search)),
    screen.progress, screen.top, screen.list, screen.bottom,
  );
  await load(screen);
  if (!root.isConnected) return;
  const refresh = () => load(screen);
  window.addEventListener("focus", refresh);
  const stopKeys = keys({ "/": () => search.focus() });
  const stop = follow((task) => {
    screen.task = task;
    if (screen.data) render(screen);
    // A fill can report its result before the user closes the window.
    if (task?.running && task.name === "Fill application") refresh();
  });
  return () => {
    clearTimeout(screen.timer);
    screen.request += 1;
    stop();
    stopKeys();
    window.removeEventListener("focus", refresh);
  };
}

function params({ stage, search, page }) {
  const query = new URLSearchParams();
  if (stage !== "all") query.set("stage", stage);
  if (search.value.trim()) query.set("q", search.value.trim());
  if (page > 1) query.set("page", page);
  return query.size ? `?${query}` : "";
}

function filter(screen, stage, typing = false) {
  screen.stage = stage;
  screen.page = 1;
  screen.request += 1;
  clearTimeout(screen.timer);
  history.replaceState(null, "", `#/applications${params(screen)}`);
  if (typing) screen.timer = setTimeout(() => load(screen), 150);
  else load(screen);
}

async function load(screen) {
  clearTimeout(screen.timer);
  const request = ++screen.request;
  const data = await get(PATH + params(screen));
  if (request !== screen.request || !screen.root.isConnected) return;
  screen.data = data;
  screen.page = data.page;
  history.replaceState(null, "", `#/applications${params(screen)}`);
  render(screen);
}

async function prepareToday() {
  const { prepared, issues } = await post(`${PATH}/prepare`);
  const count = prepared === 1 ? "1 application" : `${prepared} applications`;
  const help = issues ? ` ${issues} failed. Choose Prepare on each to see why.` : "";
  toast(`Prepared ${count}.${help}`);
}

function render(screen) {
  const { data: { items, counts, page, pages }, task, search, stage } = screen;
  const term = search.value.trim();
  const byId = /^#\d+$/.test(term);
  for (const { key, count, control } of screen.filters) {
    control.setAttribute("aria-pressed", String(key === stage));
    count.textContent = counts[key];
  }
  screen.total.textContent = counts[stage] === 1 ? "1 application" : `${counts[stage]} applications`;
  const prepare = !term && counts.prepare > 0 && ["all", "prepare"].includes(stage);
  const clear = () => {
    search.value = "";
    filter(screen, "all");
    search.focus();
  };
  fill(screen.bulk, byId && items.length > 0 && button("Show all applications", clear),
    action(screen, "Fill from Workday link", fillWorkdayLink, { icon: "fill" }),
    prepare && action(screen, "Prepare today's picks", prepareToday, { kind: "primary", icon: "fill" }));
  fill(screen.progress, task?.running && task.name === "Fill application" && progress(task));
  const go = (number) => { location.hash = `#/applications${params({ ...screen, page: number })}`; };
  const pager = () => h("div", { class: "job-pager" },
    button("Previous", () => go(page - 1), { disabled: page === 1 }),
    h("span", {}, `Page ${page} of ${pages}`),
    button("Next", () => go(page + 1), { disabled: page === pages }));
  fill(screen.top, pages > 1 && pager());
  fill(screen.bottom, pages > 1 && items.length > 8 && pager());
  if (items.length) {
    renderCards(screen, items);
  } else {
    screen.cards.clear();
    fill(screen.list, term || stage !== "all" ? empty("No applications match", button("Clear filters", clear))
      : empty("No open applications", "New picks will appear here after a run."));
  }
  for (const control of screen.root.querySelectorAll("[data-inbox-action]")) {
    control.disabled = screen.pending || Boolean(screen.task?.running);
  }
}

// Keep unchanged cards in place so an open review or keyboard focus survives a refresh.
function renderCards(screen, items) {
  const visible = new Map();
  if (!screen.cards.size) fill(screen.list);
  const ids = new Set(items.map((item) => item.id));
  for (const [id, card] of screen.cards) {
    if (!ids.has(id)) card.node.remove();
  }
  for (const [index, item] of items.entries()) {
    const old = screen.cards.get(item.id);
    const active = screen.task?.running && screen.task.job === item.id;
    const key = JSON.stringify([item, Boolean(active)]);
    const node = old?.key === key ? old.node : application(screen, item);
    if (old && old.node !== node) old.node.replaceWith(node);
    const current = screen.list.children[index];
    if (current !== node) screen.list.insertBefore(node, current || null);
    visible.set(item.id, { key, node });
  }
  screen.cards = visible;
}

function application(screen, item) {
  const title = h("a", { href: `#/jobs/${item.id}` }, item.title);
  const state = h("span", { class: `badge ${item.status}` }, STATES[item.status]);
  const kinds = { consent: "Consent", browser: "In browser", writing: "Writing", profile: "Check details",
    decision: "Your decision" };
  const questions = item.questions.map((question, index) => {
    const kind = kinds[item.question_types?.[index]];
    return h("li", {}, kind && h("strong", {}, kind + " · "), question.label || question.id || question.kind);
  });
  const filled = item.filled === 1 ? "1 field filled" : `${item.filled} fields filled`;
  const facts = [item.company, item.location, PORTALS[item.portal], item.filled > 0 && filled, `#${item.id}`]
    .filter(Boolean);
  const ready = item.status === "ready_for_review";
  const actions = controls(screen, item);
  const note = ready ? (item.running ? "Check the form in the browser and close it when done."
    : "Mark applied only if you submitted the form.") : item.reason;
  const brief = () => copy(JSON.stringify({ job_id: item.id, title: item.title, company: item.company,
    questions: item.questions }));
  return h("section", { class: "card" },
    monogram(item.company),
    h("div", { class: "application-info" },
      h("div", { class: "application-title" }, h("h2", {}, title), state),
      h("p", { class: "about" }, facts.join(" · ")),
      item.changed.length > 0 && planChanges(item),
      item.status === "unsupported" && h("p", {}, "Open the job to see how to apply."),
      item.status === "assisted" && h("p", { class: "review-note" }, guidance),
      (item.resume || item.cover_letter) && h("div", { class: "attachments" },
        item.resume && h("span", {}, icon("fill"), "Resume", h("strong", {}, item.resume)),
        item.cover_letter && h("span", {}, icon("tailor"), "Cover letter", h("strong", {}, item.cover_letter))),
      note && h("p", { class: "review-note" }, note),
      item.destination && review(item),
      questions.length > 0 && h("div", { class: "questions" },
        h("div", {}, h("h3", {}, "Questions for you"),
          h("div", { class: "question-tools" },
            button("Review answers", () => reviewAnswers(item), { icon: "tailor" }),
            button("Copy questions", brief))),
        h("ul", {}, questions)),
    ),
    actions.length > 0 && h("div", { class: "actions" }, actions),
  );
}

function planChanges(item) {
  const names = { title: "Job title", company: "Company", location: "Location", description: "Requirements and description" };
  const side = (label, text) => h("div", {}, h("dt", {}, label), h("dd", {}, text || "Not listed"));
  const changes = item.posting_changes.map(({ field, before, after }) =>
    h("div", { class: "posting-change" },
      h("h3", {}, names[field]),
      h("dl", {}, side("Before", before), side("Now", after))));
  return h("div", { class: "plan-change" },
    h("strong", {}, `Changed since preparation: ${item.changed.join(", ")}`),
    changes,
    item.changed.includes("posting") && !changes.length && h("p", {}, "No matching excerpt was saved for this change."),
    h("p", {}, h("a", { href: `#/jobs/${item.id}` }, "Check the full posting"), " before preparing again."));
}

function review(item) {
  return h("details", { class: "plan-facts" },
    h("summary", {}, "Check application details"),
    h("dl", { class: "details" },
      h("dt", {}, "Destination"), h("dd", {}, outside(item.destination, item.destination)),
      item.plan_revision && [h("dt", {}, "Your details"), h("dd", {},
        item.changed.includes("applicant") ? "Changed or unavailable" : "Match the prepared profile")],
      (item.answer_sources || []).map((answer) => [
        h("dt", {}, answer.confirmed_on ? "Confirmed " + answer.confirmed_on : "From profile"),
        h("dd", {}, answer.label),
      ]),
      item.score != null && [h("dt", {}, "Pick score"), h("dd", {}, item.score.toFixed(2))],
      item.seen && [h("dt", {}, "Last seen"), h("dd", {}, item.seen)]));
}

function controls(screen, item) {
  if (item.status === "unsupported") return [];
  const path = `${PATH}/${item.id}`;
  const prepare = () => post(`${path}/prepare`);
  if (item.status === "unprepared") return [action(screen, "Prepare", prepare, { kind: "primary" })];
  // A saved running flag can outlive the browser. Only a live task should stop another attempt.
  if (screen.task?.running && screen.task.job === item.id) return [];
  if (item.status === "assisted") {
    return [action(screen, "Fill Workday form", () => fillWorkday(item), { icon: "fill", kind: "primary" })];
  }
  if (item.changed.length) {
    return item.destination ? [action(screen, "Prepare again", prepare, { kind: "primary" })] : [];
  }
  const label = item.status === "prepared" ? "Fill application" : "Fill again";
  const ready = item.status === "ready_for_review" && !item.running;
  const again = action(screen, label, () => start(`${path}/fill`), { icon: "fill", kind: ready ? null : "primary" });
  const actions = [again, action(screen, "Prepare again", prepare)];
  if (ready || (item.status === "needs_input" && !item.running)) {
    const confirm = action(screen, ready ? "Mark applied" : "I submitted this application",
      () => recordSubmission(item), { icon: "check", kind: ready ? "primary" : null });
    if (ready) actions.unshift(confirm);
    else actions.push(confirm);
  }
  return actions;
}

async function recordSubmission(item) {
  const documents = [item.resume, item.cover_letter].filter(Boolean);
  const files = h("input", { type: "checkbox" });
  const heading = "Did you submit this application?";
  const dialog = h("dialog", { class: "record-submission", "aria-label": heading },
    h("h2", {}, heading),
    h("p", {}, h("strong", {}, item.title), " at ", item.company),
    h("p", {}, "This only updates your records. Leave the box clear if you changed any attachments."),
    documents.length > 0 && h("label", {}, files, h("span", {}, "I sent these exact files",
      h("strong", {}, documents.join(", ")))),
    h("div", { class: "buttons" },
      button("Continue later", () => dialog.close()),
      button("Record submission", () => dialog.close("submitted"), { kind: "primary" })));
  document.body.append(dialog);
  dialog.showModal();
  await new Promise((resolve) => dialog.addEventListener("close", resolve, { once: true }));
  dialog.remove();
  if (dialog.returnValue !== "submitted") return;
  const body = { status: "applied" };
  if (files.checked) body.confirm_plan = item.plan_revision;
  await post(`/api/jobs/${item.id}/status`, body);
  window.dispatchEvent(new Event("marked"));
  toast(`${item.title} marked as applied`);
}

function action(screen, label, run, options) {
  const control = button(label, async () => {
    if (screen.pending) return;
    screen.pending = true;
    render(screen);
    try {
      await run();
      await load(screen);
    } finally {
      screen.pending = false;
      render(screen);
    }
  }, options);
  control.dataset.inboxAction = "";
  return control;
}
