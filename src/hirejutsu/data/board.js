// Read one native application form and check its original controls on every pass.
([action, pinned]) => {
  if (action === "busy") return Boolean(document.querySelector('[aria-busy="true"], progress'));
  const [original, controls] = pinned;
  const form = document.forms[0];
  if (!form) return null;
  if (document.forms.length !== 1 || document.querySelector(
    "base, iframe, [form], [formaction], [formtarget], [formmethod], [formenctype], [formnovalidate]"
  ) || !form.getAttribute("action")?.trim() || form.method !== "post"
    || (form.target && form.target !== "_self") || typeof form.action !== "string") {
    return { unsafe: true };
  }
  const elements = [...form.elements];
  if (original && (form !== original || controls.length !== elements.length
    || controls.some((control, i) => control !== elements[i]))) {
    return { changed: true };
  }
  const fields = [], invalid = [];
  const url = new URL(form.action);
  if (![url.href, url.pathname + url.search].includes(form.getAttribute("action"))) return { unsafe: true };
  const unknown = { action: form.action, fields: [] };
  const visible = node => node.getClientRects().length && !node.closest("[hidden], [inert], [aria-hidden=true]")
    && node.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  if (form.querySelector("[contenteditable], [role=combobox], input[type=image]")) return unknown;
  let submit;
  const ids = new Set();
  for (const [ref, input] of elements.entries()) {
    if (input.form !== form || !form.contains(input)) return { unsafe: true };
    if (input.matches('button, input[type="submit"]')) {
      const text = (input.tagName === "BUTTON" ? input.textContent : input.value).trim();
      if (submit || input.type !== "submit" || !visible(input)
        || !/^(submit( application)?|apply( now)?)$/i.test(text)) return unknown;
      submit = text;
      continue;
    }
    if (!input.matches("input, textarea") || !visible(input) || input.matches(":disabled")
      || input.readOnly || input.multiple || input.labels?.length !== 1) return unknown;
    if (input.id && ids.has(input.id)) return unknown;
    ids.add(input.id);
    const label = input.labels[0];
    if (!form.contains(label) || !visible(label) || label.control !== input) return unknown;
    const title = label.textContent.trim().replace(/\s+/g, " ");
    if (input.hasAttribute("aria-labelledby") || (input.ariaLabel && input.ariaLabel !== title)) return unknown;
    if (!input.validity.valid || input.getAttribute("aria-invalid") === "true") invalid.push(ref);
    fields.push({
      ref, id: input.id, name: input.name, label: title, input_type: input.type,
      required: input.required || input.getAttribute("aria-required") === "true" || title.endsWith("*"),
      max_length: input.maxLength >= 0 ? input.maxLength : null,
      pattern: input.pattern, accept: input.accept, autocomplete: input.autocomplete,
      value: input.type === "file" ? input.files[0]?.name || "" : input.value.trim(),
    });
  }
  if (!submit) return unknown;
  return { action: form.action, page: location.href, submit, fields, invalid };
}
