// Follow saved jobs through interviews and decisions.
import { get } from "../api.js";
import { icon } from "../icons.js";
import { badge, button, empty, fill, h, head, keys, monogram } from "../parts.js";
import { move, STAGES } from "./pipeline-actions.js";
import { localTime, timeline } from "./timeline.js";

const BATCH = 12;

export async function show(root, { params, query }) {
  const id = params.id;
  if (id && !/^\d{1,18}$/.test(id)) {
    fill(root, empty("Choose a job", h("a", { href: "#/pipeline" }, "Back to pipeline")));
    return;
  }
  const path = id ? `/api/pipeline/${id}` : "/api/pipeline";
  const screen = { root, query, limit: {}, load, data: null };
  const render = id ? () => timeline(screen) : board(screen);
  let request = 0;
  let timer;
  async function load(focusId) {
    const pending = ++request;
    const data = await get(path);
    if (!root.isConnected || pending !== request || root.querySelector("dialog[open]")) return;
    clearTimeout(timer);
    if (data.upcoming.length) {
      const delay = new Date(data.upcoming[0].starts_at) - Date.now() + 1000;
      timer = setTimeout(() => {
        const dialog = root.querySelector("dialog[open]");
        if (dialog) dialog.addEventListener("close", () => load(), { once: true });
        else load();
      }, Math.max(1000, Math.min(delay, 2147483647)));
    }
    if (!focusId && JSON.stringify(data) === JSON.stringify(screen.data)) return;
    screen.data = data;
    render();
    if (focusId) root.querySelector(`[data-job="${focusId}"]`)?.focus();
  }
  await load();
  const refresh = () => {
    if (!root.querySelector("dialog[open]")) load();
  };
  window.addEventListener("focus", refresh);
  const stop = id ? null : keys({ "/": () => screen.search.focus() });
  return () => {
    clearTimeout(timer);
    window.removeEventListener("focus", refresh);
    stop?.();
  };
}

function board(screen) {
  const count = h("span", { role: "status" });
  const search = h("input", { type: "search", maxlength: 256, "aria-label": "Search pipeline",
    placeholder: "Role, company, location or #ID", value: (screen.query.get("q") || "").slice(0, 256) });
  screen.search = search;
  const content = h("div");
  const clear = () => {
    search.value = "";
    filter();
    search.focus();
  };
  function filter() {
    screen.query = new URLSearchParams();
    if (search.value.trim()) screen.query.set("q", search.value.trim());
    history.replaceState(null, "", `#/pipeline${suffix(screen)}`);
    screen.limit = {};
    render();
  }
  search.addEventListener("input", filter);
  fill(screen.root,
    head("Pipeline", count, h("a", { href: "#/applications" }, "Review forms")),
    h("div", { class: "pipeline-tools" },
      h("div", { class: "inbox-search" }, icon("search"), search),
      h("span", {}, "Drag a card or choose Move to change its stage."),
      button("Refresh", () => screen.load())),
    content);
  function render() {
    const term = search.value.trim().toLowerCase();
    const jobs = screen.data.jobs.filter((job) => {
      if (/^#\d+$/.test(term)) return job.id === Number(term.slice(1));
      const text = [job.company, job.title, job.location].join(" ").toLowerCase();
      return term.split(/\s+/).every((word) => text.includes(word));
    });
    count.textContent = jobs.length === 1 ? "1 job" : `${jobs.length} jobs`;
    if (!jobs.length) {
      fill(content, term ? empty("No jobs match", button("Clear search", clear))
        : empty("Your board is empty", "Save a role or record an application to start tracking it.",
          h("a", { href: "#/jobs?scope=all" }, "Browse jobs")));
      return;
    }
    const ids = new Set(jobs.map((job) => job.id));
    const upcoming = screen.data.upcoming.filter((round) => ids.has(round.job_id));
    const grid = h("div", { class: "pipeline-board", role: "region", "aria-label": "Job stages" });
    for (const [stage, title] of Object.entries(STAGES)) {
      grid.append(lane(screen, stage, title, jobs.filter((job) => job.status === stage)));
    }
    fill(content, upcoming.length > 0 && agenda(screen, upcoming), grid);
  }
  return render;
}

function suffix(screen) {
  return screen.query.size ? `?${screen.query}` : "";
}

function agenda(screen, upcoming) {
  const items = upcoming.map((round) => h("li", {},
    localTime(round.starts_at),
    h("a", { href: `#/pipeline/${round.job_id}${suffix(screen)}` }, round.round, " · ", round.company),
    h("span", {}, round.title)));
  return h("section", { class: "pipeline-agenda" },
    h("h2", {}, icon("schedule"), "Upcoming rounds"),
    h("ul", {}, items.slice(0, 3)),
    items.length > 3 && h("details", {}, h("summary", {}, `Show ${items.length - 3} more`), h("ul", {}, items.slice(3))));
}

function lane(screen, stage, title, jobs) {
  const heading = h("h2", { id: `stage-${stage}` }, title, h("span", {}, jobs.length));
  const section = h("section", { class: `pipeline-stage ${stage}`, "aria-labelledby": heading.id }, heading);
  const allowed = () => screen.drag?.moves.includes(stage);
  section.addEventListener("dragover", (event) => {
    if (!allowed()) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    section.classList.add("dropping");
  });
  section.addEventListener("dragleave", (event) => {
    if (!section.contains(event.relatedTarget)) section.classList.remove("dropping");
  });
  section.addEventListener("drop", (event) => {
    event.preventDefault();
    if (allowed()) move(screen, screen.drag, stage);
    clearDrag(screen);
  });

  const more = button("Show more", () => append(true));
  more.setAttribute("aria-label", `Show more in ${title}`);
  const list = h("div", { class: "pipeline-cards" });
  section.append(list);
  if (!jobs.length) list.append(h("p", {}, "No jobs"));
  function append(next) {
    const start = list.childElementCount;
    const limit = next ? start + BATCH : screen.limit[stage] || BATCH;
    screen.limit[stage] = limit;
    for (const job of jobs.slice(start, limit)) list.append(tile(screen, job));
    if (limit < jobs.length) section.append(more);
    else more.remove();
    if (next) list.children[start].querySelector("a").focus();
  }
  append(false);
  return section;
}

function clearDrag(screen) {
  screen.drag = null;
  for (const node of screen.root.querySelectorAll(".dropping, .dragging, .can-drop")) {
    node.classList.remove("dropping", "dragging", "can-drop");
  }
}

function tile(screen, job) {
  const movable = job.moves.length > 0;
  const link = h("a", { href: `#/pipeline/${job.id}${suffix(screen)}`, draggable: "false", "data-job": job.id }, job.title);
  const action = button("Move", () => move(screen, job), { icon: "arrow" });
  action.setAttribute("aria-label", `Move ${job.title} at ${job.company}`);
  const start = new Date(job.since);
  const node = h("article", { class: "pipeline-tile", draggable: movable ? "true" : "false" },
    h("div", { class: "pipeline-company" }, monogram(job.company), job.company),
    h("h3", {}, link), job.location && h("p", {}, job.location),
    job.closed && badge("Closed"),
    job.blocked && h("p", {}, job.blocked),
    h("footer", {},
      h("time", { datetime: job.since, title: start.toLocaleString() },
        start.toLocaleDateString(undefined, { day: "numeric", month: "short" })),
      movable ? action : h("a", { href: `#/jobs/${job.id}` }, "Open job")));
  if (movable) {
    node.addEventListener("dragstart", (event) => {
      screen.drag = job;
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", String(job.id));
      node.classList.add("dragging");
      for (const stage of job.moves) screen.root.querySelector(`.pipeline-stage.${stage}`).classList.add("can-drop");
    });
    node.addEventListener("dragend", () => clearDrag(screen));
  }
  return node;
}
