// Requests to the app's server. A change carries the session token, and an error shows in a toast.
import { status, toast } from "./parts.js";

const token = document.querySelector('meta[name="token"]').content;

// GET a path of the API and return its JSON. With quiet an error is only thrown, for a screen that shows it itself.
export function get(path, { quiet = false } = {}) {
  return send("GET", path, undefined, quiet);
}

// POST a change as JSON and return the JSON answered.
export function post(path, body = {}, { quiet = false } = {}) {
  return send("POST", path, body, quiet);
}

async function send(method, path, body, quiet) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: method === "POST" ? { "Content-Type": "application/json", "X-Hirejutsu-Token": token } : {},
      body: method === "POST" ? JSON.stringify(body) : undefined,
    });
  } catch {
    status("Not running");
    throw failure("hirejutsu is not running. Start it again.", quiet);
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw failure(data.error || `Error ${response.status}`, quiet);
  return data;
}

function failure(message, quiet) {
  if (!quiet) toast(message, { error: true });
  return new Error(message);
}
