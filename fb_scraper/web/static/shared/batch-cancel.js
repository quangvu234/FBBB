import { api, el, session } from './shell.js';

let dialog;

export function canCancelBatch(row) {
  return Boolean(row?.started_at && ['running', 'waiting', 'pausing', 'paused'].includes(row.status));
}

export function syncBatchCancel(row) {
  if (!dialog?.open || dialog.hasAttribute('aria-busy')) return;
  if (!canCancelBatch(row) || dialog.dataset.startedAt !== row.started_at) dialog.close();
}

export function showBatchCancel(row) {
  if (dialog?.open || !canCancelBatch(row)) return;
  const startedAt = row.started_at;
  const modal = el('dialog');
  dialog = modal;
  modal.id = 'ai-cancel-dialog';
  modal.dataset.startedAt = startedAt;
  modal.setAttribute('aria-labelledby', 'ai-cancel-title');
  modal.setAttribute('aria-describedby', 'ai-cancel-help');
  const title = el('h2', '', 'Hủy lượt phân tích này?');
  title.id = 'ai-cancel-title';
  const help = el(
    'p',
    '',
    'Hệ thống sẽ bỏ các bài còn chờ và giữ kết quả đã lưu. Yêu cầu đã gửi đến model ' +
      'vẫn có thể hoàn tất và tính phí. Sau khi hủy, bạn cần tạo lượt mới để phân tích tiếp.',
  );
  help.id = 'ai-cancel-help';
  const error = el('p');
  error.setAttribute('role', 'alert');
  error.hidden = true;
  const actions = el('footer');
  const back = el('button', 'secondary-button', 'Quay lại');
  const confirm = el('button', 'danger-button', 'Xác nhận hủy');
  back.id = 'ai-cancel-back';
  confirm.id = 'ai-cancel-confirm';
  back.type = confirm.type = 'button';
  back.autofocus = true;
  back.onclick = () => modal.close();
  modal.oncancel = (event) => {
    if (confirm.disabled) event.preventDefault();
  };
  modal.onclose = () => modal.remove();
  confirm.onclick = async () => {
    back.disabled = confirm.disabled = true;
    modal.setAttribute('aria-busy', 'true');
    error.hidden = true;
    try {
      session.token = (await api('/api/state')).token;
      const result = await api('/api/analysis/ai/batch/cancel', { started_at: startedAt }, { timeout: 12000 });
      modal.close();
      window.dispatchEvent(new CustomEvent('batch-cancelled', { detail: result }));
    } catch (err) {
      error.textContent = err.message;
      error.hidden = false;
      back.disabled = confirm.disabled = false;
      modal.removeAttribute('aria-busy');
    }
  };
  actions.append(back, confirm);
  modal.append(title, help, error, actions);
  document.body.append(modal);
  modal.showModal();
}
