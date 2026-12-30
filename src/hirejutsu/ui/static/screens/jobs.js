// Jobs you marked and a search across every saved posting.
import { get } from "../api.js";
import { icon } from "../icons.js";
import { badge, button, empty, fill, h, head, keys, monogram, table } from "../parts.js";
import { recordButton } from "./record.js";
import { savedFilters } from "./saved-searches.js";

const COLUMNS = [
  ["ID", (job) => job.id, "number"],
  ["Status", (job) => badge(job.status), "short"],
  ["Since", (job) => job.since, "short"],
  ["Job", (job) => h("a", { href: `#/jobs/${job.id}` }, job.title)],
  ["Company", (job) => job.company],
  ["Location", (job) => job.place],
  ["Note", (job) => job.note],
];

function params(filter, page = 1) {
  const { scope, view, fresh, through, before, after } = filter;
  const visible = view ? { scope, view, fresh, through, before, after } : filter;
  const values = new URLSearchParams(Object.entries(visible).filter(([, value]) => value));
  if (page > 1) values.set("page", page);
  return values.size ? `?${values}` : "";
}

export async function show(root, { query }) {
  const browse = query.get("scope") === "all";
  const { searches } = await get("/api/jobs/searches");
  const active = browse && searches.find((item) => String(item.id) === query.get("view"));
  if (browse && query.has("view") && !active) {
    fill(root, empty("Saved search unavailable", h("a", { href: "#/jobs?scope=all" }, "Browse all jobs")));
    return;
  }
  const filter = { scope: browse ? "all" : "", status: query.get("status") || "", q: query.get("q") || "" };
  if (active) Object.assign(filter, active.filters);
  else if (browse) {
    for (const key of ["age", "remote", "open"]) filter[key] = query.get(key) || "";
  }
  const initial = browse ? { ...filter, after: query.get("after"), before: query.get("before") } : filter;
  const fresh = active && query.get("fresh") === "1";
  if (fresh) {
    initial.since = active.seen;
    initial.through = query.get("through") || String(active.through);
  }
  const first = await get(`/api/jobs${params(initial, browse && Number(query.get("page")))}`);
  if (active) filter.view = active.id;
  if (fresh) {
    Object.assign(filter, { fresh: "1", through: initial.through });
    active.through = Math.min(active.through, Number(initial.through));
    active.new = first.total;
  }
  const all = h("option", { value: "" }, "All statuses");
  const status = h("select", { "aria-label": "Status" }, all, first.statuses.map((name) => h("option", {}, name)));
  status.value = filter.status;
  const search = h("input", { type: "search", "aria-label": "Search", value: filter.q, maxlength: 256,
    placeholder: browse ? "Title, company, place or #ID" : "Title, company or place" });
  const count = h("span", { "aria-live": "polite" });
  const list = h("div", {});
  const scope = (label, value) => button(label, () => {
    if (filter.scope === value) return;
    // Until hashchange replaces this screen, a late input could overwrite the new scope.
    tools.inert = true;
    clearTimeout(timer);
    const status = filter.status === "new" ? "" : filter.status;
    location.hash = `#/jobs${params({ scope: value, status, q: filter.q })}`;
  }, { pressed: filter.scope === value });
  const tabs = h("div", { role: "group", "aria-label": "Job list" }, scope("Tracked", ""), scope("All jobs", "all"));
  const tools = h("div", { class: "inbox-tools job-tools" }, tabs, status,
    h("div", { class: "inbox-search" }, icon("search"), search));
  if (browse) tools.append(searchFilters(filter, () => refresh()));
  const saved = savedFilters(searches, filter);
  let asked = 0;
  let timer;
  const refresh = (event) => {
    if (tools.inert || !root.isConnected) return;
    clearTimeout(timer);
    if (filter.view) {
      delete filter.view;
      delete filter.fresh;
      delete filter.through;
      saved.reset();
    }
    Object.assign(filter, { status: status.value, q: search.value.trim() });
    const wanted = params(filter);
    history.replaceState(null, "", `#/jobs${wanted}`);
    const mine = ++asked;
    const load = async () => {
      try {
        const data = await get(`/api/jobs${wanted}`);
        if (mine === asked) showJobs(data, filter, count, list);
      } catch (error) {
        if (mine === asked) {
          count.textContent = "";
          fill(list, empty("Search failed", error.message));
        }
      } finally {
        if (mine === asked) list.inert = false;
      }
    };
    list.inert = true;
    if (browse && event?.type === "input") timer = setTimeout(load, 160);
    else load();
  };
  status.addEventListener("change", refresh);
  search.addEventListener("input", refresh);
  fill(root, h("div", { class: "inbox-head" }, head("Jobs", count), recordButton(root)), tools, saved.element, list);
  showJobs(first, filter, count, list);
  const stop = keys({ "/": () => search.focus() });
  return () => {
    clearTimeout(timer);
    saved.stop();
    stop();
  };
}

function searchFilters(filter, refresh) {
  const age = h("select", { "aria-label": "Listing date" },
    h("option", { value: "" }, "Any date"),
    h("option", { value: "posted24" }, "Posted in the last 24 hours"),
    h("option", { value: "posted7" }, "Posted in the last 7 days"),
    h("option", { value: "seen24" }, "First seen in the last 24 hours"));
  age.value = filter.age;
  const remote = h("input", { type: "checkbox", checked: filter.remote === "1" });
  const open = h("input", { type: "checkbox", checked: filter.open === "1" });
  const change = () => {
    filter.age = age.value;
    filter.remote = remote.checked ? "1" : "";
    filter.open = open.checked ? "1" : "";
    refresh();
  };
  const clear = button("Reset filters", () => {
    age.value = "";
    remote.checked = open.checked = false;
    change();
  });
  return h("div", { class: "job-filters", onChange: change }, age,
    h("label", {}, remote, "Remote only"), h("label", {}, open, "Hide closed"), clear);
}

function showJobs(data, filter, count, list) {
  const { jobs, total = jobs.length, page, page_size, start, previous_before, next_after } = data;
  count.textContent = total === 1 ? "1 job" : `${total.toLocaleString()} jobs`;
  if (!jobs.length && (page > 1 || (filter.scope && total))) {
    fill(list, empty("No more jobs", h("a", { href: `#/jobs${params(filter)}` }, "Back to the first page")));
  } else if (jobs.length && filter.scope) {
    const pages = Math.ceil(total / page_size);
    const go = (number, cursor) => { location.hash = `#/jobs${params({ ...filter, ...cursor }, number)}`; };
    const precise = start % page_size || (jobs.length < page_size && next_after);
    const position = precise ? `${start + 1} to ${start + jobs.length} of ${total}` : `Page ${page} of ${pages}`;
    const pager = () => h("div", { class: "job-pager" },
      button("Previous", () => go(page - 1, { before: previous_before }), { disabled: !previous_before }),
      h("span", {}, position),
      button("Next", () => go(page + 1, { after: next_after }), { disabled: !next_after }));
    const paged = Boolean(previous_before || next_after);
    fill(list, paged && pager(), h("ul", { class: "job-results" }, jobs.map(result)),
      paged && jobs.length > 8 && pager());
  } else if (jobs.length) {
    fill(list, table(COLUMNS, jobs), h("p", { class: "keys" }, h("span", {}, h("kbd", {}, "/"), " search")));
  } else if (filter.fresh) {
    fill(list, empty("No new matches", "New discoveries that fit this search will appear here."));
  } else if (filter.age || filter.remote || filter.open) {
    const tip = filter.age?.startsWith("posted")
      ? "Some sites omit posting dates. Try First seen in the last 24 hours or widen your filters."
      : "Try a wider date range or reset the filters.";
    fill(list, empty("No jobs match", tip));
  } else if (filter.status || filter.q) {
    fill(list, empty("No jobs match", "Try another status or search."));
  } else if (filter.scope) {
    fill(list, empty("No jobs yet", h("a", { href: "#/run" }, "Run a job search")));
  } else {
    fill(list, empty("No jobs marked yet", "Jobs you apply to, skip or keep for later show here.",
      h("a", { href: "#/jobs?scope=all" }, "Browse all jobs")));
  }
}

function result(job) {
  const details = [job.company, job.place, `#${job.id}`].filter(Boolean).join(" · ");
  return h("li", {}, h("a", { href: `#/jobs/${job.id}` },
    monogram(job.company),
    h("span", { class: "job-summary" }, h("strong", {}, job.title), h("span", {}, details)),
    h("span", { class: "job-state" }, job.closed && badge("Closed"), (!job.closed || job.status !== "new")
      && badge(job.status), h("time", {}, job.posted ? "Posted " + job.posted : job.since)),
    icon("arrow")));
}
