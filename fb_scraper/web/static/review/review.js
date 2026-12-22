import { createPager } from './pagination.js';
import { $, api, el, toast, session } from './shell.js';
import {
  initLayout, date, REVIEW_OPTIONS, EDITORIAL_LABELS, editorialTone, reviewOutcome, paintDecision, onReviewChange,
} from './workspace.js';
import { listParams, listURL, detailURL } from './review-links.js';

initLayout('posts');
const initial = listParams(new URLSearchParams(location.search));
if (initial.get('stale') === 'true') {
  initial.set('analysis', 'stale');
  initial.delete('stale');
}
const levelField = $('queue-level'),
  reviewField = $('queue-review'),
  analysisField = $('queue-analysis'),
  sortField = $('queue-sort'),
  selectResults = $('select-all-results'),
  panel = document.querySelector('.queue-list-panel');
const defaultSort = 'collected_desc';
for (const [level, options] of Object.entries(REVIEW_OPTIONS)) {
  const group = el('optgroup');
  group.label = 'Ban đầu · ' + EDITORIAL_LABELS[level];
  for (const [verdict, name] of Object.entries(options)) {
    group.append(new Option(name, level + '.' + verdict));
  }
  reviewField.append(group);
}
let total = 0,
  offset = Math.max(0, Math.floor(Number(initial.get('offset')) || 0)),
  sequence = 0,
  timer;
let pageSize = [10, 20, 30, 50].includes(Number(initial.get('limit')))
  ? Number(initial.get('limit'))
  : 10;
$('queue-page-size').value = String(pageSize);
for (const [key, id] of [
  ['sort', 'queue-sort'],
  ['level', 'queue-level'],
  ['review', 'queue-review'],
  ['analysis', 'queue-analysis'],
])
  if ([...$(id).options].some((item) => item.value === initial.get(key))) {
    $(id).value = initial.get(key);
  }
const chosen = new Map();
let visible = [];
if (initial.get('source'))
  $('queue-source').append(new Option('Nguồn đã chọn', initial.get('source'), true, true));
$('queue-search').value = initial.get('q') || '';
function syncFilters(changed) {
  const [original, verdict] = reviewField.value.split('.');
  if (verdict) {
    const verdictLevel = reviewOutcome(original, verdict).level;
    if (changed === levelField && levelField.value !== verdictLevel) reviewField.value = '';
    else levelField.value = verdictLevel;
  }
  if (['unanalysed', 'stale'].includes(analysisField.value)) {
    if (changed !== analysisField && (levelField.value || reviewField.value)) {
      analysisField.value = '';
    } else {
      levelField.value = '';
      reviewField.value = '';
    }
  }
}
syncFilters(analysisField);
function filters() {
  const params = listParams(initial);
  params.set('offset', String(offset));
  params.set('limit', String(pageSize));
  for (const [key, value] of [
    ['level', $('queue-level').value],
    ['review', reviewField.value],
    ['sort', sortField.value === defaultSort ? '' : sortField.value],
    ['analysis', $('queue-analysis').value],
    ['source', $('queue-source').value],
    ['q', $('queue-search').value.trim()],
  ]) {
    if (value) params.set(key, value);
    else params.delete(key);
  }
  return params;
}
const updatePages = createPager('queue-pages', (page) => {
  offset = (page - 1) * pageSize;
  load();
}, true);
function paintPagination(count) {
  $('queue-page-info').textContent =
    (total ? offset + 1 : 0) + '–' + (offset + count) + ' / ' + total + ' bài viết';
  updatePages(Math.floor(offset / pageSize) + 1, Math.ceil(total / pageSize));
}
function busy(active) {
  panel.inert = active;
  panel.setAttribute('aria-busy', String(active));
  selectResults.disabled = active || !total;
}
function resultCell(row, outcome) {
  if (!row.assessment_id) return el('span', 'risk-pill unassessed', 'Chưa phân tích');
  if (!row.level) return el('span', 'risk-pill signal-context', 'Cần phân tích lại');
  if (row.original_level === 'INSUFFICIENT_DATA') {
    const cell = el('span', 'risk-pill unassessed', 'Chưa thể chấm');
    cell.title = 'Mở chi tiết để xem dữ liệu cần bổ sung trước khi phân tích lại.';
    return cell;
  }
  const cell = el('span', 'risk-pill unassessed', 'Chưa có điểm');
  function show(risk, confidence, coverage) {
    if (!Number.isFinite(risk)) return;
    const changed = outcome.level !== (row.original_level || row.level);
    cell.className = 'risk-pill result-score signal-' + (changed ? 'pending' : editorialTone(outcome.level));
    const legacy = row.original_level === 'CONTEXT_REVIEW' && risk === 0;
    cell.textContent = risk + '/100';
    cell.title = [
      'Điểm phân tích ban đầu ' + risk + '/100',
      legacy && 'Bộ điểm cũ có thể yêu cầu thêm bằng chứng dù chưa có phát hiện rủi ro.',
      changed && 'Nhãn đã đổi theo đánh giá của người đọc.',
      Number.isFinite(confidence) && 'Tin cậy ' + confidence + '/100',
      Number.isFinite(coverage) && 'Độ bao phủ đầu vào ' + coverage + '/100',
    ].filter(Boolean).join(' · ');
    cell.setAttribute('aria-label', cell.title);
  }
  if ('risk_score' in row) {
    show(row.risk_score, row.confidence_score, row.coverage_score);
  } else {
    // Lấy điểm từ chi tiết nếu danh sách chỉ có mã lần phân tích.
    cell.textContent = 'Đang tải…';
    api('/api/analysis/ai/assessments/' + row.assessment_id)
      .then((record) => {
        if (record.stale) {
          cell.textContent = 'Cần phân tích lại';
          return;
        }
        const score = record.result.scoring;
        cell.textContent = 'Chưa có điểm';
        show(score?.risk, score?.confidence, score?.coverage);
      })
      .catch(() => { cell.textContent = 'Lỗi tải điểm'; });
  }
  return cell;
}
async function load() {
  clearTimeout(timer);
  busy(true);
  const ticket = ++sequence;
  $('queue-error').hidden = true;
  try {
    const params = filters();
    const data = await api('/api/analysis/contents?' + params);
    if (ticket !== sequence) return;
    total = data.total;
    offset = data.offset;
    const scope = params;
    scope.set('offset', String(offset));
    history.replaceState(null, '', listURL(scope));
    $('queue-total').textContent = total + ' bài viết';
    paintPagination(data.items.length);
    const source = $('queue-source'),
      sourceValue = source.value;
    source.replaceChildren(
      new Option('Tất cả nguồn', ''),
      ...(data.sources || []).map((row) => new Option(row.label, row.id)),
    );
    source.value = sourceValue;
    const list = $('queue-list');
    list.replaceChildren();
    visible = data.items;
    for (const row of visible) {
      const item = el('div', 'queue-list-item content-row');
      item.setAttribute('role', 'row');
      item.dataset.postId = row.post_key;
      const check = el('input', 'content-select');
      check.type = 'checkbox';
      check.dataset.key = row.post_key;
      check.setAttribute('aria-label', 'Chọn bài ' + row.post_key);
      check.addEventListener('change', () => {
        if (check.checked) chosen.set(row.post_key, row.post_id);
        else chosen.delete(row.post_key);
        paintSelection();
      });
      const link = el('a', 'queue-item');
      link.dataset.key = String(row.assessment_id || 'post-' + row.post_id);
      link.href = detailURL(row, scope);
      link.append(
        el('strong', '', row.preview || 'Bài không có nội dung chữ'),
        el(
          'small',
          '',
          (row.author || 'Chưa rõ tác giả') + ' · Thu thập ' + date(row.collected_at),
        ),
      );
      const sourceCell = el('span', 'content-source', row.source_label || 'Facebook');
      sourceCell.title = row.source_label || '';
      const level = el('div');
      const outcome = reviewOutcome(row.original_level || row.level, row.review_status);
      if (row.level) {
        const badge = paintDecision(el('span'), outcome);
        level.append(badge);
        if (!outcome.reviewed) level.append(el('small', 'content-review-note', 'Chưa đánh giá'));
      } else level.append(el('span', 'risk-pill unassessed', '—'));
      const media = [];
      for (const [key, name] of [
        ['image_count', 'ảnh'],
        ['video_count', 'video'],
        ['audio_count', 'audio'],
      ])
        if (row[key]) media.push(row[key] + ' ' + name);
      for (const node of [
        check,
        link,
        sourceCell,
        level,
        resultCell(row, outcome),
        el('span', 'content-media', media.join(' · ') || '—'),
        el('span', 'num content-comments', String(row.comments_count || 0)),
      ]) {
        const cell = el('div', 'content-cell');
        cell.setAttribute('role', 'cell');
        cell.append(node);
        item.append(cell);
      }
      list.append(item);
    }
    if (!visible.length)
      list.append(el('div', 'queue-empty', 'Không có bài viết phù hợp với bộ lọc.'));
    paintSelection();
  } catch (error) {
    if (ticket !== sequence) return;
    $('queue-error').textContent = error.message;
    $('queue-error').hidden = false;
    visible = [];
    total = 0;
    offset = 0;
    $('queue-list').replaceChildren();
    $('queue-total').textContent = '';
    paintPagination(0);
    paintSelection();
  } finally {
    if (ticket === sequence) busy(false);
  }
}
function changeScope(field, delay = 0) {
  clearTimeout(timer);
  ++sequence;
  syncFilters(field);
  chosen.clear();
  offset = 0;
  if (delay) {
    busy(true);
    timer = setTimeout(load, delay);
  } else load();
}
for (const field of [levelField, reviewField, analysisField, $('queue-source')]) {
  field.addEventListener('change', () => changeScope(field));
}
$('queue-search').addEventListener('input', (event) => changeScope(event.target, 250));
sortField.addEventListener('change', () => {
  offset = 0;
  load();
});
$('queue-refresh').addEventListener('click', load);
$('queue-page-size').addEventListener('change', () => {
  pageSize = Number($('queue-page-size').value);
  offset = 0;
  load();
});
onReviewChange(load);
addEventListener('pageshow', (event) => {
  if (event.persisted) load();
});
$('queue-list').addEventListener('keydown', (event) => {
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
  const items = [...$('queue-list').querySelectorAll('a.queue-item')],
    current = items.indexOf(document.activeElement);
  if (current < 0) return;
  event.preventDefault();
  const index =
    event.key === 'Home'
      ? 0
      : event.key === 'End'
        ? items.length - 1
        : Math.max(0, Math.min(items.length - 1, current + (event.key === 'ArrowDown' ? 1 : -1)));
  items[index]?.focus();
});
load().catch((error) => toast(error.message));

function paintSelection() {
  const all =
    total > 0 && chosen.size === total && visible.every((row) => chosen.has(row.post_key));
  selectResults.textContent = all
    ? 'Bỏ chọn tất cả'
    : total ? 'Chọn tất cả ' + total + ' bài' : 'Chọn tất cả';
  selectResults.setAttribute('aria-pressed', String(all));
  $('select-all-posts').disabled = !visible.length;
  $('bulk-toolbar').hidden = !chosen.size;
  $('bulk-count').textContent = String(chosen.size);
  for (const input of document.querySelectorAll('.content-select')) {
    input.checked = chosen.has(input.dataset.key);
    input.closest('.content-row').classList.toggle('checked', input.checked);
  }
  const count = visible.filter((row) => chosen.has(row.post_key)).length;
  $('select-all-posts').checked = Boolean(visible.length && count === visible.length);
  $('select-all-posts').indeterminate = count > 0 && count < visible.length;
}
$('select-all-posts').addEventListener('change', (event) => {
  for (const row of visible) {
    if (event.target.checked) chosen.set(row.post_key, row.post_id);
    else chosen.delete(row.post_key);
  }
  paintSelection();
});
selectResults.addEventListener('click', async () => {
  if (selectResults.getAttribute('aria-pressed') === 'true') {
    chosen.clear();
    paintSelection();
    return;
  }
  const ticket = ++sequence;
  const params = filters();
  params.set('selection', 'all');
  busy(true);
  try {
    const data = await api('/api/analysis/contents?' + params);
    if (ticket !== sequence) return;
    chosen.clear();
    for (const row of data.items) chosen.set(row.post_key, row.post_id);
    if (data.total !== total || visible.some((row) => !chosen.has(row.post_key))) await load();
    else paintSelection();
  } catch (error) {
    if (ticket === sequence) toast(error.message);
  } finally {
    if (ticket === sequence) busy(false);
  }
});
$('bulk-clear').addEventListener('click', () => {
  chosen.clear();
  paintSelection();
});
$('bulk-export').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const keys = [...chosen.keys()];
    const parts = ['['];
    for (let start = 0; start < keys.length; start += 6) {
      const rows = await Promise.all(
        keys.slice(start, start + 6).map((key) => api('/api/posts/' + encodeURIComponent(key))),
      );
      if (start) parts.push(',');
      parts.push(rows.map((row) => JSON.stringify(row)).join(','));
      button.textContent = 'Đang xuất ' + (start + rows.length) + '/' + keys.length;
    }
    parts.push(']');
    const url = URL.createObjectURL(new Blob(parts, { type: 'application/json;charset=utf-8' })),
      link = el('a');
    link.href = url;
    link.download = 'FBCollector-selected.json';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
    button.textContent = 'Xuất dữ liệu';
  }
});
$('bulk-analyze').addEventListener('click', async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const post_ids = [...chosen.values()];
    if (!post_ids.length) return;
    session.token = (await api('/api/state')).token;
    await api('/api/analysis/ai/batch/start', {
      post_ids,
      scope: 'all',
      expected_total: post_ids.length,
      interval: 15,
    });
    location.assign('/analysis/ai#batch');
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
  }
});

$('queue-reset').addEventListener('click', () => {
  for (const key of [...initial.keys()]) initial.delete(key);
  for (const id of ['queue-level', 'queue-review', 'queue-analysis', 'queue-source', 'queue-search'])
    $(id).value = '';
  sortField.value = defaultSort;
  changeScope();
});
