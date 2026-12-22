import { $, el, iconEl } from './shell.js';

// Các danh sách dùng số trang bắt đầu từ 1, kể cả khi API trả về offset.
export function createPager(id, onPage, numbered = false) {
  const root = $(id);
  // Một số module được nạp chung cho nhiều màn hình.
  if (!root) return () => {};
  root.classList.add('pager');
  let current = 1;
  let pages = 1;

  function button(label, text, action, icon) {
    const node = el('button', icon ? 'icon-button' : 'page-button', text);
    node.type = 'button';
    node.setAttribute('aria-label', label);
    node.title = label;
    if (icon) node.append(iconEl(icon));
    node.addEventListener('click', () => action(node));
    return node;
  }

  const first = button('Về trang đầu', 'Trang đầu', (node) => move(1, node));
  const back = button('Trang trước', '', (node) => move(current - 1, node), 'chevronLeft');
  const next = button('Trang sau', '', (node) => move(current + 1, node), 'chevronRight');
  const numbers = el('span', 'pager-numbers');
  const navigation = el('div', 'pager-controls');
  navigation.append(first, back, numbers, next);
  const jump = el('div', 'page-jump');
  const input = el('input', 'page-target');
  input.type = 'text';
  input.inputMode = 'numeric';
  input.enterKeyHint = 'go';
  input.autocomplete = 'off';
  input.setAttribute('aria-label', 'Nhập số trang');
  const total = el('span');
  total.id = id + '-total';
  input.setAttribute('aria-describedby', total.id);
  const go = button('Đi đến trang đã nhập', 'Đi', submit);
  jump.append('Trang', input, total, go);
  root.replaceChildren(navigation, jump);

  function move(page, trigger) {
    input.setCustomValidity('');
    if (page === current) {
      input.value = String(current);
      return;
    }
    return onPage(page, trigger);
  }

  function submit() {
    const value = input.value.trim();
    const page = Number(value);
    if (!/^\d+$/.test(value) || page < 1 || page > pages) {
      input.setCustomValidity('Nhập số trang từ 1 đến ' + pages + '.');
      input.reportValidity();
      input.select();
      return;
    }
    move(page, go);
  }
  input.addEventListener('focus', () => input.select());
  input.addEventListener('input', () => input.setCustomValidity(''));
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      submit();
    }
    if (event.key === 'Escape') {
      input.setCustomValidity('');
      input.value = String(current);
    }
  });

  function paintNumbers() {
    const visible = [...new Set([1, current - 1, current, current + 1, pages])]
      .filter((page) => page >= 1 && page <= pages)
      .sort((a, b) => a - b);
    numbers.replaceChildren();
    let previous = 0;
    for (const page of visible) {
      if (page > previous + 1) numbers.append('…');
      const node = button('Trang ' + page, String(page), (trigger) => move(page, trigger));
      if (page === current) node.setAttribute('aria-current', 'page');
      numbers.append(node);
      previous = page;
    }
  }

  return (page, count, locked = false) => {
    const last = Math.max(1, count);
    const value = Math.min(last, Math.max(1, page));
    const changed = current !== value || pages !== last;
    current = value;
    pages = last;
    if (changed || document.activeElement !== input) {
      input.setCustomValidity('');
      input.value = String(current);
    }
    total.textContent = '/ ' + pages;
    if (numbered && (changed || !numbers.childElementCount)) paintNumbers();
    first.disabled = back.disabled = locked || current === 1;
    next.disabled = locked || current === pages;
    input.disabled = go.disabled = locked || pages === 1;
    numbers.inert = locked;
  };
}
