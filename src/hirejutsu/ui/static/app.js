// The page shell: the seal and the navigation on the left, the screen it leads to, the status area, links to
// other sites, Quit and Ctrl+K to go anywhere.
import { get, post } from "./api.js";
import { enso, icon } from "./icons.js";
import { palette } from "./palette.js";
import { ask, empty, fill, h, status, toast } from "./parts.js";
import { hasEdits, route, start, stop } from "./router.js";
import * as applications from "./screens/applications.js";
import * as companies from "./screens/companies.js";
import * as details from "./screens/details.js";
import * as followups from "./screens/followups.js";
import * as health from "./screens/health.js";
import * as insights from "./screens/insights.js";
import * as job from "./screens/job.js";
import * as jobs from "./screens/jobs.js";
import * as people from "./screens/people.js";
import * as pipeline from "./screens/pipeline.js";
import * as run from "./screens/run.js";
import * as schedule from "./screens/schedule.js";
import * as settings from "./screens/settings.js";
import * as setup from "./screens/setup.js";
import * as today from "./screens/today.js";
import { check, follow, running } from "./tasks.js";

// Each screen: its path, the module that shows it and, for a screen in the navigation, its name and icon there.
const SCREENS = [
  ["/today", today, "Today", "today"],
  ["/applications", applications, "Applications", "fill"],
  ["/pipeline", pipeline, "Pipeline", "pipeline"],
  ["/pipeline/:id", pipeline],
  ["/jobs", jobs, "Jobs", "jobs"],
  ["/jobs/:id", job],
  ["/people", people, "People", "people"],
  ["/followups", followups, "Follow-ups", "followups"],
  ["/run", run, "Run", "run"],
  ["/schedule", schedule, "Schedule", "schedule"],
  ["/companies", companies, "Companies", "companies"],
  ["/insights", insights, "Insights", "insights"],
  ["/settings", settings, "Settings", "settings"],
  ["/details", details, "Your details", "details"],
  ["/health", health, "Health", "health"],
  ["/setup", setup],
];
const GROUPS = { "/today": "Workspace", "/run": "Discovery", "/settings": "Preferences" };

const nav = document.getElementById("nav");
const links = [];
for (const [path, , name, mark] of SCREENS.filter(([, , name]) => name)) {
  if (GROUPS[path]) nav.append(h("span", { class: "group" }, GROUPS[path]));
  links.push(h("a", { href: `#${path}` }, icon(mark), name));
  nav.append(links.at(-1));
}
document.getElementById("seal").append(enso(0.92, { size: 36 }));
document.getElementById("quit").prepend(icon("quit"));
palette([...SCREENS.filter(([, , name]) => name).map(([path, , name, mark]) => [path, name, mark]),
  ["/setup", "Setup", "setup"]]);
// The rings draw themselves once, as the app opens.
setTimeout(() => document.documentElement.classList.remove("opening"), 1800);
// The task as last seen, for Quit to name one that would stop with the app.
let seen = null;

for (const [path, screen] of SCREENS) route(path, screen.show);
start(document.getElementById("content"), SCREENS[0][0], markCurrent);
setupNewUser();
window.addEventListener("setup-progress", (event) => showSetupLink(event.detail.step));

document.addEventListener("click", openOutside);
// A click with the middle button, which would open a tab in the app window's own browser.
document.addEventListener("auxclick", openOutside);

follow(showTask);
showFetched();
window.addEventListener("focus", showFetched);
// A job marked on a screen changes the count beside Today.
window.addEventListener("marked", showFetched);
window.addEventListener("saved-searches", showFetched);
document.getElementById("quit").addEventListener("click", quit);

// A request that failed has said so in a toast. Other errors nothing catches still reach the console.
window.addEventListener("unhandledrejection", (event) => {
  if (event.reason && event.reason.shown) event.preventDefault();
});

// Show the setup in place of Today, the first screen, to a new user: one whose data folder has no config yet or
// a resume that can't be read.
async function setupNewUser() {
  const setup = await get("/api/setup", { quiet: true }).catch(() => ({}));
  showSetupLink(setup.step);
  if (location.hash !== `#${SCREENS[0][0]}`) return;
  if (setup.needed) location.replace("#/setup");
  else if (setup.step) location.replace(`#/setup?step=${setup.step}`);
}

function showSetupLink(step) {
  nav.querySelector(".resume-setup")?.remove();
  if (step) nav.append(h("a", { class: "resume-setup", href: `#/setup?step=${step}` }, icon("setup"), "Resume setup"));
}

// Mark the link of the screen that shows, or of the screen it belongs to: Jobs for one job.
function markCurrent(path) {
  for (const link of links) {
    const screen = link.getAttribute("href").slice(1);
    if (path === screen || path.startsWith(`${screen}/`)) {
      link.setAttribute("aria-current", "page");
      link.scrollIntoView({ block: "nearest", inline: "nearest" });
    } else link.removeAttribute("aria-current");
  }
}

// Say in the status area when jobs were last fetched, now and each time you come back to the window, unless
// a task runs, and beside Today how many of its picks are still new. When the app is not running, api.js says
// that in the status area instead.
function showFetched() {
  check();
  get("/api/status", { quiet: true }).then((data) => {
    if (!running()) status(data.fetched);
    if (data.left > 0) links[0].dataset.count = data.left;
    else delete links[0].dataset.count;
    const jobs = nav.querySelector('a[href="#/jobs"]');
    if (data.searches > 0) {
      jobs.dataset.count = data.searches;
      jobs.title = data.searches === 1 ? "1 saved search has new matches" : `${data.searches} searches have new matches`;
    } else {
      delete jobs.dataset.count;
      jobs.removeAttribute("title");
    }
  }, () => {});
}

// While a task runs, the status area says how it goes. Once it ends, a toast says what it came to, and the
// header and the screen show what it changed, as they do when you come back to the window.
function showTask(task, ended) {
  seen = task;
  document.body.classList.toggle("busy", Boolean(task && task.running));
  if (task && task.running) status(`${task.name}: ${task.lines.at(-1) || "starting"}`);
  if (!ended) return;
  if (task.error) toast(`${task.name} failed: ${task.error}`, { error: true });
  else toast(`${task.name}: ${task.result.summary}`);
  window.dispatchEvent(new Event("focus"));
}

// Stop the app, once you are sure. What is left of the page is a note that it stopped, as nothing on it can
// work without the app. A window that was only ever on its first screen closes by itself. A task runs inside
// the app, so it stops with it.
async function quit() {
  const warning = seen && seen.running
    ? `${seen.name} is still running. Quitting stops it before it ends.`
    : "The app stops until you open it again.";
  const text = hasEdits() ? `Unsaved changes will be lost. ${warning}` : warning;
  const sure = await ask({ title: "Quit hirejutsu?", text, confirm: "Quit" });
  if (!sure) return;
  await post("/api/quit");
  stop();
  window.removeEventListener("focus", showFetched);
  fill(document.body, empty("hirejutsu has stopped", "You can close this window."));
  window.close();
}

// Open a link to another site in your own browser, where you are signed in to the job sites.
function openOutside(event) {
  const link = event.target.closest("a[data-outside]");
  if (!link) return;
  event.preventDefault();
  post("/api/open", { url: link.href }).then(() => toast("Opened in your browser"));
}
