const WIDTHS_KEY = 'loot-forge-column-widths-v1';
const HIDDEN_KEY = 'loot-forge-hidden-columns-v1';
const MIN_WIDTH = 48;
const MAX_WIDTH = 1200;
const KEYBOARD_STEP = 16;

export function enableTableColumns(table, resetButton, menu) {
  const scrollContainer = table.parentElement;
  const group = document.createElement('colgroup');
  const visibilityStyle = document.createElement('style');
  const options = menu.querySelector('.show-columns-options');
  const columns = Array.from(table.tHead.rows[0].cells, (header) => {
    const col = document.createElement('col');
    group.append(col);
    return { header, col, key: header.dataset.sort || 'actions' };
  });
  table.insertBefore(group, table.tHead);
  table.before(visibilityStyle);

  let defaultWidths;
  let widths;
  let drag;
  const hidden = new Set();

  function measureWidths() {
    return Object.fromEntries(columns.map(({ header, key }) => [
      key, Math.round(header.getBoundingClientRect().width) || defaultWidths?.[key] || MIN_WIDTH,
    ]));
  }

  function updateHandle(column, width) {
    column.handle?.setAttribute('aria-valuenow', width);
  }

  function setWidths(nextWidths) {
    widths = nextWidths;
    for (const column of columns) {
      const width = widths[column.key];
      column.col.style.width = width + 'px';
      updateHandle(column, width);
    }
    updateTableWidth();
    table.classList.add('has-column-widths');
    resetButton.disabled = false;
  }

  function updateTableWidth() {
    if (!widths) return;
    const visibleWidth = columns.reduce((total, { key }) => hidden.has(key) ? total : total + widths[key], 0);
    table.style.width = visibleWidth + 'px';
  }

  function updateVisibility() {
    const hiddenPositions = [];
    for (const [index, column] of columns.entries()) {
      const isHidden = hidden.has(column.key);
      column.checkbox.checked = !isHidden;
      column.checkbox.disabled = !isHidden && hidden.size === columns.length - 1;
      if (isHidden) hiddenPositions.push(':nth-child(' + (index + 1) + ')');
    }
    // Styling by position also covers rows added by pagination, filters and imports.
    const positions = hiddenPositions.join(', ');
    visibilityStyle.textContent = positions
      ? '#loot-table > :is(thead, tbody) > tr > :is(' + positions + '), ' +
        '#loot-table > colgroup > :is(' + positions + ') { display: none; }'
      : '';
    updateTableWidth();
    if (!widths) {
      const measured = measureWidths();
      for (const column of columns) updateHandle(column, measured[column.key]);
    }
  }

  function resizeColumn(column, desiredWidth, startingWidth) {
    const width = Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, desiredWidth));
    if (width === (widths?.[column.key] ?? startingWidth)) return false;
    if (!widths) setWidths(measureWidths());
    widths[column.key] = width;
    column.col.style.width = width + 'px';
    updateTableWidth();
    updateHandle(column, width);
    return true;
  }

  function saveWidths() {
    try {
      if (widths) window.localStorage.setItem(WIDTHS_KEY, JSON.stringify(widths));
      else window.localStorage.removeItem(WIDTHS_KEY);
    } catch {
      // Resizing still works if browser preferences can't be saved.
    }
  }

  function resetWidths() {
    widths = undefined;
    table.classList.remove('has-column-widths');
    table.style.removeProperty('width');
    for (const { col } of columns) col.style.removeProperty('width');
    resetButton.disabled = true;
    saveWidths();
    const measured = measureWidths();
    for (const column of columns) updateHandle(column, measured[column.key]);
  }

  for (const column of columns) {
    const { header, key } = column;
    const title = header.textContent.trim() || 'Actions';
    const option = document.createElement('label');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    option.append(checkbox, title);
    options.append(option);
    column.checkbox = checkbox;
    checkbox.addEventListener('change', () => {
      if (checkbox.checked) hidden.delete(key);
      else hidden.add(key);
      updateVisibility();
      try {
        window.localStorage.setItem(HIDDEN_KEY, JSON.stringify([...hidden]));
      } catch {
        // Visibility still works if browser preferences can't be saved.
      }
    });

    if (!header.dataset.sort) continue;
    const label = document.createElement('span');
    label.className = 'column-label';
    label.textContent = title;
    label.title = title;
    header.setAttribute('aria-label', title);

    const handle = document.createElement('span');
    handle.className = 'column-resize-handle';
    handle.title = 'Drag to resize ' + title;
    handle.tabIndex = 0;
    handle.setAttribute('role', 'separator');
    handle.setAttribute('aria-label', 'Resize ' + title);
    handle.setAttribute('aria-orientation', 'vertical');
    handle.setAttribute('aria-valuemin', MIN_WIDTH);
    handle.setAttribute('aria-valuemax', MAX_WIDTH);
    column.handle = handle;
    header.replaceChildren(label, handle);

    const columnWidth = () => widths?.[key] ?? Math.round(header.getBoundingClientRect().width);
    handle.addEventListener('focus', () => updateHandle(column, columnWidth()));
    handle.addEventListener('pointerdown', (event) => {
      if (drag || event.button !== 0 || !event.isPrimary) return;
      event.preventDefault();
      handle.focus({ preventScroll: true });
      handle.setPointerCapture(event.pointerId);
      drag = {
        pointerId: event.pointerId,
        x: event.clientX + scrollContainer.scrollLeft,
        width: columnWidth(),
        changed: false,
      };
    });
    handle.addEventListener('pointermove', (event) => {
      if (event.pointerId !== drag?.pointerId) return;
      const distance = Math.round(event.clientX + scrollContainer.scrollLeft - drag.x);
      if (!distance && !drag.changed) return;
      if (resizeColumn(column, drag.width + distance, drag.width)) drag.changed = true;
    });
    handle.addEventListener('lostpointercapture', (event) => {
      if (event.pointerId !== drag?.pointerId) return;
      if (drag.changed) saveWidths();
      drag = undefined;
    });
    handle.addEventListener('keydown', (event) => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      const width = columnWidth();
      const step = event.key === 'ArrowRight' ? KEYBOARD_STEP : -KEYBOARD_STEP;
      if (resizeColumn(column, width + step, width)) saveWidths();
    });
  }

  document.addEventListener('click', (event) => {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
  menu.addEventListener('focusout', (event) => {
    if (menu.open && event.relatedTarget && !menu.contains(event.relatedTarget)) menu.open = false;
  });
  menu.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !menu.open) return;
    event.stopPropagation();
    menu.open = false;
    menu.querySelector('summary').focus();
  });
  resetButton.addEventListener('click', resetWidths);
  defaultWidths = measureWidths();
  try {
    const saved = JSON.parse(window.localStorage.getItem(WIDTHS_KEY));
    if (saved && columns.every(({ key }) => Number.isInteger(saved[key]) && saved[key] > 0 && saved[key] <= MAX_WIDTH)) {
      setWidths(saved);
    }
  } catch {
    // Keep the automatic layout when saved preferences can't be read.
  }
  try {
    const saved = JSON.parse(window.localStorage.getItem(HIDDEN_KEY));
    if (Array.isArray(saved)) {
      const known = columns.filter(({ key }) => saved.includes(key));
      if (known.length < columns.length) {
        for (const { key } of known) hidden.add(key);
      }
    }
  } catch {
    // Keep all columns visible when saved preferences can't be read.
  }
  updateVisibility();
}
