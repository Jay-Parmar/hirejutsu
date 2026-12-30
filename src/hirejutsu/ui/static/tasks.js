// The background task, like a run: start one, then follow how it goes from the header and the screens.
import { get, post } from "./api.js";

// Milliseconds between two looks at a task that runs.
const EVERY = 1000;
const listeners = new Set();
// The task as last seen, or null before the first one, and the next look at it while it runs.
let task = null;
let timer = null;

// Start a task with a POST to its route, and follow it until it ends.
export async function start(path, body = {}) {
  let data;
  try {
    data = await post(path, body);
  } catch (error) {
    // The app may be busy with a task this window has not seen yet.
    check();
    throw error;
  }
  // A short task can be done before the answer comes.
  update(data.task, !data.task.running);
  return data.task;
}

// Wait for this task only. A newer task can replace it between polls.
export async function finish(started) {
  if (!started.running) return started;
  let stop;
  const result = await new Promise((resolve) => {
    stop = follow((next) => {
      if (next?.id !== started.id) resolve(null);
      else if (!next.running) resolve(next);
    });
  });
  stop();
  return result;
}

// Call listen(task, ended) now and each time the task changes. task is null before the first one, and ended
// is true once, when a task seen running has finished. It gives a function that stops listening, for a screen
// to return from show.
export function follow(listen) {
  listeners.add(listen);
  listen(task, false);
  return () => listeners.delete(listen);
}

// Look at the task, as when the window opens, and keep looking while it runs. When the app is not running,
// api.js says so in the status area.
export function check() {
  get("/api/task", { quiet: true }).then((data) => update(data.task), () => {});
}

// True while a task runs.
export function running() {
  return Boolean(task && task.running);
}

function update(next, ended = false) {
  if (older(next)) return;
  ended = ended || Boolean(task && task.id === next.id && task.running && !next.running);
  const changed = ended || !same(next);
  task = next;
  clearTimeout(timer);
  if (running()) timer = setTimeout(check, EVERY);
  // A screen shows a task again only when there is more to show, so what you opened on it stays open.
  if (changed) for (const listen of listeners) listen(task, ended);
}

// True for an answer about the task as last seen, with no step more.
function same(next) {
  return Boolean(task && next && next.id === task.id && next.running === task.running
    && next.lines.length === task.lines.length);
}

// True for an answer that came after a later one: about an earlier task, or about this one before it ended
// or said its last lines.
function older(next) {
  if (!task) return false;
  if (!next || next.id !== task.id) return !next || next.id < task.id;
  return next.lines.length < task.lines.length || (next.running && !task.running);
}
