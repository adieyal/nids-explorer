(() => {
  let dispose = () => {};
  function initLookup() {
  dispose();
  const form = document.querySelector('.lookup-form');
  const input = document.querySelector('#identifier');
  const kind = document.querySelector('#lookup-kind');
  const list = document.querySelector('#lookup-suggestions');
  const status = document.querySelector('#lookup-status');
  if (!(form instanceof HTMLFormElement) || !(input instanceof HTMLInputElement) ||
      !(kind instanceof HTMLSelectElement) || !(list instanceof HTMLUListElement) || !status) return;

  /** @typedef {{identifier: number, label: string, detail: string}} Suggestion */
  /** @type {Suggestion[]} */
  let matches = [];
  /** @type {AbortController | null} */
  let controller = null;
  /** @type {number | undefined} */
  let timer;
  let generation = 0;
  let active = -1;

  function cancel() {
    window.clearTimeout(timer);
    controller?.abort();
    generation += 1;
  }

  function hide() {
    cancel();
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    matches = [];
    active = -1;
    status.textContent = '';
  }

  function message(text) {
    const item = document.createElement('li');
    item.className = 'lookup-message';
    item.setAttribute('role', 'presentation');
    item.textContent = text;
    list.replaceChildren(item);
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    status.textContent = text;
  }

  function choose(index) {
    const match = matches[index];
    if (!match) return;
    input.value = String(match.identifier);
    hide();
    form.requestSubmit();
  }

  function activate(index) {
    active = index;
    const options = list.querySelectorAll('[role="option"]');
    options.forEach((option, position) => option.setAttribute('aria-selected', String(position === active)));
    const option = options[active];
    if (option) {
      input.setAttribute('aria-activedescendant', option.id);
      option.scrollIntoView({block: 'nearest'});
    }
  }

  async function search(token, prefix) {
    controller = new AbortController();
    const params = new URLSearchParams({q: prefix, kind: kind.value, wave: String(new FormData(form).get('wave') || '4')});
    try {
      const response = await fetch('/lookup/suggestions?' + params, {signal: controller.signal});
      if (!response.ok) throw new Error('Suggestions unavailable');
      /** @type {Suggestion[]} */
      const results = await response.json();
      if (token !== generation || document.activeElement !== input) return;
      matches = results;
      if (!results.length) {
        message('No matching ' + (kind.value === 'person' ? 'person IDs.' : 'household IDs in this wave.'));
        return;
      }
      const items = results.map((result, index) => {
        const item = document.createElement('li');
        item.setAttribute('role', 'presentation');
        const option = document.createElement('button');
        option.type = 'button';
        option.className = 'lookup-option';
        option.id = 'lookup-option-' + index;
        option.tabIndex = -1;
        option.setAttribute('role', 'option');
        option.setAttribute('aria-selected', 'false');
        const label = document.createElement('strong');
        label.textContent = result.label;
        const detail = document.createElement('span');
        detail.textContent = result.detail;
        option.append(label, detail);
        option.addEventListener('click', () => choose(index));
        item.append(option);
        return item;
      });
      list.replaceChildren(...items);
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
      status.textContent = results.length + ' suggestions. Use up and down arrow keys, then Enter to open.';
    } catch (error) {
      if (token !== generation || error.name === 'AbortError' || document.activeElement !== input) return;
      message('Suggestions unavailable. Enter a complete ID to open the record.');
    }
  }

  function schedule() {
    hide();
    const prefix = input.value.trim();
    if (!/^[0-9]{2,16}$/.test(prefix)) return;
    const token = generation;
    timer = window.setTimeout(() => search(token, prefix), 160);
  }

  dispose = hide;
  input.addEventListener('input', schedule);
  input.addEventListener('focus', schedule);
  kind.addEventListener('change', () => { input.focus(); schedule(); });
  input.addEventListener('blur', (event) => {
    if (!(event.relatedTarget instanceof Node) || !list.contains(event.relatedTarget)) hide();
  });
  list.addEventListener('focusout', (event) => {
    if (event.relatedTarget !== input && (!(event.relatedTarget instanceof Node) || !list.contains(event.relatedTarget))) hide();
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') { hide(); event.preventDefault(); return; }
    if (list.hidden || !matches.length) return;
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      activate((active + 1) % matches.length);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      activate(active <= 0 ? matches.length - 1 : active - 1);
    } else if (event.key === 'Enter' && active >= 0) {
      event.preventDefault();
      choose(active);
    } else if (event.key === 'Tab') {
      hide();
    }
  });
  }
  initLookup();
  document.addEventListener("nids:navigate", initLookup);
})();
