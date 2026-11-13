// Which screen shows for the address after the #, like #/jobs/42?status=applied.
import { empty, fill, h } from "./parts.js";

const routes = [];
// What to call when the screen that shows is left, and a count that tells a screen it was left while it loaded.
let leave = null;
let visits = 0;
// What is called when the address changes, while screens are shown.
let onAddress = null;

// Add a screen for a path like "/jobs/:id". show(root, { params, query }) fills root with the screen. It may
// return a function to call when the screen is left, where it stops listening for keys.
export function route(path, show) {
  const names = [];
  const pattern = path.replace(/:(\w+)/g, (_, name) => {
    names.push(name);
    return "([^/]+)";
  });
  routes.push({ pattern: new RegExp(`^${pattern}$`), names, show });
}

// Show the screen of the address in content, now and each time the address changes. home is the path to
// start on, and onShow(path) is called for every screen shown.
export function start(content, home, onShow) {
  onAddress = () => showScreen(content, home, onShow);
  window.addEventListener("hashchange", onAddress);
  onAddress();
}

// Leave the screen that shows and show no more, for when the app has quit.
export function stop() {
  window.removeEventListener("hashchange", onAddress);
  if (leave) leave();
  leave = null;
  visits += 1;
}

async function showScreen(content, home, onShow) {
  const [path, search = ""] = location.hash.slice(1).split("?");
  if (!path) {
    location.replace(`#${home}`);
    return;
  }
  if (leave) leave();
  leave = null;
  const visit = ++visits;
  const root = h("div", { class: "screen" });
  fill(content, root);
  content.scrollTop = 0;
  onShow(path);
  const found = find(path);
  if (!found) {
    fill(root, empty("There is no such screen", h("p", {}, h("a", { href: `#${home}` }, "Go to the first screen"))));
    return;
  }
  try {
    const done = await found.show(root, { params: found.params, query: new URLSearchParams(search) });
    if (visit === visits) leave = done || null;
    else if (done) done();
  } catch (error) {
    if (visit === visits) fill(root, empty("This screen did not load", error.message));
    // A request that failed has said why in a toast. Anything else is a mistake in the screen, for the console.
    if (!error.shown) throw error;
  }
}

// The screen for a path and the values in the path, like { id: "42" }.
function find(path) {
  for (const { pattern, names, show } of routes) {
    const found = pattern.exec(path);
    if (found) {
      const params = Object.fromEntries(names.map((name, index) => [name, decodeURIComponent(found[index + 1])]));
      return { show, params };
    }
  }
  return null;
}
