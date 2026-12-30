// People: who you know at the day's picks and who to write to there, with a message to copy for each, and noting
// whom you asked or wrote to.
import { get, post } from "../api.js";
import { ask, badge, button, card, copyable, draft, empty, fill, h, head, linkify, outside, toast } from "../parts.js";
import { follow, running, start } from "../tasks.js";
import { linkedin } from "./linkedin.js";

// The parts of the screen: its key in the address, the name of its button, the route of its data and what shows it.
const PARTS = [
  { key: "referrals", name: "Referrals", path: "/api/referrals", show: referrals },
  { key: "recruiters", name: "Recruiter emails", path: "/api/outreach", show: recruiters },
  { key: "linkedin", name: "LinkedIn drafts", path: "/api/outreach/linkedin", show: linkedin },
];

export async function show(root, { query }) {
  // The part that shows, the number of the last load asked for and the button that starts a search.
  const screen = { root, part: PARTS.find((part) => part.key === query.get("show")) || PARTS[0], asked: 0, look: null };
  await load(screen);
  // What a search found and people you noted elsewhere, like with hirejutsu referrals asked, show when the search
  // ends and when you come back to the window.
  const refresh = () => load(screen);
  window.addEventListener("focus", refresh);
  // One task runs at a time, so the button that starts a search waits while one does.
  const stop = follow((task) => {
    if (screen.look) screen.look.disabled = Boolean(task && task.running);
  });
  return () => {
    window.removeEventListener("focus", refresh);
    stop();
  };
}

// Show the part chosen. Only the answer to the last thing asked for counts, as an earlier one can come later.
async function load(screen) {
  const part = screen.part;
  const mine = ++screen.asked;
  const batch = part.key === "linkedin" && screen.linkedin?.batch;
  const data = await get(batch ? part.path + "?batch=" + encodeURIComponent(batch) : part.path);
  if (mine !== screen.asked) return;
  screen.look = null;
  const shown = part.show(data, () => load(screen), screen);
  fill(screen.root, head("People", data.date, data.count), switcher(screen), shown);
}

// The buttons that choose the part to show. The address keeps the choice, so Back comes back to it.
function switcher(screen) {
  const buttons = PARTS.map((part) => {
    const choose = () => {
      screen.part = part;
      history.replaceState(null, "", part === PARTS[0] ? "#/people" : `#/people?show=${part.key}`);
      load(screen);
    };
    return button(part.name, choose, { pressed: part === screen.part });
  });
  return h("div", { class: "switch", role: "group", "aria-label": "Show" }, buttons);
}

// The picks where you know someone, each with a message to everyone you have not asked yet, then the others.
function referrals(data, load, screen) {
  if (!data.picks.length && data.closed) return empty("No open picks", "All of today's picks have closed.");
  if (!data.picks.length) return noPicks("Who you know at their companies shows here.");
  const active = data.picks.some((pick) => !pick.closed);
  const known = data.picks.filter((pick) => pick.asks.length || pick.asked.length);
  const nobody = data.picks.filter((pick) => !pick.asks.length && !pick.asked.length);
  // The alumni search, or why it can't run when it is on.
  const search = active && (data.search.ready
    ? looker(screen, "Search for alumni", "/api/referrals/search", data.search.note, data.searched)
    : data.search.note && h("p", { class: "intro" }, data.search.note));
  return [
    active && data.connections.count === 0 && card("No LinkedIn connections yet", h("p", {}, data.connections.how)),
    search,
    data.unsigned && unsigned(),
    known.map((pick) => card(title(pick), pick.asks.map((each) => person(pick, each, load)), asked(pick))),
    nobody.length > 0 && h("p", { class: "nobody" }, `You know nobody at ${listed(nobody.map(company))}.`),
  ];
}

// The picks worth an email, each with who to write to and the email, then those you wrote about.
function recruiters(data, load, screen) {
  if (!data.drafts.length && !data.emailed.length) {
    return data.left_out ? empty("No picks to write about", data.left_out) : noPicks("Who to write to shows here.");
  }
  const emailed = data.emailed.map((each) => h("li", {}, title(each), `: ${each.to}`));
  return [
    data.drafts.length > 0 && looker(screen, "Find recruiters", "/api/outreach/find", data.finding, data.looked),
    data.problem && h("p", { class: "intro" }, data.problem),
    data.left_out && h("p", { class: "intro" }, data.left_out),
    data.unsigned && unsigned(),
    data.drafts.map((each) => card(title(each), whom(each), email(each, load))),
    emailed.length > 0 && card("Emailed already", h("ul", {}, emailed)),
  ];
}

// A button that starts a search in the background, then what it does and when it last ran today.
function looker(screen, name, path, about, ran) {
  screen.look = button(name, () => start(path), { kind: "primary", disabled: running() });
  return h("div", { class: "looker" }, screen.look, h("p", {}, about, ran && ` Last done at ${ran}.`));
}

function noPicks(more) {
  const run = h("a", { href: "#/run" }, "go to Run");
  return empty("No picks for today yet", h("p", {}, "To get today's picks, ", run, " and click Run now."), more);
}

// The messages are signed with the name in Your details.
function unsigned() {
  const fix = h("a", { href: "#/details" }, "Add it in Your details");
  return h("p", { class: "intro" }, "Your name is missing from the sign off. ", fix, ".");
}

// A pick as its number, its title, which leads to its Job screen, and its company.
function title(pick) {
  return [`#${pick.number} `, h("a", { href: `#/jobs/${pick.id}` }, pick.title), ` at ${pick.company}`,
    pick.closed && badge("Closed")];
}

function company(pick) {
  return `#${pick.number} ${pick.company}`;
}

// Someone to ask for a referral: their name, linked to their profile, how you know them and the message.
function person(pick, each, load) {
  const name = each.link ? outside(each.link, each.name) : each.name;
  const done = button("Asked", () => noteAsked(pick, each, done, load));
  return h(
    "div",
    { class: "person" },
    h("h3", {}, name, each.position && `, ${each.position}`),
    each.how && h("p", { class: "how" }, each.how),
    draft({ to: each.email, subject: each.email && each.subject, text: each.text }, "message", done),
  );
}

function asked(pick) {
  return pick.asked.length > 0 && h("p", { class: "asked" }, `Asked already: ${pick.asked.join(", ")}`);
}

// Note that you asked someone, who is then not drafted again for the pick.
async function noteAsked(pick, each, done, load) {
  done.disabled = true;
  try {
    await post(`/api/referrals/${pick.id}/asked`, { name: each.name });
  } finally {
    done.disabled = false;
  }
  await load();
  toast(`Noted that you asked ${each.name} for a referral`);
}

// Who to write to, surest first: each address, which a click copies, how sure it is and where it was found. Then the
// recruiters a search found, and searches to find someone yourself.
function whom(each) {
  const known = each.contacts.map((group) => {
    const where = h("span", { class: "found" }, linkify(group.found));
    return h("li", {}, group.addresses.map((address) => copyable(address)), badge(group.sure), where);
  });
  const nobody = h("p", { class: "none" }, each.looked ? "Nobody found." : "Nobody found yet.");
  const people = each.people.map((recruiter, index) => {
    const name = recruiter.link === "#" ? recruiter.name : outside(recruiter.link, recruiter.name);
    return [index > 0 && "; ", name, `, ${recruiter.role}`];
  });
  const searches = each.searches.map((search, index) => [index > 0 && " | ", outside(search.url, search.label)]);
  return [
    h("h3", {}, "Who to write to"),
    known.length > 0 ? h("ul", { class: "contacts" }, known) : nobody,
    people.length > 0 && h("p", {}, "Recruiters found: ", people),
    h("p", { class: "find" }, "Find someone yourself: ", searches),
  ];
}

function email(each, load) {
  const sent = button("Sent", () => noteSent(each, sent, load));
  return [h("h3", {}, "Email"), draft(each, "email", sent)];
}

// Note whom you wrote to about a pick, which then gets no email again. The surest address is filled in.
async function noteSent(each, sent, load) {
  const addresses = await ask({
    title: `Mark the email about #${each.number} as sent?`,
    text: `${each.title} at ${each.company}`,
    field: "Addresses you wrote to",
    value: each.to,
    confirm: "Mark sent",
  });
  if (addresses === null) return;
  sent.disabled = true;
  let noted;
  try {
    noted = await post(`/api/outreach/${each.id}/sent`, { addresses });
  } finally {
    sent.disabled = false;
  }
  await load();
  toast(`Noted that you emailed ${noted.to}`);
}

// Names as they are listed in a sentence, like "#2 Globex, #3 Initech and #4 Hooli".
function listed(names) {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
}
