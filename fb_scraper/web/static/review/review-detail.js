import { $, api, el, session } from './shell.js';
import { initLayout, priorityPill, reviewOutcome, paintDecision } from './workspace.js';
import { renderArticle } from './post-detail.js';
import { renderAIResult } from './ai-result.js';
import { listURL } from './review-links.js';

initLayout('posts');
const params = new URLSearchParams(location.search),
  back = listURL(params),
  tabs = [...document.querySelectorAll('[data-detail-tab]')];
$('detail-back').href = back;
let sequence = 0;
function activate(name, update = true) {
  if (!tabs.some((tab) => tab.dataset.detailTab === name)) name = 'content';
  for (const tab of tabs) {
    const active = tab.dataset.detailTab === name;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !active;
  }
  if (update) history.replaceState(null, '', location.pathname + location.search + '#' + name);
}
for (const [index, tab] of tabs.entries()) {
  tab.addEventListener('click', () => activate(tab.dataset.detailTab));
  tab.addEventListener('keydown', (event) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const next =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? tabs.length - 1
          : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    activate(tabs[next].dataset.detailTab);
    tabs[next].focus();
  });
}
async function load() {
  const ticket = ++sequence;
  $('detail-error').hidden = true;
  $('detail-refresh').disabled = true;
  try {
    const selected = params.get('selected'),
      postId = params.get('post_id'),
      postKey = params.get('post');
    let record = null,
      post;
    if (selected) {
      if (!/^\d+$/.test(selected)) throw new Error('Mã lần phân tích không hợp lệ.');
      record = await api('/api/analysis/ai/assessments/' + selected);
      if (postId && String(record.post_id) !== postId)
        throw new Error('Kết quả không thuộc bài viết đã chọn.');
      post = await api('/api/analysis/posts/' + record.post_id);
    } else {
      if (postId && /^\d+$/.test(postId)) post = await api('/api/analysis/posts/' + postId);
      else if (postKey) post = await api('/api/posts/' + encodeURIComponent(postKey));
      else throw new Error('Thiếu mã bài viết. Hãy chọn bài từ danh sách.');
      const history = await api('/api/analysis/ai/posts/' + post.id);
      record = history.items[0] || null;
    }
    if (ticket !== sequence) return;
    if (record && post.data_version !== record.data_version) record.stale = true;
    $('detail-subjects').href = '/subjects?post_id=' + post.id;
    $('detail-subjects').hidden = false;
    $('detail-analyze').href = '/analysis/ai?selected=' + post.id;
    function paintLevel() {
      if (ticket !== sequence) return;
      const node = $('detail-level');
      const alert = record?.result.alert;
      const legacy = post.ai_assessment?.legacy_profile;
      const priority = $('detail-priority');
      priority.replaceChildren();
      if (alert?.decision && !record.stale && !legacy) {
        const outcome = reviewOutcome(alert.decision, record.human_review?.verdict);
        paintDecision(node, outcome);
        if (!outcome.reviewed && alert.priority && alert.priority !== 'NONE') {
          priority.append(priorityPill(alert.priority));
        }
        return;
      }
      node.className = 'risk-pill unassessed';
      node.removeAttribute('title');
      node.removeAttribute('aria-label');
      node.textContent = legacy ? 'Chưa phân tích theo tiêu chí hiện hành'
        : record?.stale ? 'Cần phân tích lại' : record ? 'Đã phân tích' : 'Chưa phân tích';
    }
    paintLevel();
    renderArticle(post, $('queue-content'), { includeAI: false, initialTab: 'content' });
    $('detail-review').replaceChildren();
    if (record) {
      renderAIResult($('queue-decision'), record, $('detail-review'), paintLevel);
    } else {
      const link = el('a', 'primary-button', 'Phân tích bài này');
      link.href = '/analysis/ai?selected=' + post.id;
      $('queue-decision').replaceChildren(
        el('p', 'empty', 'Bài viết chưa có kết quả phân tích hiện hành.'),
        link,
      );
    }
    $('detail-body').hidden = false;
    activate(
      location.hash.slice(1) || (params.get('tab') === 'ai' ? 'analysis' : 'content'),
      false,
    );
  } catch (error) {
    if (ticket !== sequence) return;
    $('detail-body').hidden = true;
    $('detail-error').textContent = error.message;
    $('detail-error').hidden = false;
  } finally {
    if (ticket === sequence) $('detail-refresh').disabled = false;
  }
}
$('detail-refresh').addEventListener('click', load);
api('/api/state')
  .then((state) => {
    session.token = state.token;
    return load();
  })
  .catch((error) => {
    $('detail-error').textContent = error.message;
    $('detail-error').hidden = false;
  });
