// Companies: the career pages hirejutsu reads, built-in and your own, as hirejutsu companies lists them, with a
// filter and a search. Star a company to hear of every new matching job there, add one from its careers link or
// from the links in your saved jobs, and check that the pages still list jobs. Adding and checking ask the job
// boards, so they go on in the background.
import { get, post } from "../api.js";
import { ask, badge, button, card, empty, fill, h, head, keys, outside, table, toast } from "../parts.js";
import { follow, start } from "../tasks.js";
import { progress } from "./run.js";

// The tasks of this screen, which it shows as they go.
const TASKS = ["Add a company", "Check pages", "Find companies"];
// A check of more pages than this asks first, as it takes a while.
const ASK_OVER = 20;
// The boards a check found not live.
const BOARDS = [
  ["Company", (board) => board.name],
  ["Board", (board) => (board.page === "#" ? board.key : outside(board.page, board.key))],
  ["State", (board) => board.state, "short"],
  ["Why", (board) => board.why],
];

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
    // The companies the list shows, and the Star button of each by key.
    shown: [],
    stars: new Map(),
    // The task of this screen as last seen, whether a task runs, and the buttons that start one, which wait for it.
    last: null,
    busy: false,
    starts: [],
  };
  screen.check = button("Check pages", () => checkPages(screen));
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
    h("div", { class: "toolbar" }, screen.choice, search, screen.check),
    screen.list,
  );
  showData(screen);
  const stop = keys({ "/": () => search.focus() });
  // A task goes on when you leave the screen. Once one of this screen ends, the list shows what it changed.
  const unfollow = follow((task, ended) => {
    screen.last = task && TASKS.includes(task.name) ? task : null;
    screen.busy = Boolean(task && task.running);
    ready(screen);
    showTask(screen);
    if (ended && screen.last) taskEnded(screen, task);
  });
  return () => {
    stop();
    unfollow();
  };
}

// Turn off the buttons that start a task while one runs, and Check while the list shows no pages to check.
function ready(screen) {
  for (const control of screen.starts) control.disabled = screen.busy;
  screen.check.disabled = screen.busy || !screen.shown.length;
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
  fill(screen.task, task && progress(task), task && task.result && outcome(screen, task));
}

// What a task came to besides its summary: the boards a check found not live, or the companies found in your saved
// jobs.
function outcome(screen, task) {
  if (task.name === "Check pages") return checked(screen, task.result.boards);
  if (task.name !== "Find companies") return null;
  const lines = [...task.result.added, ...task.result.skipped];
  return lines.length > 0 && card("Found in saved jobs", ...lines.map((line) => h("p", {}, line)));
}

// Check that the boards of the companies the list shows still list jobs, as companies check does.
async function checkPages(screen) {
  const keys = screen.shown.map((company) => company.key);
  if (keys.length > ASK_OVER) {
    const text = "hirejutsu asks the job board of each for its open jobs, slowly enough for each site, so this takes "
      + "a while. It goes on while you use the other screens.";
    if (!(await ask({ title: `Check ${keys.length} pages?`, text, confirm: "Check" }))) return;
  }
  start("/api/companies/check", { keys });
}

// The boards that are not live, each with why, and a button that stops fetching the dead ones still in the list,
// as check --prune does.
function checked(screen, boards) {
  if (!boards.length) return null;
  const listed = new Set(screen.data.companies.map((company) => company.key));
  const dead = boards.filter((board) => board.state === "dead" && listed.has(board.key));
  const name = dead.length === 1 ? "Stop fetching the dead one" : `Stop fetching the ${dead.length} dead ones`;
  const prune = dead.length > 0 && button(name, () => stopFetching(screen, dead, prune));
  const list = h("div", { class: "boards" }, table(BOARDS, boards));
  return card("Not live", list, prune && h("div", { class: "actions" }, prune));
}

async function stopFetching(screen, dead, control) {
  control.disabled = true;
  try {
    toast((await post("/api/companies/remove", { keys: dead.map((board) => board.key) })).message);
  } finally {
    control.disabled = false;
  }
  await reload(screen);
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
    ["", (company) => [starButton(screen, company), company.own && removeButton(screen, company)], "short"],
  ];
  const shown = matching(screen.data.companies, screen.filter);
  screen.shown = shown;
  screen.count.textContent = shown.length === 1 ? "1 company" : `${shown.length} companies`;
  screen.check.textContent = shown.length === 1 ? "Check 1 page" : `Check ${shown.length} pages`;
  ready(screen);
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

// A button that stops fetching a company you added, as companies remove does.
function removeButton(screen, company) {
  const control = button("Remove", () => remove(screen, company));
  control.setAttribute("aria-label", `Remove ${company.name}`);
  return control;
}

async function remove(screen, company) {
  const text = "hirejutsu stops reading its career page. A run or Find companies won't add it back.";
  if (!(await ask({ title: `Remove ${company.name}?`, text, confirm: "Remove" }))) return;
  toast((await post("/api/companies/remove", { keys: [company.key] })).message);
  await reload(screen);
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
