import { createPager } from './pagination.js';
import { $, api, el, toast } from './shell.js';
import { loadAIHistory, renderAIResult } from './ai-result.js';
import { analysisScope, batchActive, configureBatch, initBatch, loadBatch, refreshSelection } from './ai-batch.js';

const base = '/api/analysis/ai/';
let connection = null,
  busy = false,
  historyRequest = 0,
  postOffset = 0,
  postTotal = 0,
  selectedPost = null,
  hasHistory = false;
let circuitTimer = null;
addEventListener('pagehide', () => clearInterval(circuitTimer), { once: true });
function runLabel() {
  return hasHistory ? 'Phân tích lại' : 'Phân tích';
}
function showScope() {
  const single = analysisScope() === 'single';
  $('ai-run-picker').hidden = single;
  $('ai-many').hidden = single;
  $('ai-single').hidden = !single;
  $('ai-result-panel').hidden = !single;
  $('ai-stale-option').hidden = analysisScope() !== 'pending';
  updateRun();
}
function changeScope() {
  showScope();
  refreshSelection();
  if (analysisScope() === 'single') {
    const request = $('ai-post').options[0]?.value ? showHistory() : searchPosts(selectedPost);
    request.catch((error) => toast(error.message));
  }
}
function followAnchor() {
  if (location.hash === '#batch' && analysisScope() === 'single') {
    document.querySelector('[name="ai-scope"][value="pending"]').checked = true;
    changeScope();
  }
}
function status(text) {
  $('ai-status').textContent = text;
}
async function analyzeAI(request) {
  clearInterval(circuitTimer);
  $('ai-error').hidden = true;
  try {
    return await api(base + 'analyze', request);
  } catch (error) {
    $('ai-error').textContent = 'Lần phân tích này chưa có kết quả mới. ' + error.message;
    $('ai-error').hidden = false;
    if (
      ['circuit_open', 'rate_limit', 'upstream_unavailable'].includes(error.code) &&
      error.retryAfter
    ) {
      const deadline = Date.now() + error.retryAfter * 1000;
      circuitTimer = setInterval(() => {
        const seconds = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        $('ai-error').textContent = seconds
          ? 'Lần phân tích này chưa có kết quả mới. Gateway yêu cầu tạm nghỉ thêm ' +
            seconds +
            ' giây trước khi thử lại.'
          : 'Đã hết thời gian tạm nghỉ. Bạn có thể bấm Phân tích lại; gateway/upstream vẫn cần hoạt động bình thường.';
        if (!seconds) clearInterval(circuitTimer);
      }, 1000);
    }
    throw error;
  }
}
function updateRun() {
  const missingPost = $('ai-mode').value !== 'paste' && !Number($('ai-post').value);
  $('ai-run').disabled = missingPost || !connection?.configured || busy || batchActive();
  updatePages(Math.floor(postOffset / 50) + 1, Math.ceil(postTotal / 50), busy);
  configureBatch(Boolean(connection?.configured), busy || !connection, connection);
}
function paintConfig(data) {
  const unchanged = connection?.profile_id === data.profile_id && connection?.profile_revision === data.profile_revision;
  connection = data;
  $('ai-connection-model').textContent = data.model;
  if (!unchanged) status(data.configured ? '' : 'Hãy lưu API key trong cấu hình mặc định để phân tích.');
  updateRun();
}
function payload() {
  if ($('ai-mode').value === 'paste') return { text: $('ai-text').value };
  const id = Number($('ai-post').value);
  if (!id) throw new Error('Hãy chọn một bài đã thu thập.');
  return { post_id: id };
}
async function act(button, callback) {
  if (busy) return;
  const controls = [
    ...document.querySelectorAll(
      '.ai-layout input,.ai-layout select,.ai-layout textarea,.ai-layout button',
    ),
  ];
  const previous = controls.map((control) => control.disabled);
  busy = true;
  controls.forEach((control) => {
    control.disabled = true;
  });
  button.disabled = true;
  updateRun();
  try {
    await callback();
  } catch (error) {
    toast(error.message);
    status(error.message);
  } finally {
    busy = false;
    controls.forEach((control, index) => {
      control.disabled = previous[index];
    });
    button.disabled = false;
    updateRun();
  }
}
async function showHistory() {
  updateRun();
  if (analysisScope() !== 'single') return;
  const sequence = ++historyRequest;
  hasHistory = false;
  $('ai-run').textContent = runLabel();
  $('ai-error').hidden = true;
  const root = $('ai-result');
  $('ai-preview-result').hidden = true;
  if ($('ai-mode').value === 'paste') {
    root.replaceChildren(el('p', 'empty', 'Dán văn bản rồi bấm nút Phân tích.'));
    return;
  }
  const id = Number($('ai-post').value);
  $('ai-post-link').href = '/posts' + (id ? '?post_id=' + id : '');
  if (!id) {
    root.replaceChildren(
      el('p', 'empty', 'Chưa có bài để phân tích. Hãy thu thập hoặc dán văn bản.'),
    );
    return;
  }
  const content = el('div');
  const found = await loadAIHistory(content, id);
  if (sequence !== historyRequest) return;
  hasHistory = found;
  $('ai-run').textContent = runLabel();
  root.replaceChildren(content);
}
const updatePages = createPager('ai-pages', (page, button) =>
  act(button, async () => {
    const previous = postOffset;
    postOffset = (page - 1) * 50;
    try {
      await searchPosts(selectedPost);
    } catch (error) {
      postOffset = previous;
      throw error;
    }
  }),
);
async function searchPosts(selected) {
  const params = new URLSearchParams({
    limit: '50',
    offset: String(postOffset),
    q: $('ai-search').value,
  });
  const byId = $('ai-search').value.trim().match(/^#([1-9][0-9]*)$/);
  if (selected || byId) params.set('ids', selected ? String(selected) : byId[1]);
  const data = await api(base + 'posts?' + params);
  postTotal = data.total;
  $('ai-post').replaceChildren(
    ...data.items.map(
      (p) =>
        new Option(
          '#' + p.post_id + ' · ' + (p.preview || '(Không có văn bản)').slice(0, 100),
          p.post_id,
        ),
    ),
  );
  if (!data.items.length) $('ai-post').append(new Option('Không tìm thấy bài', ''));
  $('ai-page-info').textContent = postTotal
    ? postOffset + 1 + '–' + Math.min(postOffset + 50, postTotal) + ' / ' + postTotal + ' bài'
    : '0 bài';
  updateRun();
  await showHistory();
}
export async function loadAIPage() {
  paintConfig(await api(base + 'config'));
  await loadBatch();
  if (analysisScope() === 'single') await searchPosts(selectedPost);
  followAnchor();
}
export function initAIPage() {
  selectedPost = Number(new URLSearchParams(location.search).get('selected')) || null;
  const initial = selectedPost && location.hash !== '#batch' ? 'single' : 'pending';
  for (const choice of document.querySelectorAll('[name="ai-scope"]')) {
    choice.checked = choice.value === initial;
    choice.addEventListener('change', changeScope);
  }
  showScope();
  addEventListener('hashchange', followAnchor);
  addEventListener('focus', () => {
    if (!busy) api(base + 'config').then(paintConfig).catch((error) => toast(error.message));
  });
  initBatch((_active, finished) => {
    updateRun();
    if (finished) showHistory().catch((error) => toast(error.message));
  });
  $('ai-mode').addEventListener('change', () => {
    const paste = $('ai-mode').value === 'paste';
    $('ai-saved').hidden = paste;
    $('ai-paste').hidden = !paste;
    showHistory().catch((error) => toast(error.message));
  });
  $('ai-post').addEventListener('change', () =>
    showHistory().catch((error) => toast(error.message)),
  );
  $('ai-search-button').addEventListener('click', (event) =>
    act(event.currentTarget, () => {
      postOffset = 0;
      selectedPost = null;
      return searchPosts();
    }),
  );
  $('ai-search').addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      $('ai-search-button').click();
    }
  });
  $('ai-preview').addEventListener('click', (event) =>
    act(event.currentTarget, async () => {
      const data = await api(base + 'preview', payload()),
        root = $('ai-preview-result');
      root.hidden = false;
      root.replaceChildren();
      root.append(
        el(
          'h3',
          '',
          'Nội dung sẽ gửi · ' +
            (data.characters + (data.comment_sentiment_input?.characters || 0)) +
            ' ký tự' +
            (data.truncated ? ' · Đã cắt bớt' : ''),
        ),
      );
      for (const segment of data.segments)
        root.append(el('h4', '', segment.source_id), el('pre', 'ai-preview', segment.text));
      if (data.comment_sentiment_input) {
        const comments = data.comment_sentiment_input;
        root.append(
          el(
            'h3',
            '',
            'Bình luận gửi kèm · ' +
              comments.selected.length +
              ' / ' +
              comments.text_comments +
              ' bình luận văn bản',
          ),
        );
        for (const comment of comments.selected)
          root.append(
            el('h4', '', 'Bình luận ' + comment.id),
            el('pre', 'ai-preview', comment.text),
          );
      }
    }),
  );
  $('ai-analyze').addEventListener('submit', (event) => {
    event.preventDefault();
    if (analysisScope() !== 'single') return;
    act($('ai-run'), async () => {
      if (!connection?.configured) throw new Error('Hãy lưu cấu hình và API key trước.');
      historyRequest++;
      $('ai-run').textContent = 'Đang phân tích…';
      try {
        const request = payload();
        if (request.post_id) request.force = true;
        const record = await analyzeAI(request);
        hasHistory = Boolean(request.post_id);
        renderAIResult($('ai-result'), record);
        if (record.cached) {
          const again = el('button', 'text-button', 'Phân tích lại bằng API (dùng token)');
          again.type = 'button';
          again.addEventListener('click', () =>
            act(again, async () =>
              renderAIResult($('ai-result'), await analyzeAI({ ...payload(), force: true })),
            ),
          );
          $('ai-result').append(again);
        }
        status(
          record.cached
            ? 'Đã dùng kết quả có sẵn.'
            : 'Đã nhận kết quả từ ' +
                (record.config_snapshot?.profile_name || record.provider || 'API') +
                '. Mở bài để xem nội dung và bằng chứng.',
        );
      } finally {
        $('ai-run').textContent = runLabel();
      }
    });
  });
  updateRun();
}
