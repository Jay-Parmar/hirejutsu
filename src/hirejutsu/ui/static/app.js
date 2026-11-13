// The page shell: the navigation on the left, the screen it leads to, the status area and links to other sites.
import { get, post } from "./api.js";
import { h, status, toast } from "./parts.js";
import { route, start } from "./router.js";
import * as today from "./screens/today.js";

// Each screen: its path, the module that shows it and, for a screen in the navigation, its name there.
const SCREENS = [["/today", today, "Today"]];

const links = SCREENS.filter(([, , name]) => name).map(([path, , name]) => h("a", { href: `#${path}` }, name));
document.getElementById("nav").prepend(...links);

for (const [path, screen] of SCREENS) route(path, screen.show);
start(document.getElementById("content"), SCREENS[0][0], markCurrent);

document.addEventListener("click", openOutside);
// A click with the middle button, which would open a tab in the app window's own browser.
document.addEventListener("auxclick", openOutside);

showFetched();
window.addEventListener("focus", showFetched);

// A request that failed has said so in a toast. Other errors nothing catches still reach the console.
window.addEventListener("unhandledrejection", (event) => {
  if (event.reason && event.reason.shown) event.preventDefault();
});

// Mark the link of the screen that shows, or of the screen it belongs to: Jobs for one job.
function markCurrent(path) {
  for (const link of links) {
    const screen = link.getAttribute("href").slice(1);
    if (path === screen || path.startsWith(`${screen}/`)) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

// Say in the status area when jobs were last fetched, now and each time you come back to the window.
// When the app is not running, api.js says that there instead.
function showFetched() {
  get("/api/status", { quiet: true }).then((data) => status(data.fetched), () => {});
}

// Open a link to another site in your own browser, where you are signed in to the job sites.
function openOutside(event) {
  const link = event.target.closest("a[data-outside]");
  if (!link) return;
  event.preventDefault();
  post("/api/open", { url: link.href }).then(() => toast("Opened in your browser"));
}
