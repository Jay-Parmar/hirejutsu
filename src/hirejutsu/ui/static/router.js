// Which screen shows for the address after the #, like #/jobs/42?status=applied.
import { ask, empty, fill, h } from "./parts.js";

const routes = [];
// What to call when the screen that shows is left, and a count that tells a screen it was left while it loaded.
let leave = null;
let visits = 0;
// What is called when the address changes, while screens are shown.
let onAddress = null;
let editor = null;
let asking = false;

export function hasEdits() {
  return Boolean(editor?.changed());
}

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
  editor = null;
  visits += 1;
}

// A hash change has already moved the browser. Cancel takes us back to the original history entry.
async function discardChanges() {
  asking = true;
  const discard = await ask({
    title: "Discard unsaved changes?",
    text: "Cancel to keep editing, or discard your changes and leave this screen.",
    confirm: "Discard changes",
  });
  asking = false;
  if (!editor || location.hash === editor.hash) return false;
  if (discard) return true;
  const entry = window.navigation?.entries().find((item) => item.key === editor.key);
  if (entry) history.go(entry.index - window.navigation.currentEntry.index);
  else history.replaceState(null, "", editor.hash);
  return false;
}

async function showScreen(content, home, onShow) {
  if (asking || editor?.hash === location.hash) return;
  if (hasEdits() && !(await discardChanges())) return;
  const [path, search = ""] = location.hash.slice(1).split("?");
  if (!path) {
    location.replace(`#${home}`);
    return;
  }
  if (leave) leave();
  leave = null;
  editor = null;
  const visit = ++visits;
  const protect = (changed) => {
    if (visit === visits) editor = { changed, hash: location.hash, key: window.navigation?.currentEntry?.key };
  };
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
    const done = await found.show(root, { params: found.params, query: new URLSearchParams(search), protect });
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
