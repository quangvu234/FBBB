// Khởi tạo biểu mẫu cho từng trang cấu hình và chuẩn bị dữ liệu.
import { $, api, el, fmt, toast } from './shell.js';
import { day, guard } from './form-ui.js';
import { renderKeywords, initKeywordList, showKeyword } from './keywords.js';

import { initCrawlConfig } from './config-dialog.js';
import { initSchedules } from './schedules.js';

let schedules;
const SOURCE_TYPES = {
  profile: 'Cá nhân',
  page: 'Trang',
  group: 'Nhóm',
  dataset: 'Dataset',
  keyword: 'Từ khóa',
};
const STATUS = { ok: 'Ổn định', error: 'Lỗi', pending: 'Đang chờ' };

export async function loadKeywords() {
  const data = await api('/api/collect/keywords');
  renderKeywords(data);
  schedules.targets(data.keywords);
  await schedules.refresh();
}
export async function loadSources() {
  const data = await api('/api/collect/sources');
  const body = $('sources-table').tBodies[0];
  schedules.targets(data.sources);
  await schedules.refresh();
  body.replaceChildren(
    ...data.sources.map((s) => {
      const tr = el('tr');
      const toggle = el('input');
      toggle.type = 'checkbox';
      toggle.checked = !!s.monitor_enabled;
      toggle.disabled = s.source_type === 'dataset';
      toggle.setAttribute('aria-label', `Theo dõi ${s.source_label}`);
      toggle.addEventListener(
        'change',
        guard(async () => {
          toggle.disabled = true;
          try {
            await api('/api/collect/sources', { id: s.id, enabled: toggle.checked });
          } catch (error) {
            toggle.checked = !toggle.checked;
            throw error;
          } finally {
            toggle.disabled = false;
          }
          await loadSources();
        }),
      );
      const name = el('td');
      name.append(el('div', '', s.source_label), el('div', 'muted mono', s.source_ref || ''));
      const status = el(
        'td',
        `status-${s.collection_status || 'none'}`,
        STATUS[s.collection_status] || s.collection_status || '—',
      );
      if (s.last_error) status.title = s.last_error;
      const cells = [
        name,
        el('td', '', SOURCE_TYPES[s.source_type] || s.source_type),
        el('td', '', day(s.last_checked_at, true)),
        status,
        el('td', 'num', fmt(s.post_count)),
        el('td', 'num', fmt(s.flagged_count)),
        el('td'),
      ];
      const check = el('label', 'md-check');
      check.append(toggle);
      cells[6].append(check);
      tr.append(...cells);
      return tr;
    }),
  );
  if (!data.sources.length) {
    const tr = el('tr');
    const td = el('td', 'empty', 'Chưa có nguồn nào.');
    td.colSpan = 7;
    tr.append(td);
    body.append(tr);
  }
}

export function initConfig(state) {
  const keywords = Boolean($('keyword-form'));
  const start = keywords ? $('collect-keywords') : $('collect-monitored');
  let busy = false,
    submitting = false;
  const config = initCrawlConfig(update);
  // Keep the tracked-source defaults until extraction or API usage is selected.
  $('source-mode-field').hidden = true;
  $('video-text').checked = false;
  document.querySelector('input[name=analysis_mode]').checked = false;
  schedules = initSchedules(config);
  function update() {
    config.sync(submitting);
    start.disabled = busy || submitting || !config.ready();
    schedules.update();
  }
  function setState(state) {
    busy = ['running', 'stopping'].includes(state.current?.status);
    update();
  }
  initKeywordList(() => {
    loadKeywords().catch((e) => toast(e.message));
  });
  config.init();
  setState(state);
  const collect = guard(async (event) => {
    event.preventDefault();
    if (start.disabled || !config.validate()) return;
    submitting = true;
    update();
    try {
      const params = keywords
        ? { target: 'keywords', category: $('collect-form').elements.category.value }
        : { target: 'monitored' };
      const result = await api('/api/collect/start', { ...params, ...config.payload() });
      busy = true;
      toast(
        'Đã bắt đầu thu thập ' + result.sources + (keywords ? ' từ khóa.' : ' nguồn theo dõi.'),
      );
      dispatchEvent(new Event('workspace-refresh'));
    } finally {
      submitting = false;
      update();
    }
  });
  if (keywords) $('collect-form').addEventListener('submit', collect);
  else start.addEventListener('click', collect);
  $('keyword-form')?.addEventListener(
    'submit',
    guard(async (event) => {
      event.preventDefault();
      const f = event.target;
      const r = await api('/api/collect/keywords', {
        action: 'add',
        keyword: f.keyword.value,
        category: f.category.value,
      });
      toast(r.created ? 'Đã thêm từ khóa.' : 'Từ khóa đã có, đã bật lại.');
      showKeyword(f.keyword.value);
      f.keyword.value = '';
      await loadKeywords();
    }),
  );
  $('source-form')?.addEventListener(
    'submit',
    guard(async (event) => {
      event.preventDefault();
      const f = event.target;
      await api('/api/collect/sources', { action: 'add', url: f.url.value, kind: f.kind.value });
      toast('Đã thêm nguồn và bật theo dõi.');
      f.reset();
      loadSources();
    }),
  );
  return setState;
}
