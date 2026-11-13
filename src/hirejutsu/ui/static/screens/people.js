// People: who you know at the day's picks, with a message to copy asking each to refer you, and noting whom you
// asked.
import { get, post } from "../api.js";
import { button, card, draft, empty, fill, h, head, outside, toast } from "../parts.js";

export async function show(root) {
  const load = async () => {
    const data = await get("/api/referrals");
    fill(root, head("People", data.date, data.count), referrals(data, load));
  };
  await load();
  // People you noted elsewhere, like with hirejutsu referrals asked, show when you come back to the window.
  window.addEventListener("focus", load);
  return () => window.removeEventListener("focus", load);
}

// The picks where you know someone, each with a message to everyone you have not asked yet, then the others.
function referrals(data, load) {
  if (!data.picks.length) return noPicks();
  const known = data.picks.filter((pick) => pick.asks.length || pick.asked.length);
  const nobody = data.picks.filter((pick) => !pick.asks.length && !pick.asked.length);
  return [
    data.connections.count === 0 && card("No LinkedIn connections yet", h("p", {}, data.connections.how)),
    data.search.note && h("p", { class: "intro" }, data.search.note),
    data.unsigned && unsigned(),
    known.map((pick) => card(title(pick), pick.asks.map((each) => person(pick, each, load)), asked(pick))),
    nobody.length > 0 && h("p", { class: "nobody" }, `You know nobody at ${listed(nobody.map(company))}.`),
  ];
}

function noPicks() {
  const run = h("a", { href: "#/run" }, "go to Run");
  return empty("No picks for today yet", h("p", {}, "To get today's picks, ", run, " and click Run now."),
    "Who you know at their companies shows here.");
}

// The messages are signed with the name in Your details.
function unsigned() {
  const fix = h("a", { href: "#/details" }, "Add it in Your details");
  return h("p", { class: "intro" }, "Your name is missing from the sign off. ", fix, ".");
}

// A pick as its number, its title, which leads to its Job screen, and its company.
function title(pick) {
  return [`#${pick.number} `, h("a", { href: `#/jobs/${pick.id}` }, pick.title), ` at ${pick.company}`];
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

// Names as they are listed in a sentence, like "#2 Globex, #3 Initech and #4 Hooli".
function listed(names) {
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
}
