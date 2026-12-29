// Reads Greenhouse, Lever and Ashby application forms for hirejutsu, see browser.py. Run as
// frame.evaluate(script, [action, argument]). Like workday.js it never changes what a form holds. It
// only marks elements with data-hirejutsu-* attributes so browser.py can click and type into them.
([action, argument]) => {
  // The form on Greenhouse and Lever, and on Ashby.
  const FORM = '#application-form, .ashby-application-form-container';
  // The box around one question: on Greenhouse, the two parts of its phone box and its voluntary
  // questions, then on Lever with its box for anything else to add, and on Ashby.
  const BOX = [
    '.field-wrapper', '.phone-input__country', '.phone-input__phone', '.eeoc__question__wrapper',
    '.application-question', '.application-additional', '[data-field-path]',
  ].join(', ');
  // Where the title of a question is, the first of these that a box has.
  const TITLES = [
    '.application-label .text', '.application-label', '.ashby-application-form-question-title', 'legend', 'label',
  ];
  const CONTROL = 'input:not([type="hidden"]):not([type="button"]):not([type="submit"]), textarea, select';
  const CHOICE = 'input[type="radio"], input[type="checkbox"]';
  // Boxes that list matching options as you type: react-select on Greenhouse and Lever's place search.
  const SEARCH = '[role="combobox"], .location-input';
  // Ashby asks yes or no with two buttons.
  const YES_NO = '.ashby-application-form-input-yesno';
  const OPTIONS = '[role="option"], .select__option, .dropdown-location';
  // Widgets of their own inside a box, like the country list of Greenhouse's phone number.
  const OTHER = '.iti__dropdown-content';
  // Lever shows this while it reads an uploaded resume to fill in the form.
  const BUSY = '.resume-upload-working';
  // A file name a box shows once a file is uploaded.
  const FILE_NAME = /[^\s/\\:]+\.(pdf|docx?|txt|rtf|odt)\b/i;

  const shown = (element) => element.getClientRects().length > 0;
  // Lever marks required questions with a star of its own.
  const clean = (text) => (text || '').replace(/[*\u2731]/g, '').replace(/\s+/g, ' ').trim();
  const unmark = (name) => document.querySelectorAll(`[${name}]`).forEach((element) => element.removeAttribute(name));
  const labelFor = (element) => element.id && document.querySelector(`label[for="${CSS.escape(element.id)}"]`);
  // The elements of a box that match selector, leaving out widgets of their own.
  const within = (box, selector) => [...box.querySelectorAll(selector)].filter((element) => !element.closest(OTHER));
  // What the page calls a control. Radio buttons and check boxes share a name and have an id each.
  const namesOf = (element) => [element.matches(CHOICE) ? '' : element.id, element.getAttribute('name')];

  // The title of a box: what its group is labelled by, else the first title it has.
  function titleOf(box) {
    const group = box.querySelector('[role="group"][aria-labelledby]');
    const named = group && document.getElementById(group.getAttribute('aria-labelledby'));
    if (named) return named;
    for (const selector of TITLES) {
      const found = box.querySelector(selector);
      if (found) return found;
    }
    return null;
  }

  // The radio buttons, check boxes or yes and no buttons of a box, with their text and whether they are on.
  function choices(box) {
    const yesNo = box.querySelector(YES_NO);
    if (yesNo) {
      return [...yesNo.querySelectorAll('button')].map((button) => ({
        target: button, text: clean(button.textContent), on: button.getAttribute('aria-pressed') === 'true',
      }));
    }
    return within(box, CHOICE).map((input) => {
      const label = labelFor(input) || input.closest('label');
      return { target: label || input, text: clean(label ? label.textContent : input.value), on: input.checked };
    });
  }

  function kindOf(box) {
    if (within(box, 'input[type="password"]').length) return 'other';
    if (within(box, 'input[type="file"]').length) return 'file';
    if (box.querySelector(YES_NO) || within(box, 'input[type="radio"]').length) return 'radio';
    if (within(box, `select, ${SEARCH}`).length) return 'select';
    const boxes = within(box, 'input[type="checkbox"]').length;
    if (boxes) return boxes === 1 ? 'checkbox' : 'checkboxes';
    if (within(box, 'textarea').length) return 'textarea';
    if (within(box, CONTROL).length) return 'text';
    return 'other';
  }

  // The element to type in, choose from or upload to.
  function controlOf(box, kind) {
    if (kind === 'file') return within(box, 'input[type="file"]')[0];
    if (kind === 'select') return within(box, `select, ${SEARCH}`)[0];
    return within(box, CONTROL)[0];
  }

  function valueOf(box, kind, control) {
    if (kind === 'file') {
      const named = box.textContent.match(FILE_NAME);
      return control.files.length ? control.files[0].name : named ? named[0] : '';
    }
    if (kind === 'radio' || kind === 'checkbox' || kind === 'checkboxes') {
      return choices(box).filter((choice) => choice.on).map((choice) => choice.text).join(', ');
    }
    if (control.tagName === 'SELECT') return control.value ? clean(control.selectedOptions[0].textContent) : '';
    // react-select shows what was picked next to the box you type in.
    const picked = [...box.querySelectorAll('.select__single-value, .select__multi-value__label')];
    return picked.length ? picked.map((item) => clean(item.textContent)).join(', ') : control.value.trim();
  }

  function required(box, title) {
    if (box.querySelector('[required], [aria-required="true"]')) return true;
    // Ashby marks the title of a required question with a class.
    return title !== null && (/[*\u2731]/.test(title.textContent) || /(^|\s)_required_/.test(title.className));
  }

  function sectionOf(box) {
    const section = box.closest('.eeoc__container, .section, .ashby-application-form-section-container');
    const heading = section && section.querySelector('h2, h3, h4');
    return clean(heading ? heading.textContent : '');
  }

  function optionsOf(box, kind, control) {
    if (kind === 'radio' || kind === 'checkboxes') return choices(box).map((choice) => choice.text);
    // A dropdown starts with a choice like Select ... that has no value.
    if (control && control.tagName === 'SELECT') {
      return [...control.options].filter((option) => option.value).map((option) => clean(option.textContent));
    }
    return [];
  }

  function fields() {
    unmark('data-hirejutsu-field');
    unmark('data-hirejutsu-control');
    const boxes = [...document.querySelectorAll(BOX)].filter(
      (box) => box.closest(FORM) && !box.parentElement.closest(BOX) && shown(box),
    );
    const found = [];
    for (const box of boxes) {
      const kind = kindOf(box);
      // A box with nothing to fill in, like Lever's Apply with LinkedIn button.
      if (kind === 'other') continue;
      const ref = found.length;
      const control = controlOf(box, kind);
      box.setAttribute('data-hirejutsu-field', ref);
      if (control) control.setAttribute('data-hirejutsu-control', ref);
      const title = titleOf(box);
      const names = [box.getAttribute('data-field-path'), ...within(box, CONTROL).flatMap(namesOf)];
      found.push({
        ref,
        ids: [...new Set(names.filter(Boolean))],
        // Lever's box for anything else to add only says what it is for inside it.
        label: clean(title ? title.textContent : control && control.getAttribute('placeholder')),
        kind,
        value: valueOf(box, kind, control),
        required: required(box, title),
        section: sectionOf(box),
        entry: 0,
        options: optionsOf(box, kind, control),
        max_length: control?.maxLength >= 0 ? control.maxLength : null,
        input_type: control?.type || '',
      });
    }
    return found;
  }

  // The options the box of a field lists as you type, marked so one can be clicked. A page can draw the
  // list outside the box, so when the box shows none, every option the page shows counts.
  function options(ref) {
    unmark('data-hirejutsu-option');
    const listed = (root) => within(root, OPTIONS).filter(shown);
    const box = document.querySelector(`[data-hirejutsu-field="${ref}"]`);
    const own = box ? listed(box) : [];
    return (own.length ? own : listed(document)).map((option, index) => {
      option.setAttribute('data-hirejutsu-option', index);
      return clean(option.textContent);
    });
  }

  // The radio buttons, check boxes or yes and no buttons of a field, marked where a person would click them.
  function choicesOf(ref) {
    unmark('data-hirejutsu-choice');
    const box = document.querySelector(`[data-hirejutsu-field="${ref}"]`);
    return (box ? choices(box) : []).map((choice, index) => {
      choice.target.setAttribute('data-hirejutsu-choice', index);
      return choice.text;
    });
  }

  const busy = () => [...document.querySelectorAll(BUSY)].some(shown);

  const actions = { fields, options, choices: choicesOf, busy };
  return actions[action](argument);
}
