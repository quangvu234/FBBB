import {$, el, fmt} from './shell.js';

const levels = {
  HIGH: {name:'Cao', label:'scam', description:'AI thấy dấu hiệu lừa đảo', tone:'high'},
  MEDIUM: {name:'Trung bình', label:'uncertain', description:'AI chưa chắc chắn · cần thêm thông tin', tone:'medium'},
  LOW: {name:'Thấp', label:'legit', description:'AI nhận định có vẻ hợp lệ', tone:'low'}
};
let selectedLevel = 'all';

function resultUrl(report, label) {
  const params = new URLSearchParams({period:report.from ? 'custom' : 'all', level:label});
  if (report.from) { params.set('from',report.from); params.set('to',report.to); }
  if (report.origin) params.set('origin',report.origin);
  return '/analysis/results?'+params;
}

export function aiSummary(m) {
  const box=$('ai-summary');box.replaceChildren();
  for(const [key,label,tone] of [['ai_analyzed','Đã phân tích',''],['ai_scam','Cao · Có dấu hiệu lừa đảo','scam'],
    ['ai_uncertain','Trung bình · Chưa chắc chắn','uncertain'],['ai_legit','Thấp · Có vẻ hợp lệ','legit']]) {
    const item=el('div','dash-ai-stat '+tone);item.append(el('strong','',fmt(m[key])),el('span','',label));box.append(item);
  }
  $('ai-summary-note').textContent='Chỉ tính kết quả AI mới nhất còn phù hợp với dữ liệu. '+
    fmt(m.ai_stale)+' bài cần phân tích lại · '+fmt(m.ai_missing_evidence)+' kết quả chưa có trích dẫn.';
}

export function alerts(report) {
  const filters=$('dashboard-level-filters');filters.replaceChildren();
  const counts=Object.fromEntries(report.assessment_groups.map(group=>[group.level,group.total]));
  for (const [key,name] of [['all','Tất cả'],...Object.entries(levels).map(([key,value])=>[key,value.name])]) {
    const count=key==='all' ? report.metrics.ai_analyzed : counts[key];
    const button=el('button','dash-level-filter',name+' · '+fmt(count));button.type='button';button.dataset.level=key;
    button.addEventListener('click',()=>{selectedLevel=key;renderGroups(report);});filters.append(button);
  }
  $('dashboard-alert-caption').textContent=fmt(report.metrics.ai_analyzed)+
    ' bài đã phân tích · Hiển thị cả ba mức, tối đa 5 bài mới nhất mỗi mức.';
  const missing=$('dashboard-unassessed');missing.replaceChildren();
  missing.append(fmt(report.metrics.unassessed)+' bài chưa có kết quả AI hiện hành. ');
  if(report.metrics.unassessed>report.metrics.ai_stale) {
    const link=el('a','dash-link','Xem bài chưa phân tích →');
    link.href=resultUrl(report,'UNASSESSED');missing.append(link);
  }
  if(report.metrics.ai_stale) {
    const link=el('a','dash-link',fmt(report.metrics.ai_stale)+' bài cần phân tích lại →');
    link.href=resultUrl(report,'stale');missing.append(' · ',link);
  }
  renderGroups(report);
}

function renderGroups(report) {
  for(const button of $('dashboard-level-filters').children)button.setAttribute('aria-pressed',String(button.dataset.level===selectedLevel));
  const box=$('dashboard-alert-list');box.replaceChildren();
  box.classList.toggle('single-level',selectedLevel!=='all');
  for(const group of report.assessment_groups) {
    if(selectedLevel!=='all' && group.level!==selectedLevel)continue;
    const level=levels[group.level],section=el('section','dash-result-group level-'+level.tone);
    section.dataset.level=group.level;section.setAttribute('aria-label','Mức '+level.name);
    const heading=el('header','dash-group-heading'),title=el('h3','',level.name);
    title.append(el('span','dash-group-count',fmt(group.total)));
    heading.append(title,el('p','',level.description));section.append(heading);
    if(!group.items.length)section.append(el('p','dash-group-empty','Chưa có bài ở mức này trong bộ lọc hiện tại.'));
    for(const item of group.items)section.append(resultCard(item,level));
    if(group.total) {
      const link=el('a','dash-link dash-group-more','Xem tất cả '+fmt(group.total)+' bài mức '+level.name.toLowerCase()+' →');
      link.href=resultUrl(report,group.label);section.append(link);
    }
    box.append(section);
  }
}

function resultCard(item, level) {
  const card=el('article','dash-alert'),head=el('div','dash-alert-head');
  const title=el('a','dash-alert-title','Bài #'+item.post_id+' · Xem bằng chứng →');
  title.href='/posts?'+new URLSearchParams({post:item.post_key,tab:'ai'});head.append(title);
  const badges=el('div','dash-alert-badges');
  badges.append(el('span','dash-alert-badge','AI · '+level.name));head.append(badges);card.append(head);
  card.append(el('p','dash-alert-reason',item.ai_reason || 'Chưa có giải thích đã lưu.'));
  if(item.ai_quote)card.append(el('blockquote','dash-alert-quote','Trích bằng chứng: “'+item.ai_quote+'”'));
  else card.append(el('p','dash-note','Kết quả này chưa có trích dẫn để đối chiếu.'));
  card.append(el('small','muted',item.ai_model+' · '+fmt(item.ai_evidence_count)+' trích dẫn trong chi tiết bài'));
  return card;
}
