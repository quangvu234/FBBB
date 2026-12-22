import { $, api } from './shell.js';

let model = null;
let message = 'Đang đọc cấu hình mặc định…';
export const hasAI = (mode) => mode === 'ai';
export const analysisName = (mode) => (hasAI(mode) ? 'Phân tích' : 'Không phân tích ngay');
export const analysisMode = () => document.querySelector('input[name="analysis_mode"]:checked') ? 'ai' : 'none';
export const analysisReady = () => !hasAI(analysisMode()) || Boolean(model);
export const selectedAIModel = () => hasAI(analysisMode()) ? model : null;

export function lockAnalysisOptions(locked) {
  document.querySelector('input[name="analysis_mode"]').disabled = locked;
  const enabled = hasAI(analysisMode());
  $('crawl-ai-config').hidden = !enabled;
  $('analysis-mode-help').textContent = enabled ? message : 'Chỉ thu thập và phân tích sau.';
}

export function initAnalysisOptions(onChange) {
  addEventListener('focus', () => refreshModel(onChange));
  refreshModel(onChange);
}

async function refreshModel(onChange) {
  try {
    const data = await api('/api/analysis/ai/config');
    model = data.configured ? data.model : null;
    message = model ? 'Model mặc định · ' + model : 'Hãy lưu API key cho cấu hình mặc định.';
  } catch (error) {
    model = null;
    message = error.message;
  }
  onChange();
}
