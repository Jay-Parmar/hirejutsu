// Health: the checks hirejutsu doctor makes and what to fix.
import { get } from "../api.js";
import { badge, button, fill, h, head } from "../parts.js";

// The screen that fixes what a check found, by the part it checks.
const FIXES = {
  "last fetch": ["#/run", "Go to Run"],
  schedule: ["#/schedule", "Go to Schedule"],
};

export async function show(root) {
  const counts = h("span", {});
  const list = h("ul", { class: "health" });
  const again = button("Check again", () => check(again, counts, list));
  showChecks(await get("/api/health"), counts, list);
  fill(root, head("Health", counts), h("div", { class: "toolbar" }, again), list);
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
