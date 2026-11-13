// The page shell: the navigation on the left and the screen it leads to.
import { h } from "./parts.js";
import { route, start } from "./router.js";
import * as today from "./screens/today.js";

// Each screen: its path, the module that shows it and, for a screen in the navigation, its name there.
const SCREENS = [["/today", today, "Today"]];

const links = SCREENS.filter(([, , name]) => name).map(([path, , name]) => h("a", { href: `#${path}` }, name));
document.getElementById("nav").prepend(...links);

for (const [path, screen] of SCREENS) route(path, screen.show);
start(document.getElementById("content"), SCREENS[0][0], markCurrent);

// Mark the link of the screen that shows, or of the screen it belongs to: Jobs for one job.
function markCurrent(path) {
  for (const link of links) {
    const screen = link.getAttribute("href").slice(1);
    if (path === screen || path.startsWith(`${screen}/`)) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}
