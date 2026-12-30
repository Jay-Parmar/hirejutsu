// Practice stays in the app until the user chooses to write a full prep pack.
import { get } from "../api.js";
import { card, fill, h } from "../parts.js";

export async function practice(id, made) {
  const content = h("div", {}, "Reading the saved job and resume...");
  const panel = card("Interview practice", content);
  panel.tabIndex = -1;
  made.put("practice", panel);
  panel.focus({ preventScroll: true });
  panel.scrollIntoView({ block: "nearest" });
  let data;
  try {
    data = await get(`/api/jobs/${id}/practice`, { quiet: true });
  } catch (error) {
    fill(content, h("p", { role: "alert" }, error.message));
    return;
  }
  const { sessions, examples, gaps, source } = data;
  const selector = h("select", { "aria-label": "Practice round" }, sessions.map((item, index) => {
    const date = item.starts_at ? new Date(item.starts_at).toLocaleString(undefined,
      { dateStyle: "medium", timeStyle: "short" }) : "";
    return h("option", { value: index }, item.name, date && " · ", date);
  }));
  const prompts = h("div");
  const sets = sessions.map(questions);
  selector.addEventListener("change", () => fill(prompts, sets[selector.value]));
  fill(prompts, sets[0]);
  fill(content, h("div", { class: "practice-layout" },
    h("div", {}, selector, prompts, h("a", { href: `#/pipeline/${id}` }, "Manage interview rounds")),
    h("div", { class: "practice-evidence" },
      h("h3", {}, "Check your examples"), h("p", {}, source),
      examples.map(([skill, line]) => h("p", {}, h("strong", {}, skill), " · ", line)),
      gaps.length > 0 && h("h3", {}, "Missing from this resume"),
      gaps.length > 0 && h("p", {}, gaps.join(", ")))));
}

function questions(session) {
  const count = h("p", { role: "status" });
  const list = h("div", { class: "practice-questions" }, session.questions.map((question) =>
    h("label", {}, h("input", { type: "checkbox" }), h("span", {}, question))));
  const update = () => {
    const done = list.querySelectorAll(":checked").length;
    count.textContent = `${done} of ${session.questions.length} rehearsed this visit`;
  };
  list.addEventListener("change", update);
  update();
  return h("div", {}, list, count);
}
