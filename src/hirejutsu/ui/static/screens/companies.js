// Companies: the career pages hirejutsu reads, built-in and your own, as hirejutsu companies lists them, with a
// filter and a search. Star a company to hear of every new matching job there, or add one from its careers link or
// from the links in your saved jobs. Adding asks the company's job board, so it goes on in the background.
import { get, post } from "../api.js";
import { ask, badge, button, card, empty, fill, h, head, keys, outside, table, toast } from "../parts.js";
import { follow, start } from "../tasks.js";
import { progress } from "./run.js";

// The tasks of this screen, which it shows as they go.
const TASKS = ["Add a company", "Find companies"];

export async function show(root, { query }) {
  // What the list shows: the companies of one ATS or your own ones, and a search. The address keeps both, so Back
  // shows the same list.
  const filter = { show: query.get("show") || "", q: query.get("q") || "" };
  const screen = {
    data: await get("/api/companies"),
    filter,
    choice: h("select", { "aria-label": "Show" }),
    count: h("span", {}),
    list: h("div", { class: "companies" }),
    starred: h("div", {}),
    task: h("div", { class: "outcome" }),
    // The Star button of each company the list shows, by key.
    stars: new Map(),
    // The task of this screen as last seen, and the buttons that start one, which wait while any task runs.
    last: null,
    starts: [],
  };
  const search = h("input", { type: "search", "aria-label": "Search", placeholder: "Search name or board" });
  search.value = filter.q;
  screen.refresh = () => {
    Object.assign(filter, { show: screen.choice.value, q: search.value.trim() });
    const wanted = new URLSearchParams(Object.entries(filter).filter(([, value]) => value));
    history.replaceState(null, "", wanted.size ? `#/companies?${wanted}` : "#/companies");
    showCompanies(screen);
  };
  screen.choice.addEventListener("change", screen.refresh);
  search.addEventListener("input", screen.refresh);
  fill(
    root,
    head("Companies", screen.count),
    h("div", { class: "columns cards" }, addCard(screen), card("Starred", screen.starred)),
    screen.task,
    h("div", { class: "toolbar" }, screen.choice, search),
    screen.list,
  );
  showData(screen);
  const stop = keys({ "/": () => search.focus() });
  // A task goes on when you leave the screen. Once one of this screen ends, the list shows what it changed.
  const unfollow = follow((task, ended) => {
    screen.last = task && TASKS.includes(task.name) ? task : null;
    for (const control of screen.starts) control.disabled = Boolean(task && task.running);
    showTask(screen);
    if (ended && screen.last) taskEnded(screen, task);
  });
  return () => {
    stop();
    unfollow();
  };
}

// Show the companies as last fetched: the filter, the list and the starred names.
function showData(screen) {
  fill(screen.choice, options(screen.data));
  screen.choice.value = screen.filter.show;
  if (screen.choice.selectedIndex < 0) {
    // An ATS the address names that has no companies now shows them all.
    screen.choice.selectedIndex = 0;
    screen.refresh();
  } else {
    showCompanies(screen);
  }
  showStarred(screen);
}

async function reload(screen) {
  screen.data = await get("/api/companies");
  showData(screen);
  showTask(screen);
}

function taskEnded(screen, task) {
  if (task.name === "Add a company" && !task.error) {
    for (const box of screen.boxes) box.value = "";
  }
  reload(screen);
}

// The task of this screen that runs or ran last, with each step it has said and what it came to.
function showTask(screen) {
  const task = screen.last;
  fill(screen.task, task && progress(task), task && task.result && outcome(task));
}

// What a task came to besides its summary: the companies it found in your saved jobs.
function outcome(task) {
  if (task.name !== "Find companies") return null;
  const lines = [...task.result.added, ...task.result.skipped];
  return lines.length > 0 && card("Found in saved jobs", ...lines.map((line) => h("p", {}, line)));
}

// Add a company from the link to its careers page or one of its jobs, as companies add does, or the companies your
// saved jobs link to, as companies discover does.
function addCard(screen) {
  const link = h("input", { type: "text", autocomplete: "off", placeholder: "jobs.lever.co/acme" });
  const name = h("input", { type: "text", autocomplete: "off" });
  const add = h("button", { type: "submit" }, "Add");
  const find = button("Find companies in saved jobs", () => start("/api/companies/discover"));
  screen.boxes = [link, name];
  screen.starts.push(add, find);
  const submit = (event) => {
    event.preventDefault();
    start("/api/companies/add", { link: link.value, name: name.value });
  };
  return card(
    "Add a company",
    h("p", { class: "about" }, "hirejutsu adds it once its job board answers with open jobs."),
    h(
      "form",
      { class: "add", onSubmit: submit },
      h("label", {}, "Careers page or job link", link),
      h("label", {}, "Name (optional)", name),
      h("div", { class: "actions" }, add),
    ),
    h("p", { class: "about find" }, "Or add the companies whose career pages your saved jobs link to."),
    h("div", { class: "actions" }, find),
  );
}

// The choices of the filter: every company, your own ones, or those of one ATS, each with how many there are.
function options(data) {
  const counted = (wanted) => data.companies.filter(wanted).length;
  const atses = data.atses
    .map(([ats, name]) => [ats, name, counted((company) => company.ats === ats)])
    .filter(([, , number]) => number > 0)
    .map(([ats, name, number]) => h("option", { value: ats }, `${name} (${number})`));
  return [
    h("option", { value: "" }, `All companies (${data.companies.length})`),
    h("option", { value: "yours" }, `Yours (${counted((company) => company.own)})`),
    ...atses,
  ];
}

function showCompanies(screen) {
  const names = new Map(screen.data.atses);
  const columns = [
    ["Company", (company) => (company.own ? [company.name, " ", badge("yours")] : company.name)],
    ["ATS", (company) => names.get(company.ats), "short"],
    // A board opens its careers page in your own browser, to see for yourself what it lists.
    ["Board", (company) => (company.page === "#" ? company.board : outside(company.page, company.board))],
    ["", (company) => starButton(screen, company), "short"],
  ];
  const shown = matching(screen.data.companies, screen.filter);
  screen.count.textContent = shown.length === 1 ? "1 company" : `${shown.length} companies`;
  screen.stars.clear();
  if (shown.length) {
    const line = h("p", { class: "keys" }, h("span", {}, h("kbd", {}, "/"), " search"));
    fill(screen.list, table(columns, shown), line);
  } else if (screen.data.companies.length) {
    fill(screen.list, empty("No companies match", "Try another choice or search."));
  } else {
    fill(screen.list, empty("No companies yet", "Add one above from the link to its careers page."));
  }
}

// The companies the filter and the search leave, as companies list finds them with --ats and --search.
function matching(companies, filter) {
  const text = filter.q.toLowerCase();
  return companies.filter((company) => {
    const kind = !filter.show || (filter.show === "yours" ? company.own : company.ats === filter.show);
    return kind && (company.name.toLowerCase().includes(text) || company.board.toLowerCase().includes(text));
  });
}

// A button that stars a company, or takes its star off when it has one.
function starButton(screen, company) {
  const control = button("Star", () => toggle(screen, company), { pressed: company.starred });
  control.setAttribute("aria-label", `Star ${company.name}`);
  screen.stars.set(company.key, control);
  return control;
}

async function toggle(screen, company) {
  const path = company.starred ? "/api/companies/unstar" : "/api/companies/star";
  starred(screen, await post(path, { name: company.name }));
}

// The names you starred, each with a button that takes its star off, and a button to star any company by name.
function showStarred(screen) {
  const names = screen.data.starred;
  const items = names.map((name) => {
    const unstar = button("Unstar", async () => starred(screen, await post("/api/companies/unstar", { name })));
    unstar.setAttribute("aria-label", `Unstar ${name}`);
    return h("li", {}, h("span", {}, name), unstar);
  });
  fill(
    screen.starred,
    h("p", { class: "about" }, "A watch alerts you to every new matching job at these companies, whatever its score."),
    names.length > 0 ? h("ul", { class: "starred" }, items) : h("p", { class: "none" }, "None yet."),
    h("div", { class: "actions" }, button("Star a company", () => starName(screen))),
  );
}

// Star a company by its name, also one you only see on job boards.
async function starName(screen) {
  const text = "Any company name will do, also one you only see on job boards. Case and endings like Inc don't matter.";
  const name = await ask({ title: "Star a company", text, field: "Company name", confirm: "Star" });
  if (name) starred(screen, await post("/api/companies/star", { name }));
}

// Show what a star or unstar came to: the names you starred, and which companies in the list they stand for.
function starred(screen, data) {
  screen.data.starred = data.starred;
  for (const company of screen.data.companies) company.starred = data.keys.includes(company.key);
  for (const [key, control] of screen.stars) control.setAttribute("aria-pressed", String(data.keys.includes(key)));
  showStarred(screen);
  toast(data.message);
}
