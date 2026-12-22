import { createPager } from './pagination.js';
import { $, api, el, fmt, toast } from './shell.js';
import { date, initLayout, onReviewChange, paintState } from './workspace.js';

initLayout('subjects');
const endpoint = '/api/collect/subjects';
const form = $('subject-form');
const postId = new URLSearchParams(location.search).get('post_id');
let page = 1;
let latest = 0;
let timer;

if (postId) {
  $('show-all').hidden = false;
  $('list-title').textContent = 'Đối tượng của bài viết';
}

function showError(error) {
  $('connection-error').textContent = error.message;
  $('connection-error').hidden = false;
}

function row(item) {
  const container = el('article', 'subject-row');
  const info = el('div', 'subject-info');
  const reference = item.url.replace('https://www.facebook.com/', '');
  const name = item.name || reference.replace('profile.php?id=', 'ID ').replace('groups/', 'Nhóm ');
  const link = el('a', '', name);
  link.href = item.url;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  const kind = item.url.includes('/groups/') ? 'Nhóm' : 'Tài khoản / Trang';
  info.append(link, el('small', '', item.name ? kind + ' · ' + reference : kind));
  const count = el('div', 'subject-count');
  const alerts = el('span', item.alert_count ? 'subject-alerts' : '', fmt(item.alert_count) + ' bài cảnh báo');
  alerts.title = 'Số bài có mức Cảnh báo hiện tại trong Data';
  count.append(alerts, el('small', '', 'Tổng ' + fmt(item.count) + ' bài'));
  const label = el('div', 'subject-label');
  const select = el('select', item.status);
  select.setAttribute('aria-label', 'Xác minh ' + name);
  for (const option of Array.from($('filter').options).slice(1)) select.add(option.cloneNode(true));
  select.value = item.status;
  select.addEventListener('change', async () => {
    select.disabled = true;
    try {
      await api(endpoint, { url: item.url, name: item.name, status: select.value });
      toast(select.value === 'unverified' ? 'Đã bỏ xác minh.' : 'Đã lưu xác minh.');
      await refresh();
    } catch (error) {
      select.value = item.status;
      showError(error);
    } finally {
      select.disabled = false;
    }
  });
  label.append(select);
  if (item.updated_at) label.append(el('small', '', 'Đã xác minh ' + date(item.updated_at)));
  const collect = el('a', 'secondary-button', 'Thu thập riêng');
  collect.href = '/?subject=' + encodeURIComponent(item.url);
  container.append(info, count, label, collect);
  return container;
}

async function refresh() {
  const ticket = ++latest;
  const params = new URLSearchParams({
    page,
    q: $('search').value,
    status: $('filter').value,
    sort: $('sort').value,
  });
  if (postId) params.set('post_id', postId);
  try {
    const data = await api(endpoint + '?' + params);
    if (ticket !== latest) return;
    $('connection-error').hidden = true;
    page = data.page;
    $('rows').replaceChildren(...data.items.map(row));
    if (!data.total) {
      const message = postId && !$('search').value && !$('filter').value
        ? 'Chưa có liên kết xác định tác giả hoặc nhóm của bài này.'
        : 'Không có đối tượng phù hợp.';
      $('rows').append(el('p', 'hint', message));
    }
    $('total').textContent = fmt(data.total) + ' đối tượng';
    updatePages(page, data.pages);
  } catch (error) {
    if (ticket === latest) showError(error);
  }
}

function toggleForm() {
  form.hidden = !form.hidden;
  $('add').setAttribute('aria-expanded', String(!form.hidden));
  if (!form.hidden) form.elements.url.focus();
}
$('add').addEventListener('click', toggleForm);
form.addEventListener('submit', async (event) => {
  event.preventDefault();
  form.querySelector('button').disabled = true;
  try {
    const payload = Object.fromEntries(new FormData(form));
    await api(endpoint, payload);
    toast('Đã lưu xác minh.');
    if (postId) {
      location.assign('/subjects');
      return;
    }
    page = 1;
    $('search').value = '';
    $('filter').value = '';
    await refresh();
    form.reset();
    if (!form.hidden) toggleForm();
  } catch (error) {
    showError(error);
  } finally {
    form.querySelector('button').disabled = false;
  }
});
$('search').addEventListener('input', () => {
  clearTimeout(timer);
  page = 1;
  timer = setTimeout(refresh, 250);
});
for (const id of ['filter', 'sort']) {
  $(id).addEventListener('change', () => {
    page = 1;
    refresh();
  });
}
const updatePages = createPager('subject-pages', async (target) => {
  page = target;
  await refresh();
  $('list-title').scrollIntoView({ block: 'nearest' });
});
onReviewChange(refresh);
window.addEventListener('workspace-refresh', refresh);
api('/api/state').then((state) => {
  paintState(state);
  form.querySelector('button').disabled = false;
  return refresh();
}).catch(showError);
