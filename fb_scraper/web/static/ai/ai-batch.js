import { $, api, el, toast } from './shell.js';
import { canCancelBatch, showBatchCancel, syncBatchCancel } from './batch-cancel.js';

let configured = false,
  dirty = false,
  working = false,
  state = { status: 'idle' },
  onChange = () => {},
  activeProfile = null;
export const analysisScope = () => document.querySelector('[name="ai-scope"]:checked').value;
const queueScope = () => analysisScope() === 'all' ? 'all' : 'pending';
let startRequest = null;
let selectedRun = new URLSearchParams(location.search).get('crawl_run_id') || '',
  includeStale = false,
  selectionReady = false,
  requestSequence = 0,
  optionsVersion = '',
  errorText = '';
const active = () => ['running', 'waiting', 'pausing', 'cancelling'].includes(state.status);
const names = {
  idle: 'Chưa chạy',
  running: 'Đang phân tích',
  waiting: 'Đang chờ hạn mức',
  pausing: 'Đang tạm dừng',
  paused: 'Đã tạm dừng',
  cancelling: 'Đang hủy',
  cancelled: 'Đã hủy',
  completed: 'Đã xử lý hết hàng đợi',
};
function paint() {
  const cancelling = state.status === 'cancelling';
  const cancelled = state.status === 'cancelled';
  const oldCriteria = state.requires_new_run && !cancelling && !cancelled;
  const single = analysisScope() === 'single';
  const showQueue = state.total && (!single || active() || state.status === 'paused');
  $('ai-batch-panel').hidden = !showQueue && !errorText;
  const all = queueScope() === 'all';
  const eligible = selectionReady ? state.selection?.eligible_posts : 0;
  $('ai-batch-start').disabled =
    !configured || dirty || working || active() || !eligible || single;
  $('ai-batch-start').textContent = eligible
    ? 'Phân tích ' + (all ? 'toàn bộ ' : '') + eligible + ' bài'
    : 'Phân tích';
  $('ai-batch-run').disabled = $('ai-batch-include-stale').disabled = working || active();
  for (const choice of document.querySelectorAll('[name="ai-scope"]')) {
    choice.disabled = working || dirty;
  }
  const selection = state.selection;
  const hint = $('ai-batch-selection');
  if (!selectionReady) {
    hint.textContent = 'Đang đếm bài…';
  } else if (!selection.total_posts) {
    hint.textContent = 'Không có bài trong phạm vi này.';
  } else if (all) {
    hint.textContent =
      'Tổng cộng ' + selection.total_posts + ' bài. Sẽ phân tích lại ' +
      selection.analysed_posts + ' bài đã có kết quả.';
  } else {
    hint.textContent =
      selection.unanalysed_posts + ' bài chưa phân tích trong ' + selection.total_posts +
      ' bài · ' + selection.stale_posts + ' bài có nội dung thay đổi.';
  }
  const dialog = $('ai-start-dialog');
  if (
    dialog.open &&
    ($('ai-batch-start').disabled ||
      startRequest.expected_total !== eligible ||
      startRequest.started_at !== state.started_at)
  ) {
    dialog.close();
    toast('Hàng đợi đã thay đổi. Hãy kiểm tra lại trước khi bắt đầu.');
  }
  const nextOptions = JSON.stringify(state.runs || []);
  if (optionsVersion !== nextOptions) {
    optionsVersion = nextOptions;
    $('ai-batch-run').replaceChildren(
      new Option('Tất cả lượt thu thập', ''),
      ...(state.runs || []).map(
        (run) =>
          new Option(
            'Lượt #' +
              run.id +
              ' · ' +
              new Date(run.started_at).toLocaleString('vi-VN') +
              ' · ' +
              ({
                completed: 'Hoàn tất',
                failed: 'Lỗi',
                partial: 'Có lỗi một phần',
                interrupted: 'Gián đoạn',
                cancelled: 'Đã dừng',
                running: 'Đang thu thập',
              }[run.status] || run.status) +
              ' · ' +
              run.unanalysed_posts +
              ' chưa phân tích / ' +
              run.total_posts +
              ' bài',
            run.id,
          ),
      ),
    );
  }
  $('ai-batch-run').value = selectedRun;
  $('ai-batch-include-stale').checked = includeStale;
  syncBatchCancel(state);
  $('ai-batch-cancel').hidden = !canCancelBatch(state);
  $('ai-batch-cancel').disabled = working;
  $('ai-batch-pause').hidden = !active() || cancelling;
  $('ai-batch-pause').disabled = working || state.status === 'pausing';
  const savedConfigured = configured && (!state.profile_id ||
    (state.profile_id === activeProfile?.profile_id &&
      (!state.profile_revision || state.profile_revision === activeProfile.profile_revision)));
  $('ai-batch-resume').hidden =
    state.requires_new_run || state.status !== 'paused' || !state.pending;
  $('ai-batch-resume').disabled = !savedConfigured || dirty || working;
  $('ai-batch-retry').hidden = oldCriteria || active() || cancelled || !state.failed;
  $('ai-batch-retry').disabled = !savedConfigured || dirty || working;
  $('ai-batch-retry').textContent =
    (state.pending ? 'Tiếp tục + thử lại ' : 'Thử lại ') + (state.failed || 0) + ' bài lỗi';
  $('ai-batch-retry-help').hidden = $('ai-batch-retry').hidden;
  $('ai-batch-status').textContent =
    (names[state.status] || state.status) +
    (state.total ? ' · ' + state.processed + '/' + state.total + ' bài' : '') +
    (state.run_id ? ' · Lượt crawl #' + state.run_id : '') +
    (state.current_post_id ? ' · Bài #' + state.current_post_id : '');
  $('ai-batch-scope').hidden = !state.total;
  const origin = state.run_id ? 'lượt thu thập #' + state.run_id : 'tất cả lượt thu thập';
  const scopeLabel = state.post_ids?.length
    ? state.post_ids.length + ' bài đã chọn trong Data'
    : (state.scope === 'all' ? 'Toàn bộ bài' : 'Bài chưa phân tích') + ' · ' + origin;
  $('ai-batch-scope').textContent =
    scopeLabel +
    (state.model ? ' · ' + state.model : '') +
    (!savedConfigured && state.profile_id && (state.pending || state.failed) && !active()
      ? ' · Hãy kiểm tra cấu hình mặc định trước khi tiếp tục.' : '') +
    (state.include_stale ? ' · Gồm bài cần cập nhật' : '');
  $('ai-batch-progress').max = Math.max(1, state.total || 0);
  $('ai-batch-progress').value = state.processed || 0;
  $('ai-batch-counts').textContent = state.total
    ? 'Kết quả mới: ' +
      state.done +
      ' · Dùng cache: ' +
      state.cached +
      ' · Lỗi: ' +
      state.failed +
      (cancelled ? ' · Đã hủy: ' + state.cancelled : ' · Còn chờ: ' + state.pending) +
      ' · Token đã ghi nhận: ' +
      (state.tokens || 0)
    : '';
  const remaining = state.next_retry_at
    ? Math.max(0, Math.ceil(state.next_retry_at - Date.now() / 1000))
    : 0;
  if (state.skipped) $('ai-batch-counts').textContent += ' · Gate bỏ qua: ' + state.skipped;
  if (state.existing)
    $('ai-batch-counts').textContent += ' · Đã có kết quả, bỏ qua: ' + state.existing;
  const circuitRemaining =
    ['circuit_open', 'provider_retry'].includes(state.pause_reason_code) && state.circuit_retry_at
      ? Math.max(0, Math.ceil((state.circuit_retry_at - Date.now()) / 1000))
      : null;
  const message =
    circuitRemaining === null
      ? state.message || ''
      : circuitRemaining
        ? 'Tuyến đang tạm nghỉ ' + circuitRemaining + ' giây sau lỗi gateway/kết nối.'
        : 'Đã hết thời gian tạm nghỉ. Bấm Tiếp tục để thử lại các bài còn chờ khi gateway hoạt động.';
  $('ai-batch-message').textContent =
    errorText ||
    (oldCriteria
      ? 'Kết quả cũ không được tính là đã phân tích theo bộ tiêu chí mới. Bắt đầu tạo hàng đợi mới; chưa tự gửi lại bài nào.'
      : message) + (remaining ? ' · Chờ khoảng ' + remaining + ' giây.' : '');
  const errors = $('ai-batch-errors');
  errors.replaceChildren();
  for (const item of state.errors || []) {
    const row = el('p'),
      link = el('a', '', 'Bài #' + item.post_id);
    link.href = '/analysis/ai?selected=' + item.post_id;
    row.append(link, el('span', '', ' · ' + item.error));
    errors.append(row);
  }
}
export function configureBatch(ready, changed, profile) {
  activeProfile = profile;
  configured = ready;
  dirty = changed;
  paint();
}
export function batchActive() {
  return working || active();
}
export async function loadBatch() {
  const sequence = ++requestSequence,
    params = new URLSearchParams({
      scope: queueScope(),
      include_stale: String(queueScope() === 'pending' && includeStale),
    });
  if (selectedRun) params.set('run_id', selectedRun);
  const next = await api('/api/analysis/ai/batch?' + params);
  if (sequence !== requestSequence) return;
  const old = active();
  state = next;
  selectionReady = Boolean(state.selection);
  paint();
  onChange(active(), old && !active());
}
export function refreshSelection() {
  selectedRun = $('ai-batch-run').value;
  includeStale = $('ai-batch-include-stale').checked;
  selectionReady = false;
  errorText = '';
  paint();
  loadBatch().catch((error) => {
    errorText = error.message;
    paint();
  });
}
function startBatch() {
  if ($('ai-batch-start').disabled) return;
  const all = queueScope() === 'all';
  const payload = {
    scope: queueScope(),
    run_id: selectedRun ? Number(selectedRun) : null,
    include_stale: !all && includeStale,
  };
  const replacing = state.status === 'paused' && state.pending;
  if (!all && !replacing) return submit('start', payload);
  const { eligible_posts: count, analysed_posts: analyzed } = state.selection;
  startRequest = { payload, expected_total: count, started_at: state.started_at };
  $('ai-start-title').textContent = 'Phân tích ' + (all ? 'toàn bộ ' : '') + count + ' bài?';
  $('ai-start-info').textContent = [
    all && analyzed ? analyzed + ' bài đã có kết quả sẽ được phân tích lại. Lịch sử cũ được giữ nguyên.' : '',
    replacing ? 'Lượt mới sẽ thay thế hàng đợi đang tạm dừng.' : '',
    'Lượt này có thể phát sinh chi phí API.',
  ].filter(Boolean).join(' ');
  $('ai-start-dialog').showModal();
}
async function submit(action, payload = {}) {
  if (working) return;
  working = true;
  errorText = '';
  ++requestSequence;
  onChange(true, false);
  try {
    state = { ...state, ...(await api('/api/analysis/ai/batch/' + action, payload)) };
    await loadBatch();
  } catch (error) {
    errorText = error.message;
    toast(error.message);
  } finally {
    working = false;
    onChange(active(), false);
  }
}
export function initBatch(changed) {
  onChange = changed;
  $('ai-batch-run').addEventListener('change', refreshSelection);
  $('ai-batch-include-stale').addEventListener('change', refreshSelection);
  $('ai-batch-start').addEventListener('click', startBatch);
  $('ai-start-back').addEventListener('click', () => $('ai-start-dialog').close());
  $('ai-start-confirm').addEventListener('click', () => {
    $('ai-start-dialog').close();
    submit('start', { ...startRequest.payload, expected_total: startRequest.expected_total });
  });
  $('ai-batch-cancel').addEventListener('click', () => showBatchCancel(state));
  window.addEventListener('batch-cancelled', ({ detail }) => {
    if (detail.started_at !== state.started_at) return;
    errorText = '';
    const wasActive = active();
    state = { ...state, ...detail };
    paint();
    onChange(active(), wasActive && !active());
    loadBatch().catch((error) => toast(error.message));
  });
  for (const [id, action] of [
    ['ai-batch-pause', 'pause'],
    ['ai-batch-resume', 'resume'],
    ['ai-batch-retry', 'retry-failed'],
  ]) {
    $(id).addEventListener('click', () => submit(action));
  }
  const timer = setInterval(
    () =>
      loadBatch().catch((error) => {
        selectionReady = false;
        errorText = error.message;
        paint();
      }),
    2000,
  );
  addEventListener('pagehide', () => clearInterval(timer), { once: true });
}
