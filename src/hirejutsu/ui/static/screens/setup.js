// Setup: a new user's first steps, from the resume to the first picks.
import { get, post } from "../api.js";
import { icon } from "../icons.js";
import { ask, button, card, changes, fill, h, head, mistakes, toast } from "../parts.js";
import { group as detailsGroup } from "./details.js";
import { group as settingsGroup } from "./settings.js";

// Each step: its name in the address, its title, and what shows it.
const STEPS = [
  ["resume", "Your resume", resumeStep],
  ["search", "What you are looking for", searchStep],
  ["details", "Your details", detailsStep],
  ["done", "Your first picks", doneStep],
];
// The resumes hirejutsu reads, and the largest the setup takes, in bytes.
const KINDS = /\.(pdf|docx|txt|md)$/i;
const LARGEST = 5_000_000;

export async function show(root, { query, protect }) {
  root.classList.add("setup");
  const index = Math.max(0, STEPS.findIndex(([name]) => name === query.get("step")));
  const content = await STEPS[index][2](protect);
  fill(root, head("Set up hirejutsu", `Step ${index + 1} of ${STEPS.length}`), progress(index), content);
}

// The steps, with the one you are on marked.
function progress(index) {
  const steps = STEPS.map(([, title], place) => {
    const state = place === index ? "current" : place < index ? "done" : null;
    return h("li", { class: state, "aria-current": place === index ? "step" : null }, title);
  });
  return h("ol", { class: "steps" }, steps);
}

// Go to a step by its name.
function go(name) {
  location.hash = name === STEPS[0][0] ? "#/setup" : `#/setup?step=${name}`;
}

// Back to a step, and on to the next one with the form's submit button.
function steps(back, next = "Next") {
  return h(
    "div",
    { class: "actions step-buttons" },
    back && button("Back", () => go(back)),
    h("button", { type: "submit", class: "primary" }, next),
  );
}

// Choose your resume. hirejutsu keeps a copy in the data folder and shows what it read from it.
async function resumeStep() {
  const data = await get("/api/setup");
  const read = h("div", { class: "read" }, readOut(data.resume));
  const wrong = h("p", { class: "wrong", role: "alert" });
  const next = h("button", { type: "submit", class: "primary", disabled: !data.resume.read }, "Next");
  const picker = h("input", { type: "file", accept: ".pdf,.docx,.txt,.md", hidden: true });
  const choose = button(data.resume.read ? "Choose another file" : "Choose your resume", () => picker.click(), {
    kind: data.resume.read ? null : "primary",
  });
  const drop = h("div", { class: "resume-drop" }, icon("upload"),
    h("strong", {}, "Drop your resume here"), h("span", { class: "hint" }, "PDF, DOCX, TXT or Markdown up to 5 MB"),
    choose, picker);
  async function accept(file) {
    if (!file || choose.disabled) return;
    const canContinue = !next.disabled;
    choose.disabled = true;
    next.disabled = true;
    drop.setAttribute("aria-busy", "true");
    let resume;
    try {
      resume = await upload(file, wrong);
    } finally {
      drop.removeAttribute("aria-busy");
      choose.disabled = false;
      next.disabled = !canContinue && !resume;
    }
    if (!resume) return;
    if (data.needed || data.step) progressSaved({ step: "search" });
    fill(read, readOut(resume));
    choose.textContent = "Choose another file";
    choose.classList.remove("primary");
    next.focus();
  }
  picker.addEventListener("change", () => {
    accept(picker.files[0]);
    picker.value = "";
  });
  drop.addEventListener("dragover", (event) => {
    event.preventDefault();
    drop.classList.add("dragging");
  });
  drop.addEventListener("dragleave", (event) => {
    if (!drop.contains(event.relatedTarget)) drop.classList.remove("dragging");
  });
  drop.addEventListener("drop", (event) => {
    event.preventDefault();
    drop.classList.remove("dragging");
    const files = event.dataTransfer.files;
    if (files.length === 1) accept(files[0]);
    else wrong.textContent = "Drop one resume at a time.";
  });
  const form = h(
    "form",
    {},
    card(
      "Your resume",
      h("p", { class: "about" }, "Check the skills, job titles and experience hirejutsu finds before setting up your search."),
      drop,
      wrong,
      read,
      h("p", { class: "resume-folder" }, "Your local resume folder ", h("code", {}, data.folder)),
    ),
    h("div", { class: "actions step-buttons" }, next),
  );
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!next.disabled) go("search");
  });
  return form;
}

// What was read from the resume, or why it can't be read.
function readOut(resume) {
  if (!resume.read) return resume.problem && h("p", { class: "wrong" }, resume.problem);
  const none = "none found";
  return [
    h("p", {}, h("strong", {}, `Read ${resume.name}`)),
    /\.(txt|md)$/i.test(resume.name) && h("p", { class: "hint" },
      "This file works for job matching. Add a PDF or DOCX resume to upload it to application forms."),
    h(
      "dl",
      { class: "details" },
      h("dt", {}, `Skills (${resume.skills.length})`),
      h("dd", {}, resume.skills.join(", ") || none),
      h("dt", {}, "Titles"),
      h("dd", {}, resume.titles.join(", ") || none),
      h("dt", {}, "Years of experience"),
      h("dd", {}, resume.years === null ? none : String(resume.years)),
    ),
    resume.skills.length < 5 && h("p", { class: "hint" }, "Few skills were found. Add yours in the next step."),
  ];
}

// Send the resume you chose, asking first when the data folder has a different file of its name. It gives what
// was read from it, or null with what is wrong in wrong.
async function upload(file, wrong) {
  wrong.textContent = "";
  if (!file) return null;
  if (!KINDS.test(file.name)) wrong.textContent = "Choose a .pdf, .docx, .txt or .md file";
  else if (file.size > LARGEST) wrong.textContent = "That file is over 5 MB. Choose a smaller one.";
  if (wrong.textContent) return null;
  try {
    const sent = { name: file.name, data: await base64(file) };
    let answer = await post("/api/setup/resume", sent, { quiet: true });
    if (answer.exists) {
      const text = `The data folder already has a different ${answer.exists}.`;
      if (!(await ask({ title: `Replace ${answer.exists}?`, text, confirm: "Replace" }))) return null;
      answer = await post("/api/setup/resume", { ...sent, replace: true }, { quiet: true });
    }
    toast(`Read ${answer.name}`);
    return answer;
  } catch (error) {
    wrong.textContent = error.message;
    return null;
  }
}

// A file as base64 text, which is how a request carries it.
function base64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.slice(reader.result.indexOf(",") + 1));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

// What you are looking for: the first group of Settings. Next saves it, which starts config.yaml when there is none.
async function searchStep(protect) {
  const [settings, setup] = await Promise.all([get("/api/settings"), get("/api/setup")]);
  const form = h("form", { novalidate: true }, settingsGroup(settings.groups[0]), steps("resume"));
  // What the resume gives when the boxes are left empty.
  const { titles, years } = setup.resume;
  if (titles && titles.length) form.querySelector('[name="profile.titles"]').placeholder = titles.join(", ");
  if (years) form.querySelector('[name="profile.years"]').placeholder = String(years);
  saveStep(form, protect, "/api/settings", "details");
  return form;
}

// Your details for forms and emails, the ones every form asks for. New ones start from what your resume says, as
// hirejutsu applicant --edit does.
async function detailsStep(protect) {
  const data = await get("/api/details");
  const [you, , links] = data.groups;
  const form = h(
    "form",
    { novalidate: true },
    h("p", { class: "intro" }, "Application forms and the emails hirejutsu drafts use these. Your details has the "
      + "rest: your address, jobs, schools and answers to common questions."),
    detailsGroup(you),
    detailsGroup(links),
    steps("search"),
  );
  for (const [key, value] of Object.entries(data.found)) {
    const box = form.querySelector(`[name="${key}"]`);
    if (box) box.value = value;
  }
  saveStep(form, protect, "/api/details", "done");
  return form;
}

function progressSaved(detail) {
  window.dispatchEvent(new CustomEvent("setup-progress", { detail }));
}

function saveStep(form, protect, endpoint, next) {
  const initial = JSON.stringify(changes(form));
  let saved = false;
  protect(() => !saved && JSON.stringify(changes(form)) !== initial);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (form.inert) return;
    form.inert = true;
    try {
      const answer = await post(endpoint, { values: changes(form) });
      if (!form.isConnected) return;
      form.inert = false;
      if (mistakes(form, answer.errors || {})) return;
      form.inert = true;
      progressSaved(await post("/api/setup/progress", { step: next }));
      saved = true;
      if (form.isConnected) go(next);
    } finally {
      form.inert = false;
    }
  });
}

// How to get your first picks: a run, from the Run screen.
function doneStep() {
  const run = () => {
    location.hash = "#/run";
  };
  const buttons = [button("Back", () => go("details")), button("Go to Run", run, { kind: "primary" })];
  return [
    card(
      "Your first picks",
      h("p", {}, "hirejutsu is set up. To fetch jobs and pick the day's best, go to Run and click Run now. The picks "
        + "show on Today once the run ends."),
      h("p", {}, "To get them every morning, set up the daily run on ", h("a", { href: "#/schedule" }, "Schedule"),
        "."),
      h("p", {}, "Settings and Your details change what you set here, any time."),
    ),
    h("div", { class: "actions step-buttons" }, buttons),
  ];
}
