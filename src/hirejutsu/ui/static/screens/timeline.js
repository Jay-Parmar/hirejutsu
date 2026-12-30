// A job's timeline keeps past attempts beside the current interview schedule.
import { badge, button, card, fill, h, head, linkify } from "../parts.js";
import { cancelRound, move, schedule } from "./pipeline-actions.js";

export function localTime(value) {
  const date = new Date(value);
  const text = date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  return h("time", { datetime: value, title: date.toString() }, text);
}

export function timeline(screen) {
  const { job, upcoming, events, employer } = screen.data;
  const active = ["applied", "interview"].includes(job.status);
  const back = screen.query.size ? `#/pipeline?${screen.query}` : "#/pipeline";
  const title = head(job.title, job.company, badge(job.status), job.closed && badge("Closed"));
  const heading = title.querySelector("h1");
  heading.tabIndex = -1;
  heading.dataset.job = job.id;
  fill(screen.root,
    h("p", { class: "back" }, h("a", { href: back }, "Back to pipeline")),
    title,
    h("div", { class: "pipeline-actions" },
      active && !job.blocked && button("Schedule round", () => schedule(screen, job),
        { kind: "primary", icon: "schedule" }),
      job.moves.length > 0 && button("Move", () => move(screen, job), { icon: "arrow" }),
      h("a", { href: `#/jobs/${job.id}` }, "Open job"),
      active && h("a", { href: `#/jobs/${job.id}?prep=1` }, "Interview prep"),
      h("a", { href: `#/followups?job=${job.id}` }, "Replies and follow-ups"),
      button("Refresh", () => screen.load(job.id))),
    job.blocked && h("p", {}, job.blocked),
    h("div", { class: "pipeline-columns" },
      h("div", {},
        upcoming.length > 0 && card("Upcoming rounds", upcoming.map((item) => round(screen, job, item))),
        card("Application timeline", events.length ? historyList(events) : h("p", {}, "No activity yet."),
          h("a", { href: `#/jobs/${job.id}` }, "Add a note in Jobs"))),
      h("div", {},
        card("Other roles at " + job.company, employer.roles.length
          ? employer.roles.map(role) : h("p", {}, "No other tracked roles.")),
        card("Company contacts", employer.contacts.length ? employer.contacts.map(contact)
          : h("p", {}, "Recorded emails, referrals and replies will appear here.")))));
}

function round(screen, job, item) {
  return h("article", { class: "pipeline-round" },
    h("h3", {}, item.round), localTime(item.starts_at),
    item.note && h("p", {}, linkify(item.note)),
    !job.blocked && h("div", { class: "pipeline-actions" },
      button("Reschedule", () => schedule(screen, job, item)),
      button("Cancel round", () => cancelRound(screen, job, item))));
}

function historyList(events) {
  return h("ol", { class: "pipeline-history" },
    events.map((event) => h("li", {},
      h("div", {}, event.status ? badge(event.status) : h("strong", {}, event.kind), localTime(event.at)),
      event.note && h("p", {}, linkify(event.note)))));
}

function role(item) {
  return h("article", { class: "pipeline-related" },
    h("a", { href: `#/pipeline/${item.id}` }, item.title), badge(item.status),
    h("p", {}, item.company, " · ", localTime(item.at)));
}

function contact(item) {
  return h("article", { class: "pipeline-related" }, h("strong", {}, item.kind), localTime(item.at),
    h("p", {}, item.note), h("a", { href: `#/pipeline/${item.id}` }, item.title));
}
