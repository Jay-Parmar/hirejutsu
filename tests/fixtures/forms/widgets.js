// Stand-ins for the widgets on the test pages: react-select on Greenhouse, Lever's place search and
// resume reading, and Ashby's yes and no buttons. The markup they draw copies what the sites show.
(() => {
  // react-select: typing lists the options that contain what was typed, a click picks one.
  function menu(shell, typed) {
    closeMenu(shell);
    const list = document.createElement('div');
    list.className = 'select__menu';
    list.innerHTML = '<div class="select__menu-list" role="listbox"></div>';
    // react-select keeps the focus in the box while an option is clicked.
    list.addEventListener('mousedown', (event) => event.preventDefault());
    for (const text of shell.dataset.options.split('|')) {
      if (!text.toLowerCase().includes(typed.toLowerCase())) continue;
      const option = document.createElement('div');
      option.className = 'select__option';
      option.setAttribute('role', 'option');
      option.textContent = text;
      option.addEventListener('click', () => pick(shell, text));
      list.firstChild.appendChild(option);
    }
    shell.appendChild(list);
  }

  function closeMenu(shell) {
    clearTimeout(shell.timer);
    shell.querySelectorAll('.select__menu').forEach((list) => list.remove());
  }

  function pick(shell, text) {
    const container = shell.querySelector('.select__value-container');
    container.querySelectorAll('.select__placeholder, .select__single-value').forEach((element) => element.remove());
    const value = document.createElement('div');
    value.className = 'select__single-value';
    value.textContent = text;
    container.prepend(value);
    shell.querySelector('input').value = '';
    closeMenu(shell);
  }

  // Lever's place search: each key looks the places up after a pause, a mousedown on one picks it,
  // and leaving the box while the list shows empties it.
  function places(input) {
    const container = input.parentElement.querySelector('.dropdown-container');
    const results = container.querySelector('.dropdown-results');
    results.innerHTML = '';
    input.dataset.places.split('|').forEach((name, index) => {
      if (!name.toLowerCase().startsWith(input.value.toLowerCase())) return;
      const option = document.createElement('div');
      option.className = 'dropdown-location';
      option.id = `location-${index}`;
      option.textContent = name;
      results.appendChild(option);
    });
    container.querySelector('.dropdown-no-results').style.display = results.children.length ? 'none' : 'flex';
  }

  // Lever reads an uploaded resume and then fills in every field you have not touched, with nothing
  // when the resume does not have it.
  const PARSED = { name: 'Asha R. Rao', email: 'asha@example.com' };
  const READ = ['name', 'email', 'phone', 'org', 'location'];

  function readResume(input) {
    const label = input.closest('.application-field');
    label.querySelector('.filename').textContent = input.files[0].name;
    label.querySelector('.resume-upload-working').style.display = '';
    setTimeout(() => {
      for (const name of READ) {
        const field = document.querySelector(`input[name="${name}"]`);
        if (!field.dataset.touched) field.value = PARSED[name] || '';
      }
      label.querySelector('.resume-upload-working').style.display = 'none';
      label.querySelector('.resume-upload-success').style.display = '';
    }, 1500);
  }

  document.addEventListener('input', (event) => {
    const shell = event.target.closest('.select-shell');
    if (shell) {
      // Places come from a server, so they show a moment later.
      const typed = event.target.value;
      clearTimeout(shell.timer);
      shell.timer = setTimeout(() => menu(shell, typed), Number(shell.dataset.delay || 0));
    }
    if (event.target.matches('.location-input')) {
      event.target.parentElement.querySelector('.dropdown-container').style.display = 'flex';
    }
  });

  document.addEventListener('keydown', (event) => {
    const input = event.target;
    if (!input.matches || !input.matches('.location-input')) return;
    clearTimeout(input.timer);
    input.timer = setTimeout(() => places(input), 300);
  });

  document.addEventListener('mousedown', (event) => {
    const place = event.target.closest('.dropdown-location');
    if (!place) return;
    const field = place.closest('.application-field');
    field.querySelector('.location-input').value = place.textContent;
    field.querySelector('#selected-location').value = JSON.stringify({ name: place.textContent });
    field.querySelector('.dropdown-container').style.display = 'none';
  });

  document.addEventListener('focusout', (event) => {
    const shell = event.target.closest('.select-shell');
    if (shell) {
      // react-select forgets what was typed when the box loses focus.
      event.target.value = '';
      closeMenu(shell);
    }
    if (event.target.matches('.location-input')) {
      const container = event.target.parentElement.querySelector('.dropdown-container');
      if (container.style.display !== 'none') {
        event.target.value = '';
        event.target.parentElement.querySelector('#selected-location').value = '';
        container.style.display = 'none';
      }
    }
  });

  document.addEventListener('change', (event) => {
    if (event.target.id === 'resume-upload-input') readResume(event.target);
    else if (event.target.value) event.target.dataset.touched = 'yes';
  });

  document.addEventListener('click', (event) => {
    const option = event.target.closest('.ashby-application-form-input-yesno-option');
    if (option) {
      option.parentElement.querySelectorAll('button').forEach((button) => button.setAttribute('aria-pressed', String(button === option)));
      option.parentElement.querySelector('input').checked = option.dataset.option === 'yes';
    }
    if (event.target.closest('button[type="submit"], #btn-submit, .ashby-application-form-submit-button')) {
      document.body.dataset.submitted = 'clicked';
    }
  });

  // Nothing on these pages is ever sent.
  document.addEventListener('submit', (event) => {
    event.preventDefault();
    document.body.dataset.submitted = 'sent';
  });
})();
