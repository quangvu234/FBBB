import { $, api, el, toast } from './shell.js';
import { date, STATUS } from './workspace.js';

const endpoint = '/api/collect/schedules';
const keywords = document.body.dataset.collectionPage === 'keywords';
const target = keywords ? 'keywords' : 'monitored';
const targetKey = keywords ? 'keyword_id' : 'source_id';
const units = [
  [1440, 'ngày'],
  [60, 'giờ'],
  [1, 'phút'],
];

function summary(o) {
  const labels = [
    o.max_posts + ' bài',
    o.all_comments ? 'Tất cả bình luận' : o.max_comments + ' bình luận/bài',
  ];
  if (o.recent_first) labels.push('Bài mới trước');
  if (o.ocr) labels.push('OCR ảnh');
  if (o.video_text) labels.push('Phiên âm video');
  if (o.video_text && o.video_frame_ocr)
    labels.push(o.video_ocr_mode === 'balanced' ? 'OCR video cân bằng' : 'OCR video chi tiết');
  labels.push(
    o.analysis_mode === 'ai' ? 'Model mặc định' : 'Không phân tích',
  );
  return labels.join(' · ');
}

export function initSchedules(config) {
  const select = $('schedule-target'),
    form = $('schedule-form'),
    save = $('schedule-save'),
    add = $('schedule-add');
  const interval = $('schedule-interval'),
    unit = $('schedule-unit'),
    error = $('schedule-error');
  let rows = [],
    pending = false,
    sequence = 0,
    fingerprint = '';
  $('schedule-label').textContent = keywords ? 'Từ khóa đang bật' : 'Nguồn đang theo dõi';
  function showError(e) {
    error.textContent = e.message;
    error.hidden = false;
  }
  function update() {
    const existing = rows.find((row) => row[targetKey] === Number(select.value));
    save.textContent = existing ? 'Thay cấu hình và đặt lại lịch' : 'Lưu lịch';
    save.disabled = pending || !select.value || !config.ready();
    interval.max = String(525600 / Number(unit.value));
  }
  function expand(open) {
    form.hidden = !open;
    add.textContent = open ? 'Đóng' : 'Đặt lịch';
    add.setAttribute('aria-expanded', String(open));
    if (open) select.focus();
  }
  function targets(items) {
    const prior = select.value;
    const choices = items.filter((item) =>
      keywords ? item.enabled : item.monitor_enabled && item.source_type !== 'dataset',
    );
    const placeholder = choices.length
      ? keywords
        ? 'Chọn một từ khóa'
        : 'Chọn một nguồn'
      : keywords
        ? 'Hãy bật từ khóa trước'
        : 'Hãy bật theo dõi nguồn trước';
    select.replaceChildren(
      new Option(placeholder, ''),
      ...choices.map(
        (item) =>
          new Option(
            keywords
              ? item.keyword
              : item.source_label +
                  (item.source_ref === item.source_label ? '' : ' · ' + item.source_ref),
            item.id,
          ),
      ),
    );
    if (choices.some((item) => String(item.id) === prior)) select.value = prior;
    update();
  }
  async function change(payload) {
    if (pending) return;
    pending = true;
    error.hidden = true;
    update();
    try {
      await api(endpoint, payload);
      if (payload.action === 'save') {
        expand(false);
        toast('Đã lưu lịch thu thập.');
      }
      await refresh();
    } catch (e) {
      showError(e);
    } finally {
      pending = false;
      update();
    }
  }
  function render(row) {
    const card = el('article', 'schedule-row'),
      actions = el('div', 'schedule-actions');
    const [scale, name] = units.find(([size]) => row.interval_minutes % size === 0);
    const paused = row.next_at === null;
    const when = paused
      ? 'Tạm dừng'
      : row.next_at * 1000 <= Date.now()
        ? 'Đang chờ lượt'
        : 'Lần tới ' + date(row.next_at * 1000);
    card.append(
      el('strong', '', row.label),
      el(
        'p',
        paused ? 'muted' : 'schedule-active',
        'Mỗi ' + row.interval_minutes / scale + ' ' + name + ' · ' + when,
      ),
    );
    if (row.last_at) {
      const last = el(
        'a',
        '',
        'Lần gần nhất ' +
          date(row.last_at * 1000) +
          ' · ' +
          (STATUS[row.last_status] || 'Đã gửi tác vụ'),
      );
      last.href = row.run_id ? '/history?run=' + row.run_id : '/';
      card.append(last);
    }
    if (row.last_error) card.append(el('p', 'status-error', row.last_error));
    if (!row.available) card.append(el('p', 'muted', 'Bật lại theo dõi trước khi tiếp tục lịch.'));
    const details = el('details');
    details.append(el('summary', '', 'Cấu hình đã lưu'), el('p', 'muted', summary(row.options)));
    const toggle = el('button', 'text-button', paused ? 'Tiếp tục' : 'Tạm dừng');
    toggle.disabled = paused && !row.available;
    toggle.onclick = () => change({ action: paused ? 'resume' : 'pause', id: row.id });
    const remove = el('button', 'text-button', 'Xóa lịch');
    remove.onclick = () => change({ action: 'delete', id: row.id });
    actions.append(toggle, remove);
    card.append(details, actions);
    return card;
  }
  async function refresh() {
    const ticket = ++sequence;
    try {
      const data = await api(endpoint);
      if (ticket !== sequence) return;
      rows = data.items.filter((item) => item[targetKey] != null);
      const key = JSON.stringify([
        rows,
        rows.map((row) => row.next_at !== null && row.next_at * 1000 <= Date.now()),
      ]);
      if (key !== fingerprint) {
        $('schedule-list').replaceChildren(
          ...(rows.length ? rows.map(render) : [el('p', 'muted', 'Chưa có lịch tự động.')]),
        );
        fingerprint = key;
      }
      update();
    } catch (e) {
      showError(e);
    }
  }
  select.onchange = () => {
    const item = rows.find((r) => r[targetKey] === Number(select.value));
    if (item) {
      const [scale] = units.find(([size]) => item.interval_minutes % size === 0);
      unit.value = String(scale);
      interval.value = String(item.interval_minutes / scale);
    }
    update();
  };
  unit.onchange = update;
  add.onclick = () => expand(form.hidden);
  form.onsubmit = (event) => {
    event.preventDefault();
    if (save.disabled || !config.validate()) return;
    change({
      action: 'save',
      target,
      target_id: Number(select.value),
      interval_minutes: Number(interval.value) * Number(unit.value),
      options: config.payload(),
    });
  };
  const timer = setInterval(refresh, 15000);
  addEventListener('pagehide', () => clearInterval(timer), { once: true });
  return { targets, refresh, update };
}
