// Jobs: the jobs you marked, by status and by a search, each leading to its Job screen.
import { get } from "../api.js";
import { badge, empty, fill, h, head, keys, table } from "../parts.js";

const COLUMNS = [
  ["ID", (job) => job.id, "number"],
  ["Status", (job) => badge(job.status), "short"],
  ["Since", (job) => job.since, "short"],
  ["Job", (job) => h("a", { href: `#/jobs/${job.id}` }, job.title)],
  ["Company", (job) => job.company],
  ["Location", (job) => job.place],
  ["Note", (job) => job.note],
];

export async function show(root, { query }) {
  // What the status filter and the search box are set to. The address keeps both, so coming back from a
  // job shows the same list.
  const filter = { status: query.get("status") || "", q: query.get("q") || "" };
  const first = await get(`/api/jobs?${new URLSearchParams(filter)}`);
  const all = h("option", { value: "" }, "All statuses");
  const status = h("select", { "aria-label": "Status" }, all, first.statuses.map((name) => h("option", {}, name)));
  status.value = filter.status;
  const search = h("input", { type: "search", "aria-label": "Search", placeholder: "Search title, company or place" });
  search.value = filter.q;
  const count = h("span", {});
  const list = h("div", {});
  let asked = 0;
  // Show the jobs for what the filter and the search box say now. Only the answer to the last thing asked
  // counts, as answers to what was typed before can come later.
  const refresh = async () => {
    Object.assign(filter, { status: status.value, q: search.value.trim() });
    const wanted = new URLSearchParams(Object.entries(filter).filter(([, value]) => value));
    history.replaceState(null, "", wanted.size ? `#/jobs?${wanted}` : "#/jobs");
    const mine = ++asked;
    const data = await get(`/api/jobs?${wanted}`);
    if (mine === asked) showJobs(data.jobs, filter, count, list);
  };
  status.addEventListener("change", refresh);
  search.addEventListener("input", refresh);
  fill(root, head("Jobs", count), h("div", { class: "toolbar" }, status, search), list);
  showJobs(first.jobs, filter, count, list);
  return keys({ "/": () => search.focus() });
}

function showJobs(jobs, filter, count, list) {
  count.textContent = jobs.length === 1 ? "1 job" : `${jobs.length} jobs`;
  if (jobs.length) {
    fill(list, table(COLUMNS, jobs), h("p", { class: "keys" }, h("span", {}, h("kbd", {}, "/"), " search")));
  } else if (filter.status || filter.q) {
    fill(list, empty("No jobs match", "Try another status or search."));
  } else {
    fill(list, empty("No jobs marked yet", "Jobs you apply to, skip or keep for later show here."));
  }
}
