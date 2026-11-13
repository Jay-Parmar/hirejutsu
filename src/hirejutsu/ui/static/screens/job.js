// Job: one job in full, with what show prints about it.
import { get } from "../api.js";
import { badge, card, fill, h, head, linkify } from "../parts.js";

export async function show(root, { params }) {
  const job = await get(`/api/jobs/${params.id}`);
  fill(
    root,
    h("p", { class: "back" }, h("a", { href: "#/today", onClick: goBack }, "Back")),
    head(job.title, job.company, badge(job.status)),
    h("div", { class: "columns" }, details(job), history(job), description(job)),
  );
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
  if (!job.history.length) return card("History and notes", h("p", { class: "none" }, "Nothing yet."));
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
