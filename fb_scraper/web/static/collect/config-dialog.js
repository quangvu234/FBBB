import {
  analysisMode,
  analysisReady,
  selectedAIModel,
  lockAnalysisOptions,
  initAnalysisOptions,
} from './collection-options.js';
import { $ } from './shell.js';

// Tùy chọn của lượt sắp chạy; mở/đóng không gửi lệnh crawl hoặc đổi kết nối đã lưu.
export function initCrawlConfig(onChange) {
  const dialog = $('crawl-config-dialog'),
    form = $('crawl-config-form'),
    trigger = $('open-crawl-config');
  function open() {
    if (!dialog.open) {
      document.body.classList.add('crawl-config-open');
      dialog.showModal();
    }
  }
  function validate() {
    if (form.checkValidity()) return true;
    open();
    form.reportValidity();
    return false;
  }
  trigger.addEventListener('click', open);
  $('close-crawl-config').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    document.body.classList.remove('crawl-config-open');
    trigger.focus({ preventScroll: true });
  });
  dialog.addEventListener('keydown', (event) => {
    if (event.key !== 'Tab') return;
    const controls = [
      ...dialog.querySelectorAll('a[href],button,input,select,textarea,[tabindex]'),
    ].filter(
      (node) => node.tabIndex >= 0 && !node.matches(':disabled') && node.getClientRects().length,
    );
    const first = controls[0],
      last = controls.at(-1);
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (validate()) dialog.close();
  });
  form.addEventListener('input', onChange);
  form.addEventListener('change', onChange);
  function update({ locked, ready, model }) {
    const comments = $('all-comments').checked
      ? 'Tất cả bình luận'
      : ($('max-comments').value || '0') + ' bình luận/bài';
    $('crawl-config-summary').textContent =
      ($('max-posts').value || '—') + ' bài/nguồn · ' + comments;
    const media = [];
    if ($('ocr').checked) media.push('OCR ảnh');
    if ($('video-text').checked) media.push('Lời nói trong video');
    if ($('video-text').checked && $('video-frame-ocr').checked)
      media.push($('video-ocr-mode').value === 'balanced' ? 'OCR video cân bằng' : 'OCR video chi tiết');
    const ai = document.querySelector('input[name=analysis_mode]:checked');
    $('crawl-config-summary-details').textContent =
      (media.length ? media.join(' + ') : 'Chưa bật trích xuất media') +
      ' · ' +
      (ai ? (model ? 'Phân tích · ' + model : 'Model mặc định') : 'Chỉ thu thập, phân tích sau');
    const state = $('crawl-config-state');
    state.hidden = !locked && ready;
    state.textContent = locked
      ? 'Lượt đang chạy. Bạn có thể xem cấu hình.'
      : 'Kiểm tra cấu hình API mặc định hoặc bỏ chọn phân tích.';
    $('apply-crawl-config').textContent = locked ? 'Đóng' : 'Áp dụng cấu hình';
  }
  function init() {
    initAnalysisOptions(onChange);
    onChange();
  }
  function sync(locked) {
    lockAnalysisOptions(locked);
    $('video-text').disabled = locked;
    $('video-frame-ocr').disabled = locked || !$('video-text').checked;
    $('video-ocr-options').hidden = !$('video-text').checked || !$('video-frame-ocr').checked;
    $('video-ocr-mode').disabled = locked || $('video-ocr-options').hidden;
    $('max-posts').disabled = locked;
    for (const id of ['ocr', 'recent-first', 'source-mode']) $(id).disabled = locked;
    const allComments = $('all-comments').checked;
    $('all-comments').disabled = locked;
    $('max-comments').disabled = allComments || locked;
    $('max-comments').required = !allComments;
    $('comments-help').textContent = allComments
      ? 'Lấy tất cả bình luận và phản hồi Facebook cho phép tải. Có thể mất nhiều thời gian.'
      : '0: không thu thập bình luận. Có kèm phản hồi.';
    update({ locked, ready: analysisReady(), model: selectedAIModel() });
  }
  function payload() {
    return {
      max_posts: Number($('max-posts').value),
      max_comments: $('all-comments').checked ? 0 : Number($('max-comments').value),
      all_comments: $('all-comments').checked,
      ocr: $('ocr').checked,
      recent_first: $('recent-first').checked,
      video_text: $('video-text').checked,
      video_frame_ocr: $('video-text').checked && $('video-frame-ocr').checked,
      video_ocr_mode: $('video-ocr-mode').value,
      analysis_mode: analysisMode(),
    };
  }
  return { init, ready: analysisReady, validate, sync, payload };
}
