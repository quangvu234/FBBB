// Khởi tạo đúng trang phân tích hoặc quản lý dữ liệu đang mở.
import { $, api } from './shell.js';
import { initLayout, paintState } from './workspace.js';
const page = document.body.dataset.analysisPage;
const modules = {
  ai: [() => import('./ai.js'), 'initAIPage', 'loadAIPage'],
  media: [() => import('./media.js'), 'initMediaPage', 'loadMediaPage'],
  import: [() => import('./import.js'), 'initImports', 'loadImports'],
};
function showError(error) {
  const message = $('connection-error');
  message.hidden = false;
  message.textContent =
    'Chưa mở được chức năng này. ' +
    error.message +
    ' Nếu vừa cập nhật dự án, hãy khởi động lại server rồi tải lại trang.';
  message.dataset.initializationError = 'true';
}
async function poll() {
  try {
    const state = await api('/api/state');
    const message = $('connection-error'),
      failed = message.dataset.initializationError === 'true';
    paintState(state);
    if (failed) message.hidden = false;
  } catch {
    $('connection-error').hidden = false;
  }
}
async function boot() {
  const hash = location.hash.slice(1);
  if (
    [
      'overview',
      'results',
      'review',
      'ai',
      'actors',
      'entities',
      'keywords',
      'sources',
      'import',
      'runs',
      'tools',
    ].includes(hash)
  ) {
    location.replace('/analysis/' + hash + location.search);
    return;
  }
  initLayout(page === 'media' ? page : document.body.dataset.module);
  await poll();
  const timer = setInterval(poll, 5000);
  addEventListener('pagehide', () => clearInterval(timer), { once: true });
  const [loadModule, initialize, load] = modules[page],
    feature = await loadModule();
  const refresh = () => feature[load]();
  feature[initialize](() => refresh().catch(showError));
  await refresh();
}
boot().catch(showError);
