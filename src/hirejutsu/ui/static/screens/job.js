// Job: one job in full, with what show, explain and fit print about it.
import { get } from "../api.js";
import { badge, card, fill, h, head, linkify, table } from "../parts.js";

export async function show(root, { params }) {
  const job = await get(`/api/jobs/${params.id}`);
  const score = card("Score", note("Scoring the job..."));
  const fit = card("Fit", note("Reading your resume..."));
  fill(
    root,
    h("p", { class: "back" }, h("a", { href: "#/today", onClick: goBack }, "Back")),
    head(job.title, job.company, badge(job.status)),
    h("div", { class: "columns" }, details(job), history(job), score, fit, description(job)),
  );
  showMatch(job.id, score, fit);
}

// Back is the screen you came from. A window that opened on the job has none, so there it is Today.
function goBack(event) {
  if (history.length > 1) {
    event.preventDefault();
    history.back();
  }
}

function details(job) {
  const facts = job.facts.flatMap(([label, value]) => [h("dt", {}, label), h("dd", {}, linkify(value))]);
  return card("Details", h("dl", { class: "details" }, facts));
}

// Each change of status and each note, oldest first.
function history(job) {
  if (!job.history.length) return card("History and notes", note("Nothing yet."));
  const entries = job.history.map((entry) => {
    return h(
      "li",
      {},
      h("time", {}, entry.at),
      entry.status && badge(entry.status),
      entry.note && h("span", { class: "note" }, entry.note),
    );
  });
  return card("History and notes", h("ol", { class: "history" }, entries));
}

function description(job) {
  const text = job.description ? linkify(job.description) : "No description saved.";
  return h("div", { class: "wide" }, card("Description", h("div", { class: "description" }, text)));
}

// Fill the Score and Fit cards. Scoring a job against your resume takes a moment, so the rest shows first.
async function showMatch(id, score, fit) {
  let match;
  try {
    match = await get(`/api/jobs/${id}/match`, { quiet: true });
  } catch (error) {
    // Without a resume, for one, there is nothing to score with. Both cards say why.
    put(score, note(error.message));
    put(fit, note(error.message));
    return;
  }
  put(score, scoreParts(match));
  put(fit, fitParts(match));
}

// Put new content in a card, under its title.
function put(part, content) {
  fill(part, part.firstElementChild, content);
}

// A line in a card that stands in for content: that it is on its way, or why there is none.
function note(text) {
  return h("p", { class: "none" }, text);
}

// What explain prints: the score, the parts it is made of with their weights, the filters and the reasons.
function scoreParts(match) {
  const columns = [
    ["Part", (part) => part.name],
    ["Score", (part) => part.score.toFixed(2), "number"],
    ["Weight", (part) => part.weight.toFixed(2), "number"],
  ];
  const checks = match.checks.map(({ name, problem }) => {
    return problem ? h("li", { class: "failed" }, `${name}: failed, ${problem}`) : h("li", {}, `${name}: passed`);
  });
  return [
    h("p", { class: "total" }, match.score.toFixed(2)),
    table(columns, match.parts),
    h("h3", {}, "Filters"),
    h("ul", { class: "checks" }, checks),
    match.reasons.length && h("h3", {}, "Reasons"),
    match.reasons.length && h("ul", { class: "reasons" }, match.reasons.map((reason) => h("li", {}, linkify(reason)))),
  ];
}

// What fit prints: the job's skills your resume shows, each with the line that shows it, and the ones it doesn't.
function fitParts(match) {
  const shown = match.shown.map(({ skill, line }) => h("li", {}, h("strong", {}, skill), `: ${line}`));
  const missing = match.missing.map(({ skill, part }) => h("li", {}, part ? `${skill} (${part})` : skill));
  const none = shown.length ? "Your resume shows every skill the job names." : "No skills found in the job.";
  return [
    h("p", {}, match.resume),
    shown.length && h("h3", {}, "Skills your resume shows"),
    shown.length && h("ul", { class: "shown" }, shown),
    missing.length && h("h3", {}, "The job asks for these and your resume doesn't show them"),
    missing.length && h("ul", { class: "missing" }, missing),
    !missing.length && h("p", {}, none),
    h("p", {}, match.years),
    h("p", {}, match.title),
  ];
}
