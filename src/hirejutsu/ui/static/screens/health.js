// Health: the checks hirejutsu doctor makes and what to fix, and a test message to your notify channels.
import { get, post } from "../api.js";
import { badge, button, card, fill, h, head, table } from "../parts.js";
import { follow, running, start } from "../tasks.js";
import { progress } from "./run.js";

// The screen that fixes what a check found, by the part it checks.
const FIXES = {
  config: ["#/settings", "Go to Settings"],
  resume: ["#/setup", "Go to Setup"],
  applicant: ["#/details", "Go to Your details"],
  "last fetch": ["#/run", "Go to Run"],
  schedule: ["#/schedule", "Go to Schedule"],
  notify: ["#/settings", "Go to Settings"],
  outreach: ["#/settings", "Go to Settings"],
  referrals: ["#/people", "Go to People"],
  tailor: ["#/insights?part=resume", "Go to Your resume"],
};

export async function show(root) {
  const counts = h("span", {});
  const list = h("ul", { class: "health" });
  const sources = h("div", {});
  const activity = h("div", { "aria-live": "polite" });
  const again = button("Check again", check);
  const retry = button("Retry failed sources", () => start("/api/health/retry"));
  let request = 0;

  async function check() {
    const id = ++request;
    again.disabled = true;
    try {
      const data = await get("/api/health");
      if (id !== request) return;
      showChecks(data, counts, list);
      fill(sources, data.sources.length ? sourceHistory(data.sources, retry) : null);
    } finally {
      if (id === request) again.disabled = false;
    }
  }

  await check();
  fill(root, head("Health", counts), h("div", { class: "toolbar" }, again), activity, sources, list, message());
  return follow((task, ended) => {
    retry.disabled = running();
    if (task?.name === "Retry failed sources") fill(activity, progress(task));
    else fill(activity);
    if (ended) check();
  });
}

function sourceHistory(rows, retry) {
  const columns = [
    ["Source", (row) => row.source],
    ["Latest", (row) => sourceBadge(row.status)],
    ["Last complete", (row) => row.last_complete || "Never", "short"],
    ["Found", (row) => row.found ?? "-", "number"],
    ["Change", (row) => row.change === null ? "-" : row.change > 0 ? `+${row.change}` : row.change, "number"],
    ["Oldest detail", (row) => age(row.oldest_hours), "short"],
  ];
  if (rows.some((row) => row.guidance)) columns.push(["Next step", (row) =>
    row.retry_after ? `${row.guidance} Worker retries from ${row.retry_after}.` : row.guidance]);
  const about = "Change compares complete refreshes. Retry checks available failed sources and sends no notifications. " +
    "A regular run also checks partial sources.";
  return card("Source history", h("p", { class: "about" }, about), table(columns, rows),
    rows.some((row) => row.retryable) && h("div", { class: "actions" }, retry));
}

function age(hours) {
  if (hours === null) return "-";
  if (hours === 0) return "<1 hr";
  return hours < 24 ? `${hours} hr` : `${Math.floor(hours / 24)} d`;
}

function sourceBadge(status) {
  const tone = { failed: "fail", partial: "warn", unknown: "warn", ok: "ok" };
  return h("span", { class: `badge ${tone[status] || ""}` }, status);
}

// Each check with its status and what it found, and a link to the screen that fixes what it found.
function showChecks(data, counts, list) {
  const failed = data.checks.filter((check) => check.status === "fail").length;
  const warned = data.checks.filter((check) => check.status === "warn").length;
  const facts = [failed > 0 && `${failed} failed`, warned > 0 && (warned === 1 ? "1 warning" : `${warned} warnings`)];
  counts.textContent = facts.filter(Boolean).join(", ") || "Ready for the daily run";
  fill(list, data.checks.map((check) => {
    const fix = check.status !== "ok" && FIXES[check.part];
    const link = fix && h("a", { href: fix[0] }, fix[1]);
    return h("li", {}, badge(check.status), h("strong", {}, check.part), h("div", {}, h("p", {}, check.detail), link));
  }));
}

// A short message to each notify channel that is on, to see that hirejutsu reaches you there.
function message() {
  const results = h("div", { class: "more" });
  const send = button("Send a test message", async () => {
    send.disabled = true;
    try {
      const data = await post("/api/health/message");
      fill(results, data.sent.map(({ channel, error }) => {
        return h("p", {}, error ? `Not sent to ${channel}: ${error}` : `Sent to ${channel}.`);
      }));
    } finally {
      send.disabled = false;
    }
  });
  const about = "Send a short message to each notify channel that is on, to see that hirejutsu reaches you there.";
  return card("Notifications", h("p", { class: "about" }, about), h("div", { class: "actions" }, send), results);
}
