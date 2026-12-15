import {$,api,el,fmt} from './shell.js';
import {openPost} from './analysis-results.js';
import {guard} from './analysis-ui.js';
export async function loadOverview() {
  const report=await api('/api/analysis/overview');
  const metrics=report.metrics;
  $('overview-metrics').replaceChildren(...[
    ['posts','Bài viết'],['ai_analyzed','Đã phân tích AI'],['ai_scam','Có dấu hiệu lừa đảo'],
    ['ai_uncertain','Chưa đủ thông tin'],['unassessed','Chưa có kết quả AI hiện hành']
  ].map(([key,label])=>{
    const card=el('article','panel card');card.append(el('h2','',label),el('strong','metric-value',fmt(metrics[key])));return card;
  }));
  const box=$('overview-alerts');box.replaceChildren();
  for(const item of report.alerts){
    const row=el('article','panel card');const button=el('button','text-button','Bài #'+item.post_id+' · Xem bằng chứng');
    button.type='button';button.addEventListener('click',guard(()=>openPost(item.post_id)));
    row.append(button,el('p','',item.ai_reason||'Chưa có giải thích.'));
    if(item.ai_quote)row.append(el('blockquote','',item.ai_quote));box.append(row);
  }
  if(!report.alerts.length)box.append(el('p','empty','Chưa có cảnh báo AI.'));
}
