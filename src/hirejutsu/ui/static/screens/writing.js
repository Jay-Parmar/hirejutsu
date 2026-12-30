// One approval applies to one unanswered question in the open application.
import { get, post } from "../api.js";
import { ask, button, fill, h } from "../parts.js";

export function reviewAnswers(item) {
  const path = `/api/applications/${item.id}/writing`;
  const body = h("div", { class: "answer-body" });
  const message = h("p", { role: "status" });
  const reload = button("Reload", load);
  const close = button("Close", leave);
  const dialog = h("dialog", { class: "answer-review", "aria-labelledby": "answer-heading" },
    h("div", { class: "answer-header" },
      h("div", {}, h("h2", { id: "answer-heading" }, "Review answers"),
        h("p", {}, `${item.title} at ${item.company}`)),
      h("div", { class: "question-tools" }, reload, close)),
    message, body);
  let editors = [];
  const discard = () => !editors.some((editor) => editor.changed()) || ask({
    title: "Discard your edits?",
    text: "Edits to answers you have not approved will be lost.",
    confirm: "Discard changes",
  });
  async function leave() {
    if (!close.disabled && await discard()) dialog.close();
  }
  async function load() {
    if (reload.disabled || !(await discard())) return;
    reload.disabled = true;
    body.inert = true;
    message.textContent = "Loading answers...";
    try {
      const data = await get(path, { quiet: true });
      if (!dialog.open) return;
      if (!data.fields?.length) {
        editors = [];
        fill(body);
        message.textContent = "No writing questions here. Complete any remaining fields in the application browser.";
        return;
      }
      if (data.job !== item.id) throw new Error("The posting changed. Close this window and check the job.");
      message.textContent = data.running
        ? "Check each answer before using it. Review the form and submit it yourself in the application browser."
        : "The application is closed. Open the form again and reload to use an answer.";
      editors = data.fields.map((field, index) => editor(field, index, data, approve, forget));
      fill(body,
        data.context.skills.length > 0 && h("p", { class: "answer-skills" }, h("strong", {}, "Relevant skills"),
          data.context.skills.join(", ")),
        editors.map((answer) => answer.node));
      body.scrollTop = 0;
    } catch (error) {
      message.textContent = error.message;
    } finally {
      body.inert = false;
      reload.disabled = false;
    }
  }
  async function approve(values) {
    reload.disabled = close.disabled = true;
    body.inert = true;
    try {
      const result = await post(path, values, { quiet: true });
      if (!result.approved) throw new Error("Could not approve this answer. Check the form and reload.");
    } finally {
      body.inert = false;
      reload.disabled = close.disabled = false;
    }
  }
  async function forget(field) {
    if (!await ask({
      title: "Forget this suggestion?",
      text: "This removes the saved answer for matching questions. Earlier form answers stay in place.",
      confirm: "Forget",
    }) || !await discard()) return;
    reload.disabled = close.disabled = true;
    body.inert = true;
    try {
      await post(`${path}/forget`, { rev: field.rev }, { quiet: true });
      editors = [];
      fill(body);
    } catch (error) {
      message.textContent = error.message;
      return;
    } finally {
      body.inert = false;
      reload.disabled = close.disabled = false;
    }
    await load();
  }
  dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    leave();
  });
  dialog.addEventListener("close", () => dialog.remove(), { once: true });
  document.body.append(dialog);
  dialog.showModal();
  load();
}

function editor(field, index, data, approve, forget) {
  const name = `answer-${index}`;
  const box = h("textarea", { id: name, rows: 5, "aria-describedby": `${name}-count`,
    placeholder: "Write an answer or reload to check for a draft." });
  box.value = field.text || "";
  const counter = h("span", { id: `${name}-count`, class: "answer-count" });
  const selected = field.evidence || [];
  const examples = data.context.bullets.map((text, i) => {
    const choice = h("input", { type: "checkbox", checked: selected.includes(i + 1) });
    return h("label", {}, choice, h("span", {}, h("strong", {}, `${i + 1}. `), text));
  });
  const evidence = h("fieldset", {}, h("legend", {}, "Supporting examples"), examples);
  const remember = h("input", { type: "checkbox" });
  const reuse = h("label", { class: "answer-reuse" }, remember, h("span", {}, field.remembered
    ? "Save my edits for matching questions on this device"
    : "Save this answer for matching questions on this device"));
  const suggestion = h("div", { class: "answer-suggestion" },
    h("span", {}, "Saved suggestion. Review it for this application."),
    button("Forget suggestion", () => forget(field)));
  const values = () => ({
    rev: field.rev, text: box.value.trim(),
    evidence: examples.flatMap((label, i) => label.firstChild.checked ? [i + 1] : []),
    ...(remember.checked ? { remember: true } : {}),
  });
  const initial = JSON.stringify(values());
  const status = h("p", { role: "status", class: "answer-status" });
  const content = h("div", { class: "answer-content" },
    h("div", {}, field.remembered && suggestion, box, counter, field.can_remember && data.running && reuse),
    examples.length > 0 && evidence);
  let approved = Boolean(field.approved);
  const action = h("span");
  const use = button(action, async () => {
    if (use.disabled) return;
    use.disabled = true;
    status.textContent = "Approving...";
    try {
      await approve(values());
      approved = true;
      refresh();
    } catch (error) {
      refresh();
      status.textContent = error.message;
    }
  }, { kind: "primary", icon: "check" });
  const skip = button("Leave blank", () => {
    content.hidden = !content.hidden;
    skip.textContent = content.hidden ? "Edit answer" : "Leave blank";
    refresh();
    if (!content.hidden) box.focus();
  });
  const node = h("section", { class: "answer-field" },
    h("label", { for: name }, field.label), content,
    h("div", { class: "answer-controls" }, status, skip, use));
  function refresh() {
    const long = box.value.length > field.limit;
    box.setAttribute("aria-invalid", String(long));
    counter.textContent = `${box.value.length} / ${field.limit} characters`;
    use.hidden = content.hidden || approved;
    action.textContent = remember.checked ? "Use and save" : "Use once";
    suggestion.hidden = reuse.hidden = approved;
    use.disabled = !data.running || long || !box.value.trim() || approved;
    skip.hidden = approved;
    box.readOnly = evidence.disabled = approved;
    node.classList.toggle("approved", approved);
    if (approved) status.textContent = remember.checked
      ? "Approved for this form and saved for review on matching questions."
      : "Approved for this form. Check the answer in the browser.";
    else if (content.hidden) status.textContent = "Left for manual review. No answer sent.";
    else status.textContent = long ? "Shorten this answer before using it." : "";
  }
  box.addEventListener("input", refresh);
  remember.addEventListener("change", refresh);
  refresh();
  return { node, changed: () => !approved && JSON.stringify(values()) !== initial };
}
