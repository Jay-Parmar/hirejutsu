// Health: the checks hirejutsu doctor makes and what to fix, and a test message to your notify channels.
import { get, post } from "../api.js";
import { badge, button, card, fill, h, head } from "../parts.js";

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
  const again = button("Check again", () => check(again, counts, list));
  showChecks(await get("/api/health"), counts, list);
  fill(root, head("Health", counts), h("div", { class: "toolbar" }, again), list, message());
}

// Make the checks again, as after you fixed something.
async function check(again, counts, list) {
  again.disabled = true;
  try {
    showChecks(await get("/api/health"), counts, list);
  } finally {
    again.disabled = false;
  }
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
