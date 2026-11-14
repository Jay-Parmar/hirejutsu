// Schedule: run hirejutsu by itself every morning and check for new jobs every few hours, as hirejutsu schedule
// does, and see how the last runs went.
import { get, post } from "../api.js";
import { ask, button, card, fill, h, head, toast } from "../parts.js";

export async function show(root) {
  const first = await get("/api/schedule");
  const daily = part({
    title: "Daily run",
    does: "Fetches new jobs and picks the best matches for your resume.",
    path: "/api/schedule/daily",
    fields: dailyFields(first.wake),
    gone: "hirejutsu will no longer run by itself every morning.",
    refresh: () => refresh(),
  });
  const watch = part({
    title: "Watch",
    does: "Checks the company career pages for new matching jobs.",
    path: "/api/schedule/watch",
    fields: watchFields(),
    gone: "hirejutsu will no longer check for new jobs every few hours.",
    refresh: () => refresh(),
  });
  const log = h("div", { class: "wide" });
  // What the scheduler knows, at first and after each change. The fields keep what you set in them.
  const showStatus = (data) => {
    daily.update(data.daily);
    watch.update(data.watch);
    fill(log, data.log && logCard(data.log));
  };
  const refresh = async () => showStatus(await get("/api/schedule"));
  fill(root, head("Schedule"), h("div", { class: "columns" }, daily.element, watch.element, log));
  showStatus(first);
}

// The time, weekdays and wake of the daily run, at first as schedule install sets them.
function dailyFields(wakes) {
  const time = h("input", { type: "time", value: "09:00", required: true });
  const weekdays = h("input", { type: "checkbox" });
  const wake = h("input", { type: "checkbox" });
  return {
    elements: [
      h("label", {}, "Time", time),
      h("label", { class: "check" }, weekdays, "Weekdays only"),
      wakes && h("label", { class: "check" }, wake, "Wake the PC to run"),
    ],
    settings: () => ({ time: time.value, weekdays: weekdays.checked, wake: wake.checked }),
  };
}

// The hours between checks and the first and last check of the day, at first as schedule watch sets them.
function watchFields() {
  const every = h("input", { type: "number", min: "1", max: "24", value: "3", required: true });
  const start = h("input", { type: "time", value: "08:00", required: true });
  const end = h("input", { type: "time", value: "21:00", required: true });
  return {
    elements: [h("label", {}, "Every", every, "hours"), h("label", {}, "From", start), h("label", {}, "To", end)],
    settings: () => ({ every: every.value, from: start.value, to: end.value }),
  };
}

// A card for one task the scheduler runs: what it knows about the task, and fields to schedule it, to see what
// that would add and to remove it. path is where the task's routes start.
function part({ title, does, path, fields, gone, refresh }) {
  const status = h("div", {});
  const preview = h("pre", { class: "preview", hidden: true });
  const save = async (event) => {
    event.preventDefault();
    toast((await post(path, fields.settings())).message);
    await refresh();
  };
  const showPreview = async () => {
    preview.textContent = (await get(`${path}/preview?${new URLSearchParams(fields.settings())}`)).preview;
    preview.hidden = false;
  };
  const remove = button("Remove", async () => {
    if (!(await ask({ title: `Remove the ${title.toLowerCase()}?`, text: gone, confirm: "Remove" }))) return;
    toast((await post(`${path}/remove`)).message);
    await refresh();
  });
  const form = h(
    "form",
    { class: "schedule", onSubmit: save },
    h("div", { class: "fields" }, fields.elements),
    h("div", { class: "actions" }, h("button", { type: "submit" }, "Schedule"), button("Preview", showPreview), remove),
  );
  // A preview of what the fields said before would mislead.
  form.addEventListener("input", () => {
    preview.hidden = true;
  });
  return {
    element: card(title, h("p", { class: "about" }, does), status, form, preview),
    update(found) {
      fill(status, rows(found));
      remove.disabled = !found;
    },
  };
}

// The next and last run as the scheduler says them, or that the task is not scheduled.
function rows(found) {
  if (!found) return h("p", { class: "none" }, "Not scheduled.");
  return h("dl", { class: "details" }, found.flatMap(([label, value]) => [h("dt", {}, label), h("dd", {}, value)]));
}

// The end of the newest log, which the runs the scheduler starts write to as they have no window.
function logCard(log) {
  return card("Newest log", h("p", { class: "about" }, log.name), h("pre", { class: "log" }, log.lines.join("\n")));
}
