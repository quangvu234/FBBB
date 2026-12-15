// Mỗi URL chỉ khởi tạo chức năng của trang đang mở.
import {$, api} from './shell.js';
import {initLayout, paintState} from './workspace.js';
import {guard, openResults} from './analysis-ui.js';
import {initResults, loadPosts, openPost, setFilters} from './analysis-results.js';
import {loadOverview} from './analysis-overview.js';
import {initAIPage, loadAIPage} from './ai.js';
import {initActors, loadActors} from './analysis-actors.js';
import {initResearch, loadRuns, loadEntities} from './analysis-provenance.js';
import {initConfig, loadImports, loadKeywords, loadSources} from './analysis-config.js';

const page=document.body.dataset.analysisPage || 'overview';
const loaders={
  overview:loadOverview, results:loadPosts, tools:async()=>{},
  ai:loadAIPage, actors:loadActors, entities:loadEntities,
  keywords:loadKeywords, sources:loadSources,
  import:loadImports, runs:loadRuns
};
async function refresh() { await loaders[page](); }
async function poll() {
  try {
    const state=await api('/api/state'); paintState(state);
    const running=state.current && ['running','stopping'].includes(state.current.status);
    if ($('job-pill')) $('job-pill').hidden=!running;
  } catch { $('connection-error').hidden=false; }
}

async function boot() {
  const hash=location.hash.slice(1), legacy=hash==='review'?'results':hash;
  if (Object.hasOwn(loaders,legacy)) {
    const target=legacy==='overview' ? '/analysis' : '/analysis/'+legacy;
    location.replace(target+location.search);
    return;
  }
  initLayout('analysis');
  await poll();
  const timer=setInterval(poll,5000);
  addEventListener('pagehide',()=>clearInterval(timer),{once:true});
  initResults();
  initConfig(()=>guard(refresh)());
  initResearch();
  if (page==='ai') initAIPage();
  if (page==='actors') initActors(openResults);
  if (page==='results') {
    const params=new URLSearchParams(location.search), values=Object.fromEntries(params);
    if (params.has('ids')) values.ids=params.get('ids').split(',').filter(id=>/^\d+$/.test(id)).map(Number);
    setFilters(values);
  }
  await refresh();
  const shared=Number(new URLSearchParams(location.search).get('post'));
  if (shared) await openPost(shared);
}
guard(boot)();
