import { api, el, iconEl } from './shell.js';
import { canCancelBatch, showBatchCancel, syncBatchCancel } from './batch-cancel.js';

const kinds = {
  single: 'Phân tích bài viết',
  batch: 'Phân tích hàng loạt',
  crawl_analysis: 'Phân tích sau thu thập',
  crawl_video: 'Trích nội dung video',
  crawl: 'Thu thập',
  browser: 'Mở Chrome',
  media: 'Xử lý media',
  vision: 'Phân tích media',
  import: 'Nhập dữ liệu',
  connection: 'Kiểm tra kết nối API',
};
const stages = {
  loading_ocr: 'Tải mô hình đọc chữ',
  connecting: 'Kết nối Chrome',
  keyword: 'Tìm theo từ khóa',
  page: 'Đọc trang',
  group: 'Đọc nhóm',
  profile: 'Đọc trang cá nhân',
  preparing: 'Chuẩn bị dữ liệu',
  post: 'Nội dung bài viết',
  comments: 'Bình luận',
  saving: 'Lưu kết quả',
  preparing_media: 'Chuẩn bị ảnh và khung hình',
  vision: 'Đọc nội dung hình ảnh',
  interval: 'Chờ lượt tiếp theo',
  quota: 'Chờ hạn mức API',
  queued: 'Chờ xử lý',
  starting: 'Khởi động',
  probing: 'Đọc thông tin tệp',
  extracting_audio: 'Tách âm thanh',
  loading_model: 'Tải mô hình',
  transcribing: 'Phiên âm',
  selecting_frames: 'Chọn khung hình',
  fingerprinting: 'Tạo dấu vân tay',
  frame_ocr: 'Đọc chữ trên khung hình',
  publishing: 'Lưu kết quả',
  media: 'Chuẩn bị video',
};
const statuses = {
  running: 'Đang chạy',
  waiting: 'Đang chờ',
  queued: 'Trong hàng đợi',
  stopping: 'Đang dừng',
  pausing: 'Đang tạm dừng',
  cancelling: 'Đang hủy',
  paused: 'Đã tạm dừng',
  unavailable: 'Không đọc được hàng đợi',
  completed: 'Hoàn tất',
  cancelled: 'Đã dừng',
  interrupted: 'Gián đoạn',
  partial: 'Hoàn tất một phần',
  failed: 'Lỗi',
};
const reasons = {
  provider_retry: 'API tạm thời chưa sẵn sàng',
  authentication: 'Kiểm tra khóa API',
  model_access: 'Kiểm tra quyền dùng mô hình',
  connection: 'Lỗi kết nối',
  timeout: 'Quá thời gian chờ',
  rate_limit: 'Chạm hạn mức API',
  daily_cap: 'Đạt giới hạn ngày',
  circuit_open: 'Tuyến API đang nghỉ',
  upstream_unavailable: 'API chưa sẵn sàng',
  configuration_changed: 'Cấu hình đã thay đổi',
};
const isActive = (row) => !['paused', 'unavailable'].includes(row.status);
const status = (row) =>
  row.kind === 'batch' && row.status === 'cancelled'
    ? 'Đã hủy'
    : statuses[row.status] || 'Chưa rõ trạng thái';
function detail(row) {
  if (row.status === 'paused') return reasons[row.pause_reason_code];
  if (['pausing', 'stopping', 'cancelling'].includes(row.status)) return status(row);
  return stages[row.stage];
}
const clock = (value) => new Date(value).toLocaleTimeString('vi-VN');
const join = (...parts) => parts.filter(Boolean).join(' · ');
function title(row) {
  return join(
    kinds[row.kind],
    row.post_id && 'Bài #' + row.post_id,
    row.media_id && 'Media #' + row.media_id,
    row.run_id && 'Lượt #' + row.run_id,
    row.schedule_id && 'Lịch #' + row.schedule_id,
  );
}
function count(row) {
  if (!row.total) return '';
  if (row.status === 'queued') return row.total + ' tệp';
  if (row.kind === 'media') return row.processed + '%';
  const unit = row.kind === 'crawl' ? 'nguồn' : row.kind === 'crawl_video' ? 'video' : 'bài';
  return (row.processed ?? 0) + '/' + row.total + ' ' + unit;
}
function destination(row) {
  if (row.kind === 'batch') return '/analysis/ai#batch';
  if (row.post_id) return '/analysis/ai?selected=' + encodeURIComponent(row.post_id);
  if (row.kind === 'single') return '/analysis/ai';
  if (row.kind === 'media' || row.kind === 'vision') return '/posts/media';
  if (row.kind === 'import') return '/posts/import';
  if (row.kind === 'connection') return '/ai-config';
  return row.finished_at ? '/history' : '/';
}
function duration(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  return (
    (s >= 3600 ? Math.floor(s / 3600) + ' giờ ' : '') +
    (s >= 60 ? (Math.floor(s / 60) % 60) + ' phút ' : '') +
    (s % 60) +
    ' giây'
  );
}
function timing(row, now) {
  if (row.finished_at) return new Date(row.finished_at).toLocaleString('vi-VN');
  if (row.retry_at && row.status === 'paused')
    return 'Có thể thử lại từ ' + new Date(row.retry_at * 1000).toLocaleString('vi-VN');
  if (row.retry_at > now) return 'Còn ' + duration(Math.ceil(row.retry_at - now));
  if (row.started_at && row.status !== 'paused')
    return 'Đã chạy ' + duration(now - Date.parse(row.started_at) / 1000);
  return '';
}
function card(row, now, recent) {
  const node = el('article', 'activity-card');
  const top = el('div', 'activity-line'),
    link = el('a', '', title(row));
  link.href = destination(row);
  const chip = el('span', 'activity-chip', status(row));
  chip.dataset.state = row.status;
  top.append(link, chip);
  node.append(top);
  const info = join(
    !recent && detail(row),
    row.model,
    count(row),
    row.failed && row.failed + ' lỗi',
    row.media_progress != null && 'Video hiện tại ' + row.media_progress + '%',
    timing(row, now),
  );
  if (info) node.append(el('div', 'activity-info', info));
  if (!recent && (row.status === 'running' || (row.total && row.processed != null))) {
    const meter = el('progress');
    meter.setAttribute('aria-label', title(row));
    if (row.total && row.processed != null) {
      meter.max = row.total;
      meter.value = row.processed;
    }
    node.append(meter);
  }
  if (!recent && row.kind === 'batch' && canCancelBatch(row)) {
    const cancel = el('button', 'danger-button activity-cancel', 'Hủy lượt phân tích');
    cancel.type = 'button';
    cancel.setAttribute('aria-haspopup', 'dialog');
    cancel.dataset.startedAt = row.started_at;
    cancel.onclick = () => showBatchCancel(row);
    node.append(cancel);
  }
  return node;
}
function renderList(list, { items, recent, upcoming, timestamp }) {
  const fragment = document.createDocumentFragment();
  const active = items.filter(isActive),
    paused = items.filter((row) => !isActive(row));
  function section(name, rows, past = false) {
    if (!rows.length) return;
    fragment.append(el('h3', '', name));
    for (const row of rows) fragment.append(card(row, timestamp, past));
  }
  if (!active.length)
    fragment.append(el('p', 'activity-empty', 'Hiện không có công việc đang chạy.'));
  section('Đang thực hiện', active);
  section('Cần chú ý', paused);
  if (upcoming) {
    const next = el(
      'a',
      'activity-next',
      join(
        upcoming.type === 'sources' ? 'Nguồn theo dõi' : 'Từ khóa tìm kiếm',
        new Date(upcoming.at * 1000).toLocaleString('vi-VN'),
      ),
    );
    next.href = '/collect/' + upcoming.type;
    fragment.append(el('h3', '', 'Lịch thu thập tiếp theo'), next);
  }
  section('Gần đây', recent, true);
  const focus = list.contains(document.activeElement) ? document.activeElement : null;
  list.replaceChildren(fragment);
  if (focus?.matches('.activity-cancel')) {
    const cancel = list.querySelector('.activity-cancel');
    if (cancel?.dataset.startedAt === focus.dataset.startedAt) cancel.focus({ preventScroll: true });
  } else if (focus)
    [...list.querySelectorAll('a')]
      .find((a) => a.href === focus.href && a.textContent === focus.textContent)
      ?.focus({ preventScroll: true });
}

function button(css, label, symbol) {
  const node = el('button', css);
  node.type = 'button';
  node.setAttribute('aria-label', label);
  node.title = label;
  node.append(iconEl(symbol));
  return node;
}
export function initActivity(sidebar, appbar) {
  const nav = button('sidebar-button activity-nav', 'Công việc', 'queue');
  const badge = el('span', 'nav-count');
  badge.hidden = true;
  nav.append(el('span', 'nav-text', 'Công việc'), badge);
  sidebar.querySelector('.nav').append(nav);
  const mobile = button('icon-button activity-nav', 'Công việc', 'queue');
  appbar.lastElementChild.before(mobile);
  const bar = button('activity-bar', 'Xem công việc', 'clock');
  const summary = el('span', 'activity-summary'),
    amount = el('strong');
  bar.hidden = true;
  bar.append(summary, amount, iconEl('chevronRight'));
  appbar.after(bar);

  const dialog = el('dialog', 'activity-dialog'),
    heading = el('h2', '', 'Công việc hệ thống');
  heading.id = 'activity-heading';
  dialog.setAttribute('aria-labelledby', heading.id);
  const top = el('div', 'activity-line'),
    close = button('icon-button', 'Đóng công việc', 'x');
  const updated = el('div', 'activity-info', 'Đang cập nhật…'),
    list = el('div', 'activity-list');
  top.append(heading, close);
  dialog.append(top, updated, list);
  document.body.append(dialog);
  let latest;
  close.onclick = () => dialog.close();
  for (const control of [nav, mobile, bar]) {
    control.setAttribute('aria-haspopup', 'dialog');
    control.onclick = () => {
      if (document.body.classList.contains('nav-open'))
        document.querySelector('.nav-scrim').click();
      if (latest) renderList(list, latest);
      dialog.showModal();
      poll();
    };
  }

  function paint(data) {
    latest = data;
    const active = data.items.filter(isActive);
    const first = active.find((row) => row.status === 'running') || active[0];
    const label = first
      ? active.length + ' công việc đang chạy hoặc chờ'
      : data.items.length
        ? 'Có công việc cần chú ý'
        : 'Công việc';
    badge.hidden = !data.items.length;
    badge.textContent = first ? active.length : '!';
    for (const control of [nav, mobile]) {
      control.dataset.state = first ? 'running' : data.items.length ? 'paused' : '';
      control.title = label;
      control.setAttribute('aria-description', label);
    }
    bar.hidden = !first;
    if (first) {
      summary.textContent = join(title(first), detail(first) || status(first));
      amount.textContent = join(count(first), active.length > 1 && '+' + (active.length - 1));
      bar.setAttribute(
        'aria-label',
        join('Xem công việc', summary.textContent, amount.textContent),
      );
    }
    updated.textContent = 'Cập nhật lúc ' + clock(data.timestamp * 1000);
    if (dialog.open) {
      syncBatchCancel(data.items.find((row) => row.kind === 'batch'));
      if (!document.getElementById('ai-cancel-dialog')?.open) renderList(list, data);
    }
  }

  let timer,
    pending = false;
  async function poll() {
    if (pending || document.hidden) return;
    clearTimeout(timer);
    pending = true;
    try {
      paint(await api('/api/activity', undefined, { timeout: 6000 }));
    } catch {
      updated.textContent = 'Không cập nhật được trạng thái. Đang thử kết nối lại…';
      latest = null;
      list.replaceChildren();
      for (const control of [nav, mobile]) {
        control.dataset.state = 'paused';
        control.title = updated.textContent;
        control.setAttribute('aria-description', updated.textContent);
      }
      badge.hidden = false;
      badge.textContent = '?';
      if (!bar.hidden) {
        summary.textContent = 'Chưa cập nhật được tiến độ';
        amount.textContent = '';
        bar.setAttribute('aria-label', summary.textContent);
      }
    } finally {
      pending = false;
      if (!document.hidden) timer = setTimeout(poll, 2000);
    }
  }
  window.addEventListener('activity-change', () => {
    if (!pending) {
      clearTimeout(timer);
      timer = setTimeout(poll, 150);
    }
  });
  document.addEventListener('visibilitychange', poll);
  window.addEventListener('pageshow', poll);
  window.addEventListener('pagehide', () => clearTimeout(timer));
  poll();
}
