// Review locally prepared messages. Recording a send only adds a job note.
import { post } from "../api.js";
import { ask, button, card, draft, empty, fill, h, monogram, outside, toast } from "../parts.js";

export function linkedin(data, load, screen) {
  if (!data.batches.length) {
    return empty("No LinkedIn drafts yet", h("p", {}, "Run ", h("code", {}, "hj linkedin-outreach"),
      " to prepare local drafts. Only exports registered by this profile appear here."));
  }
  const state = screen.linkedin ||= { batch: "", query: "", pending: true, opened: new Set() };
  const list = h("div", { class: "linkedin-review" });
  const count = h("span", { role: "status" });
  const update = () => {
    const query = state.query.trim().toLowerCase();
    let total = 0;
    const cards = data.companies.map(({ company, drafts }) => {
      const matches = drafts.filter((item) => (!state.pending || !item.sent)
        && [company, item.title, item.name, item.to].some((field) => field.toLowerCase().includes(query)));
      if (!matches.length) return null;
      total += matches.length;
      const title = [monogram(company), company, h("span", {}, matches.length)];
      return card(title, matches.map((item) => recipient(item, company, data.batch, state, load)));
    });
    fill(count, total + (total === 1 ? " draft" : " drafts"));
    if (data.problem) cards.unshift(h("p", { class: "intro", role: "alert" }, data.problem));
    if (data.problem && !total && state.pending && data.companies.length) {
      cards.push(h("p", {}, "Clear the unsent filter to see earlier messages."));
    }
    if (!total && !data.problem) {
      cards.push(!data.companies.length
        ? empty("No published recipients in this run", "Choose another export or check the saved search report.")
        : query ? empty("No matching drafts", "Try another company, role or address.")
        : empty("All sends recorded", "Clear the unsent filter to see earlier messages."));
    }
    fill(list, cards);
  };
  const batch = h("select", { "aria-label": "LinkedIn export", onChange: (event) => {
    state.batch = event.target.value;
    state.opened.clear();
    load();
  } }, data.batches.map((name) => h("option", { value: name, selected: name === data.batch }, batchLabel(name))));
  const search = h("input", { type: "search", placeholder: "Company, role or recipient", value: state.query,
    "aria-label": "Filter drafts", onInput: (event) => {
      state.query = event.target.value;
      update();
    } });
  const pending = h("label", {}, h("input", { type: "checkbox", checked: state.pending, onChange: (event) => {
    state.pending = event.target.checked;
    update();
  } }), "Unsent only");
  update();
  return [
    h("div", { class: "linkedin-tools" }, batch, search, pending, count),
    h("p", { class: "intro" }, "Review the exported .eml in your mail app. Copy email omits the file and the attachment sentence. ",
      "Mark a message as sent only after you send it yourself."),
    list,
  ];
}

function batchLabel(name) {
  const [date, time, number] = name.slice("linkedin-outreach-".length).split("-");
  const day = [date.slice(0, 4), date.slice(4, 6), date.slice(6)].join("-");
  const clock = [time.slice(0, 2), time.slice(2, 4), time.slice(4)].join(":");
  return day + " · " + clock + " UTC" + (number ? " (" + (Number(number) + 1) + ")" : "");
}

function recipient(item, company, batch, state, load) {
  const source = item.source ? outside(item.source, item.origin) : item.origin;
  const status = item.sent ? "Sent " + item.sent : item.resume ? item.resume : "No attachment";
  const prior = item.previous && !item.sent && "Last emailed this address on " + item.previous + ". ";
  const others = item.others.length > 0 && "Already contacted for this job: " + item.others.join(", ");
  const mark = button("Mark as sent", () => confirmSent(item, company, batch, mark, load));
  const details = h("details", { open: state.opened.has(item.id) },
    h("summary", {},
      h("strong", {}, item.to), h("span", {}, item.title),
      h("span", { class: item.sent || item.resume ? "ready" : "check" }, status),
      (prior || others) && h("span", { class: "previous" }, prior, others)),
    h("p", { class: "origin" }, item.name && item.name + " · ", source, " · ", item.evidence,
      " · ", h("a", { href: "#/jobs/" + item.job_id }, "View job")),
    !item.sent && h("p", { class: "origin" }, "Draft file · ", item.filename),
    item.sent && item.resume && h("p", {}, "Exported with ", item.resume),
    item.sent ? h("div", { class: "draft" }, h("strong", {}, item.subject), h("pre", {}, item.text))
      : draft(item, "email", mark));
  details.addEventListener("toggle", () =>
    details.open ? state.opened.add(item.id) : state.opened.delete(item.id));
  return h("div", { class: "recipient" }, details);
}

async function confirmSent(item, company, batch, mark, load) {
  const confirmed = await ask({
    title: "Already sent to " + item.to + "?",
    text: item.title + " at " + company + ". This adds a local note. Hirejutsu sends no email.",
    confirm: "Record send",
  });
  if (!confirmed) return;
  mark.disabled = true;
  try {
    await post("/api/outreach/linkedin/sent", { batch, id: item.id, confirmed });
    await load();
    toast("Recorded email to " + item.to);
  } finally {
    mark.disabled = false;
  }
}
