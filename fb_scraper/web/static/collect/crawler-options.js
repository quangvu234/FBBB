import {$,api} from './shell.js';

let loading=false,ready=false,locked=false,loaded=false,changed=()=>{};
const selected=()=>document.querySelector('input[name="crawler"]:checked')?.value||'dom';
export const crawlerReady=()=>selected()==='dom'||(!loading&&ready&&Boolean($('browser-use-model').value.trim()));
export const crawlerPayload=()=>({crawler:selected(),browser_use_model:selected()==='browser_use'?$('browser-use-model').value.trim():null,
  browser_use_max_steps:Number($('browser-use-steps').value)});
export function lockCrawlerOptions(value){
  locked=value;
  document.querySelectorAll('input[name="crawler"]').forEach(input=>{input.disabled=value;});
  const active=selected()==='browser_use';$('browser-use-options').hidden=!active;
  $('browser-use-refresh').disabled=value||loading;
  for(const id of ['browser-use-model','browser-use-steps']){$(id).disabled=value||!active;$(id).required=active;}
}
async function load(){
  loading=true;changed();
  try{
    const [packages,settings]=await Promise.all([api('/api/collectors'),api('/api/analysis/ai/config')]);
    ready=packages.browser_use.ready&&settings.configured;loaded=true;
    const models=[...new Set(['auto:browser-agent',...settings.models,settings.model])];
    $('browser-use-models').replaceChildren(...models.map(model=>new Option(model,model)));
    $('browser-use-status').textContent=!packages.browser_use.ready?'Chưa cài Browser Use đúng phiên bản. Xem hướng dẫn trong README.':
      !settings.configured?'Chưa có Unified API key. Mở Cấu hình FreeLLMAPI để thiết lập.':
      'Browser Use '+packages.browser_use.installed_version+' đã sẵn sàng. Dùng kết nối FreeLLMAPI đã lưu.';
  }catch(error){ready=false;$('browser-use-status').textContent=error.message;}
  finally{loading=false;changed();}
}
export function initCrawlerOptions(onChange){
  changed=onChange;
  document.querySelectorAll('input[name="crawler"]').forEach(input=>input.addEventListener('change',()=>{
    if(selected()==='browser_use'&&!loaded&&!loading)load();changed();
  }));
  $('browser-use-model').addEventListener('input',changed);
  $('browser-use-refresh').addEventListener('click',()=>{if(!loading&&!locked)load();});
}
