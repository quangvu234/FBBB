// Khung điều hướng và trạng thái dùng chung; dữ liệu từ API được gán bằng textContent.
import {$, api, el, fmt, iconEl, initTheme, renderIcons, session, showBrowserState, toast} from './shell.js';
import {initMaterialUX} from './material-ux.js';

export const STATUS = {running:'Đang chạy', completed:'Hoàn tất', partial:'Một phần', failed:'Có lỗi', cancelled:'Đã dừng', interrupted:'Gián đoạn', idle:'Sẵn sàng', stopping:'Đang dừng'};
export const date = value => value && !Number.isNaN(new Date(value).getTime()) ? new Date(value).toLocaleString('vi-VN', {day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}) : '—';
export function statusPill(status) { return el('span', `status-badge ${status}`, STATUS[status] || status); }
export function aiPill(value){
  if(!value)return el('span','risk-pill unassessed','Chưa phân tích AI');
  const names={scam:'AI: Có dấu hiệu lừa đảo',legit:'AI: Có vẻ hợp lệ',uncertain:'AI: Chưa đủ thông tin'};
  const levels={scam:'high',legit:'low',uncertain:'medium'};
  return el('span',value.stale?'risk-pill unassessed':'risk-pill risk-'+(levels[value.label]||'medium'),value.stale?'AI: Cần phân tích lại':names[value.label]||'AI: Chưa rõ');
}
export function analysisMethods(items=[]){
  const box=el('span','analysis-methods');
  if(!items.length)return box;
  box.setAttribute('aria-label','Phương pháp đã phân tích');
  box.append(el('span','analysis-method-caption','Đã phân tích bằng:'));
  for(const item of items){
    if(item.method!=='ai')continue;
    const name='AI';
    const badge=el('span','analysis-method-badge method-'+item.method+(item.stale?' method-stale':''),name+(item.stale?' · Cần phân tích lại':''));
    badge.title='Đã phân tích bằng '+name+(item.analyzed_at?' · '+date(item.analyzed_at):'')+(item.model?' · '+item.model:'')+
      (item.stale?' · Nội dung đã thay đổi sau lần phân tích.':item.stale===null?' · Chưa có thông tin đối chiếu phiên bản nội dung.':'');
    box.append(badge);
  }
  return box;
}

function analysisMenu(parent, active) {
  const pages = [
    ['/analysis','Tổng quan'], ['/analysis/results','Kết quả phân tích'],
    ['/analysis/ai','Phân tích AI'], ['/analysis/actors','Tác giả & nơi đăng'],
    ['/analysis/entities','Thông tin liên hệ'],
    ['/analysis/keywords','Quản lý từ khóa'],
    ['/analysis/sources','Nguồn theo dõi'], ['/analysis/import','Nhập dữ liệu'],
    ['/analysis/runs','Nhật ký thu thập'], ['/analysis/tools','Hướng dẫn chức năng']
  ];
  const group=el('div','analysis-nav');
  const toggle=el('button','nav-link analysis-toggle'+(active ? ' active' : ''));
  toggle.type='button'; toggle.title='Phân tích';
  toggle.setAttribute('aria-label','Phân tích');
  toggle.setAttribute('aria-controls','analysis-submenu');
  toggle.append(iconEl('shield'),el('span','nav-text','Phân tích'));
  const count=el('span','nav-count'); count.id='nav-flagged'; count.hidden=true;
  toggle.append(count,iconEl('chevronRight','analysis-caret'));
  const submenu=el('div','analysis-submenu'); submenu.id='analysis-submenu';
  const links=el('nav'); links.setAttribute('aria-label','Các trang Phân tích');
  const current=location.pathname.replace(/\/$/,'') || '/';
  const sections={
    '/analysis':['Phân tích & kết quả','shield'],
    '/analysis/actors':['Tra cứu dữ liệu','search'],
    '/analysis/keywords':['Chuẩn bị dữ liệu','database'],
    '/analysis/runs':['Nhật ký','clock']
  };
  let sectionGroup;
  for (const [href,label] of pages) {
    if (sections[href]) {
      const [name,symbol]=sections[href];
      sectionGroup=el('div','analysis-nav-section');
      const heading=el('h3','nav-section-label');heading.id='nav-group-'+href.split('/').at(-1);
      heading.append(iconEl(symbol),el('span','',name));
      sectionGroup.setAttribute('role','group');sectionGroup.setAttribute('aria-labelledby',heading.id);
      sectionGroup.append(heading);links.append(sectionGroup);
    }
    const link=el('a','analysis-sub-link'+(href===current ? ' active' : ''),label);
    link.href=href;
    if (href===current) link.setAttribute('aria-current','page');
    if (['/analysis/keywords','/analysis/runs','/analysis/tools'].includes(href)) link.classList.add('subsection-start');
    sectionGroup.append(link);
  }
  submenu.append(links); group.append(toggle,submenu); parent.append(group);
  const sidebar=parent.closest('.sidebar');
  const mobile=matchMedia('(max-width:600px)');
  let savedOpen=false,savedScroll=0;
  try {
    savedOpen=sessionStorage.getItem('fbc-analysis-nav-open')==='true';
    savedScroll=Number(sessionStorage.getItem('fbc-sidebar-scroll')) || 0;
  } catch { /* Restricted storage: navigation still works within the current page. */ }
  function setOpen(open,remember=true) {
    toggle.setAttribute('aria-expanded',String(open)); submenu.hidden=!open;
    document.body.dataset.analysisNavOpen=String(open);
    if (remember) {
      try {sessionStorage.setItem('fbc-analysis-nav-open',String(open));} catch { /* Optional preference. */ }
    }
  }
  // Mobile navigation covers the content, so a destination dismisses it on small screens.
  setOpen(savedOpen && !mobile.matches,false);
  if (!submenu.hidden) requestAnimationFrame(()=>{sidebar.scrollTop=savedScroll;});
  function rememberScroll() {
    if (!submenu.hidden) {
      try {sessionStorage.setItem('fbc-sidebar-scroll',String(sidebar.scrollTop));} catch { /* Optional preference. */ }
    }
  }
  sidebar.addEventListener('scroll',rememberScroll,{passive:true});
  addEventListener('pagehide',rememberScroll);
  mobile.addEventListener('change',event=>{
    if (event.matches) {rememberScroll();setOpen(false,false);}
  });
  toggle.addEventListener('click',()=>setOpen(toggle.getAttribute('aria-expanded')!=='true'));
  group.addEventListener('keydown',event=>{
    if (event.key==='Escape' && !submenu.hidden) { setOpen(false); toggle.focus({preventScroll:true}); }
  });
}

export function initLayout(page, onTheme) {
  document.body.dataset.page = page;
  const sidebar = $('app-sidebar');
  sidebar.innerHTML = `<a class="brand" href="/"><span class="brand-mark">F</span><span class="brand-name">FB Collector</span></a>
    <nav class="nav" aria-label="Điều hướng chính"></nav><div class="sidebar-bottom">
    <a class="nav-link" href="/analysis/ai"><span data-icon="filter"></span><span class="nav-text">Cài đặt</span></a>
    <button id="theme-toggle" class="sidebar-button ghost" type="button"></button></div>`;
  for (const [key, href, label, icon] of [['dashboard','/dashboard','Dashboard','grid'],['collect','/','Thu thập','layers'],['posts','/posts','Bài viết','document'],['analysis','/analysis','Phân tích','shield'],['history','/history','Lịch sử','clock']]) {
    if (key==='analysis') { analysisMenu(sidebar.querySelector('nav'),page==='analysis'); continue; }
    const a = el('a', `nav-link ${key === page ? 'active' : ''}`); a.href = href; a.title = label;
    if (key === page) a.setAttribute('aria-current', 'page');
    a.append(iconEl(icon), el('span', 'nav-text', label));
    if (key === 'posts') { const count = el('span', 'nav-count', ''); count.id = 'nav-count'; a.append(count); }
    sidebar.querySelector('nav').append(a);
  }
  const browser = document.querySelector('[data-browser-controls]');
  if (browser) browser.innerHTML = `<div class="browser-status"><i id="browser-dot"></i><span id="browser-state">Đang kiểm tra Chrome…</span></div>
    <button id="open-browser" class="secondary-button" type="button"><span data-icon="external"></span>Mở Chrome</button>`;
  renderIcons(); initTheme(onTheme); initMaterialUX();
  $('open-browser')?.addEventListener('click', async () => {
    const b = $('open-browser'); b.disabled = true;
    try { await api('/api/browser', {}); toast('Đang mở Chrome của project…'); dispatchEvent(new Event('workspace-refresh')); }
    catch (error) { toast(error.message); b.disabled = false; }
  });
}

export function paintState(state) {
  session.token = state.token;
  for (const key of ['posts','comments','images']) if ($(`stat-${key}`)) $(`stat-${key}`).textContent = fmt(state.stats[key]);
  if ($('nav-count')) $('nav-count').textContent = fmt(state.stats.posts);
  showBrowserState(state.browser_ready);
  if ($('connection-error')) $('connection-error').hidden = true;
  if ($('open-browser')) $('open-browser').disabled = Boolean(state.current && ['running','stopping'].includes(state.current.status));
}

export function pollState(onState, interval = 3000) {
  let pending = false;
  async function poll() {
    if (pending) return;
    pending = true;
    try { const state = await api('/api/state'); paintState(state); try { await onState?.(state); } catch (error) { toast(error.message); } }
    catch (error) { session.token = ''; if ($('connection-error')) $('connection-error').hidden = false; }
    finally { pending = false; }
  }
  addEventListener('workspace-refresh', poll);
  poll(); const timer = setInterval(poll, interval);
  addEventListener('pagehide', () => clearInterval(timer), {once:true});
  return poll;
}
