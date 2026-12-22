import { api, el, iconEl } from './shell.js';
import { date, editorialTone, priorityPill, EDITORIAL_LABELS, REVIEW_OPTIONS, reviewOutcome } from './workspace.js';
import { timedEvidence } from './media.js';
import { commentSentiment } from './comment-sentiment.js';

function disclosure(title, className = 'ai-disclosure', open = false) {
  const node = el('details', className);
  node.open = open;
  node.append(el('summary', '', title));
  return node;
}
function stageAudit(root, record) {
  const steps = record.config_snapshot?.stage_routing;
  if (!steps) return;
  const names = { post: 'Bài viết', image: 'Ảnh · OCR', video: 'Âm thanh/video · phiên âm, OCR' };
  for (const [label, profile] of [
    [names[steps.primary_stage] || 'Nội dung', steps.primary],
    ['Bình luận', steps.comments],
  ]) {
    if (profile)
      root.append(
        el(
          'p',
          'muted',
          label + ': ' + profile.name + ' · ' + profile.model + ' · ' + profile.provider,
        ),
      );
  }
}
function sourceLabel(id) {
  if (id === 'title') return 'Tiêu đề';
  return id.startsWith('kb:')
    ? 'Tài liệu KB đối chiếu'
    : id.startsWith('transcript:')
      ? 'Lời phiên âm'
      : id.startsWith('frame_ocr:')
        ? 'Chữ trong khung hình video'
        : id === 'post' || id === 'post:tail'
          ? 'Nội dung bài viết'
          : id.startsWith('ocr:')
            ? 'Chữ trong ảnh bài viết'
            : id.includes(':ocr:')
              ? 'Chữ trong ảnh bình luận tác giả'
              : 'Bình luận tác giả';
}
const evidenceKey = (item) => JSON.stringify([item.source_id, item.quote, item.media || null]);
export function evidenceNode(record, item) {
  const quote = el('blockquote', 'ai-quote');
  const kind = item.source_id.startsWith('kb:')
    ? 'kb'
    : item.source_id.startsWith('transcript:')
      ? 'audio'
      : item.source_id.includes('ocr:')
        ? 'image'
        : 'text';
  quote.dataset.sourceKind = kind;
  quote.append(
    el('small', 'evidence-source', sourceLabel(item.source_id)),
    el('p', '', item.quote),
  );
  quote.title = 'Nguồn: ' + item.source_id;
  const playback = timedEvidence(record, item);
  if (playback) quote.append(playback);
  const reference = record.input_snapshot?.kb_snapshot?.items.find(
    (entry) => entry.source_id === item.source_id,
  );
  if (reference) {
    const info = el('p', 'muted', reference.title + ' · phiên bản ' + reference.revision);
    try {
      const url = new URL(reference.source_url);
      if (['http:', 'https:'].includes(url.protocol)) {
        const link = el('a', '', 'Mở tài liệu đối chiếu');
        link.href = url.href;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        info.append(' · ', link);
      }
    } catch {}
    quote.append(info);
  }
  return quote;
}
function appendAlertReview(host, record, onSaved) {
  const decision = record.result.alert.decision;
  const choices = REVIEW_OPTIONS[decision];
  if (!choices || !record.can_review || record.stale) return;
  const label = decision === 'ALERT' ? 'Đánh giá cảnh báo' : 'Đánh giá kết quả';
  const group = el('div', 'alert-review');
  group.setAttribute('role', 'group');
  group.setAttribute('aria-label', label);
  const status = el('span', 'alert-review-status');
  status.setAttribute('role', 'status');
  const actions = el('div', 'alert-review-actions');
  group.append(status, actions);
  host.append(group);

  function button(label, handler, className) {
    const node = el('button', className, label);
    node.type = 'button';
    node.addEventListener('click', handler);
    actions.append(node);
    return node;
  }
  function paint(editing = false) {
    const previous = record.human_review?.verdict;
    const saved = choices[previous];
    actions.replaceChildren();
    status.textContent = saved ? 'Đã đánh giá' : label;
    if (saved && !editing) {
      button('Đổi đánh giá', () => paint(true), 'text-button');
      return;
    }
    for (const [verdict, label] of Object.entries(choices)) {
      const tone = editorialTone(reviewOutcome(decision, verdict).level);
      const choice = button(label, () => save(verdict), 'secondary-button signal-' + tone);
      choice.disabled = verdict === previous;
    }
    if (saved) button('Hủy', () => paint(), 'text-button');
  }
  async function save(verdict) {
    for (const node of actions.children) node.disabled = true;
    status.textContent = 'Đang lưu đánh giá…';
    try {
      const saved = await api('/api/analysis/ai/review', {
        assessment_id: record.id,
        expected_review_id: record.human_review?.id ?? null,
        verdict,
        ...(decision === 'CONTEXT_REVIEW' ? { note: choices[verdict] } : {}),
      });
      record.human_review = saved.human_review;
    } catch (error) {
      if (error.code === 'review_conflict') {
        actions.replaceChildren();
        button('Tải lại', () => location.reload(), 'text-button');
      } else {
        paint(true);
      }
      status.textContent = error.message;
      return;
    }
    paint();
    onSaved();
    try {
      localStorage.setItem('fbc-review-updated', String(record.human_review.id));
    } catch {}
  }
  paint();
}

export function renderAIResult(root, record, reviewHost = null, onReviewed = null) {
  root.replaceChildren();
  root.classList.add('ai-report');
  const media = record.input_snapshot?.media_coverage;
  if (media)
    root.append(
      el(
        'p',
        media.without_text ? 'ai-status' : 'muted',
        'Âm thanh/video có văn bản: ' +
          media.with_text +
          ' / ' +
          media.total +
          (media.without_text
            ? '. Còn nội dung media chưa đọc được; kết quả chỉ dựa trên phần đã trích xuất.'
            : '. Đã đưa phiên âm/OCR vào đầu vào phân tích.'),
      ),
    );
  if (record.result.analysis_version === 'editorial-alert-v1') {
    renderEditorial(root, record, reviewHost, onReviewed);
    return;
  }
  // Lịch sử cũ chỉ để đọc. Không suy ra cảnh báo hiện tại từ nhãn cũ.
  const result = record.result;
  root.append(
    el('p', 'ai-verdict', 'Kết quả lưu theo tiêu chí cũ'),
    el('p', 'ai-reason', result.summary || result.reason),
  );
  const seen = new Set();
  for (const item of [...(result.evidence || []), ...(result.claims || [])]) {
    const key = evidenceKey(item);
    if (!item.source_id || !item.quote || seen.has(key)) continue;
    seen.add(key);
    root.append(evidenceNode(record, item));
  }
  const details = disclosure('Dữ liệu và thông tin lần phân tích');
  details.append(
    el('p', 'muted', [date(record.created_at), record.model, record.prompt_version].join(' · ')),
    el('pre', 'archived-result', JSON.stringify(result, null, 2)),
  );
  root.append(details);
}

function renderEditorial(root, record, reviewHost, onReviewed) {
  const value = record.result,
    alert = value.alert,
    title = value.title_analysis;
  const panel = el('section', 'editorial-result');
  panel.setAttribute('aria-label', 'Phân tích theo tiêu chí nội dung');
  const voices = {
    author_endorsed: 'Tác giả trực tiếp thể hiện / tán thành',
    quoted_only: 'Chỉ là nội dung được trích dẫn',
    reported_event: 'Thuật lại sự kiện',
    rejected_by_author: 'Tác giả trích để phản bác',
    unclear: 'Chưa rõ người thể hiện quan điểm',
  };
  const sentiments = {
    positive: 'Tích cực',
    neutral: 'Trung lập',
    negative: 'Tiêu cực',
    mixed: 'Có nhiều sắc thái',
    unclear: 'Chưa rõ',
  };
  const names = {
    C1: 'Phê bình chính sách',
    C2: 'Phản ánh bất cập',
    C3: 'Yêu cầu giải trình',
    C4: 'Miệt thị / xúc phạm',
    C5: 'Cáo buộc sai phạm',
    C6: 'Khái quát tiêu cực',
    C7: 'Mỉa mai / chế giễu',
    C8: 'Kêu gọi hành động ôn hòa',
    C9: 'Đe dọa / kêu gọi bạo lực',
    C10: 'Hành vi khác',
  };
  const support = {
    supported_in_body: 'Phần thân có trình bày căn cứ',
    partially_supported: 'Phần thân trình bày một phần căn cứ',
    not_demonstrated_in_body: 'Phần thân chưa chứng minh sự gắn kết / quy trách nhiệm',
    unclear: 'Chưa đủ ngữ cảnh để đối chiếu',
    not_applicable: 'Không có nhận định tiêu đề cần đối chiếu',
  };
  const header = el('div');
  const heading = el('div', 'editorial-summary-heading');
  const original = el('p', 'muted', 'Phân tích ban đầu · ' + EDITORIAL_LABELS[alert.decision]);
  function paintHeading() {
    const outcome = reviewOutcome(alert.decision, record.human_review?.verdict);
    panel.dataset.decision = outcome.level;
    header.className = 'ai-result-summary editorial-summary signal-' + editorialTone(outcome.level);
    const verdict = el('div');
    verdict.append(
      el('span', 'editorial-eyebrow', outcome.reviewed ? 'KẾT QUẢ SAU ĐÁNH GIÁ' : 'KẾT QUẢ PHÂN TÍCH'),
      el('p', 'ai-verdict', outcome.label || alert.decision),
    );
    const symbol = { ALERT: 'alert', NO_ALERT: 'shield', CONTEXT_REVIEW: 'info' }[outcome.level];
    heading.replaceChildren(iconEl(symbol || 'info', 'editorial-decision-icon'), verdict);
    if (!outcome.reviewed) heading.append(priorityPill(alert.priority));
    original.hidden = !outcome.reviewed;
  }
  paintHeading();
  header.append(heading, original);
  const badges = el('div', 'ai-context-summary');
  if (value.scoring) {
    const scores = value.scoring;
    for (const [key, name] of [
      ['risk', 'Rủi ro'],
      ['confidence', 'Tin cậy'],
      ['coverage', 'Đủ dữ liệu'],
    ]) {
      const points = scores[key] == null ? '—' : scores[key] + '/100';
      badges.append(el('span', '', name + ' ' + points));
    }
  } else {
    badges.append(el('span', '', 'Kết quả trước khi áp dụng bộ điểm'));
  }
  header.append(badges, el('p', 'ai-reason', value.summary), el('p', 'muted', alert.reason));
  panel.append(header);
  appendAlertReview(reviewHost || panel, record, () => {
    paintHeading();
    onReviewed?.(record);
  });
  const counts = el('div', 'editorial-counts');
  counts.setAttribute('aria-label', 'Tóm tắt kết quả');
  for (const [count, label] of [
    [value.findings?.length || 0, 'Phát hiện nội dung'],
    [value.targets?.length || 0, 'Đối tượng được nhắc'],
  ]) {
    const item = el('div');
    item.append(el('strong', '', String(count)), el('span', '', label));
    counts.append(item);
  }
  panel.append(counts, commentSentiment(record));
  const origins = alert.negative_content_origin || [];
  if (
    origins.some((voice) => ['quoted_only', 'reported_event', 'rejected_by_author'].includes(voice))
  )
    panel.append(
      el(
        'p',
        'ai-status',
        'Có nội dung được trích dẫn, thuật lại hoặc phản bác. Không mặc định đây là quan điểm người đăng.',
      ),
    );
  if (record.stale)
    panel.append(el('p', 'ai-status', 'Nội dung nguồn đã thay đổi sau lần phân tích này.'));
  if (record.input_snapshot?.truncated)
    panel.append(el('p', 'ai-status', 'Đầu vào đã bị cắt; kết quả chỉ áp dụng cho phần được gửi.'));
  if (title?.title_text) {
    const box = disclosure(
      'Đối chiếu tiêu đề và phần thân',
      'ai-disclosure editorial-title',
      title.body_support === 'not_demonstrated_in_body',
    );
    box.dataset.support = title.body_support;
    box.append(
      el(
        'p',
        'muted',
        title.title_origin === 'inferred'
          ? 'Tiêu đề suy đoán từ hình thức văn bản'
          : 'Tiêu đề được cung cấp',
      ),
      el('blockquote', 'ai-quote', title.title_text),
      el('p', '', support[title.body_support]),
      el('p', 'muted', title.explanation),
    );
    if (title.body_evidence?.length) {
      const body = disclosure('Căn cứ được trích từ phần thân');
      for (const proof of title.body_evidence) body.append(evidenceNode(record, proof));
      box.append(body);
    }
    panel.append(box);
  }
  if (value.targets?.length) {
    const targets = disclosure('Đối tượng trong bài (' + value.targets.length + ')');
    for (const target of value.targets) {
      const entry = disclosure(
        target.code + ' · ' + target.name_as_written + ' · ' + sentiments[target.sentiment],
        'ai-disclosure',
      );
      if (target.proof) entry.append(evidenceNode(record, target.proof));
      targets.append(entry);
    }
    panel.append(targets);
  }
  if (value.findings?.length) {
    panel.append(
      el('h3', 'ai-section-title', 'Phát hiện nội dung (' + value.findings.length + ')'),
    );
    value.findings.forEach((finding, index) => {
      const row = disclosure(
        finding.label + ' · ' + names[finding.label] + ' · ' + finding.target,
        'ai-disclosure editorial-finding',
        index + 1 === (value.scoring?.finding || 1) && title?.body_support !== 'not_demonstrated_in_body',
      );
      row.dataset.label = finding.label;
      row.append(
        el('p', 'editorial-voice', voices[finding.voice]),
        el('p', 'muted', finding.reason),
      );
      if (finding.score) {
        const score = finding.score;
        const parts = ['Điểm nền ' + score.base];
        if (score.independent_bonus) parts.push('hành vi độc lập +' + score.independent_bonus);
        if (score.comment_bonus) parts.push('bình luận +' + score.comment_bonus);
        row.append(
          el('strong', '', EDITORIAL_LABELS[score.decision] + ' · ' + score.risk + '/100'),
          el('p', 'muted', parts.join(' · ') + ' · Tin cậy ' + score.confidence + '/100'),
          el('p', '', score.reason),
        );
        if (score.basis === 'editorial') row.append(el('small', 'muted', 'Tiêu chí biên tập'));
        if (score.references.length) {
          const refs = score.references.map((ref) => {
            const [article, clause, point] = ref.split('.');
            return 'Điều ' + article + ' khoản ' + clause + (point ? ' điểm ' + point : '');
          });
          row.append(el('small', 'muted', 'Tham chiếu ' + value.scoring.law_id + ' · ' + refs.join(', ')));
        }
        if (!score.matched)
          row.append(el('p', 'ai-status', 'Thiếu trích dẫn nguyên văn · Model tự đánh giá ' + finding.confidence + '/100'));
      }
      if (finding.proof) row.append(evidenceNode(record, finding.proof));
      panel.append(row);
    });
  }
  const audit = disclosure('Thông tin lần phân tích', 'ai-disclosure ai-technical'),
    processing = record.config_snapshot?.response_processing;
  audit.append(
    el(
      'p',
      'muted',
      date(record.created_at) + ' · ' + record.model + ' · ' + record.prompt_version,
    ),
    el(
      'p',
      'muted',
      'Quy tắc: ' +
        (value.priority_policy?.rules_sha256 ||
          record.config_snapshot?.request_contract?.rules_sha256 ||
          ''),
    ),
  );
  if (record.usage?.total_tokens !== undefined)
    audit.append(el('p', 'muted', record.usage.total_tokens + ' token'));
  if (processing)
    audit.append(
      el(
        'p',
        'muted',
        processing.request_count +
          ' yêu cầu model' +
          (processing.comment_request_count !== undefined
            ? ' · Bài viết: ' +
              processing.post_request_count +
              ' · Bình luận: ' +
              processing.comment_request_count
            : processing.preflight
              ? ' · Kiểm tra đầu vào cục bộ'
              : ''),
      ),
    );
  if (record.provider)
    audit.append(
      el('p', 'muted', 'Gateway: ' + record.provider + ' · Yêu cầu: ' + record.requested_model),
    );
  if (record.cached) panel.append(el('p', 'muted', 'Đang dùng kết quả đã lưu, không gọi lại API.'));
  if (record.config_snapshot?.profile_name)
    audit.append(el('p', 'muted', 'Cấu hình: ' + record.config_snapshot.profile_name));
  if (value.scoring) {
    const limits = value.scoring.thresholds;
    audit.append(el('p', 'muted', 'Bộ điểm ' + value.scoring.version));
    if (limits) {
      audit.append(
        el('p', 'muted', 'Ngưỡng cảnh báo · Điểm nền ≥ ' + limits.risk +
          ' · Tin cậy ≥ ' + limits.confidence + ' · Đủ dữ liệu ≥ ' + limits.coverage),
        el('p', 'muted', 'Khi thiếu trích dẫn, model phải tự đánh giá từ ' +
          limits.without_quote + '/100 để được xét ngoại lệ về độ tin cậy.'),
      );
    }
  }
  stageAudit(audit, record);
  panel.append(
    audit,
    el(
      'p',
      'ai-footnote',
      'Cảnh báo mô tả nội dung và mức ưu tiên, không phải kết luận sai sự thật, vi phạm pháp luật hay động cơ người đăng.',
    ),
  );
  root.append(panel);
}

export async function loadAIHistory(root, postId) {
  const data = await api('/api/analysis/ai/posts/' + postId);
  if (!data.items.length) {
    root.replaceChildren(el('p', 'empty', 'Bài này chưa có kết quả phân tích.'));
    return false;
  }
  renderAIResult(root, data.items[0]);
  if (data.items.length > 1) {
    const history = el('details'),
      body = el('div');
    history.append(
      el(
        'summary',
        '',
        'Các lần phân tích trước (' + (data.items.length - 1) + ', tối đa 20 lần gần nhất)',
      ),
      body,
    );
    for (const item of data.items.slice(1)) {
      const entry = el('details'),
        result = el('div');
      entry.append(el('summary', '', date(item.created_at) + ' · ' + item.model), result);
      entry.addEventListener('toggle', () => {
        if (entry.open && !result.dataset.loaded) {
          renderAIResult(result, item);
          result.dataset.loaded = 'true';
        }
      });
      body.append(entry);
    }
    root.append(history);
  }
  return true;
}

// Chỉ đọc lịch sử đã lưu; không gọi mô hình AI.
export function aiPostPanel(postId, onReviewed) {
  const panel = el('div', 'ai-form'),
    link = el('a', 'primary-button', 'Mở phân tích cho bài này');
  link.href = '/analysis/ai?selected=' + encodeURIComponent(postId);
  const result = el('div', 'ai-inline-result');
  result.append(el('p', 'muted', 'Đang đọc kết quả AI đã lưu…'));
  panel.append(result, link);
  api('/api/analysis/ai/posts/' + encodeURIComponent(postId))
    .then((data) => {
      if (data.items.length) renderAIResult(result, data.items[0], null, onReviewed);
      else result.replaceChildren(el('p', 'empty', 'Bài này chưa có kết quả AI đã lưu.'));
    })
    .catch((error) =>
      result.replaceChildren(el('p', 'empty', 'Chưa đọc được kết quả AI. ' + error.message)),
    );
  return panel;
}
