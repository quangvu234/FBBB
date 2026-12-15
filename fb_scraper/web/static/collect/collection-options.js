import {$,api} from './shell.js';

let callback=()=>{},loaded=false,loading=false,fetchingModels=false,touched=false,locked=false;
export const hasAI=mode=>mode==='ai';
export const analysisName=mode=>(mode==='ai'?'AI':'Không phân tích ngay');
export function analysisMode(){
  return document.querySelector('input[name="analysis_mode"]:checked')?'ai':'none';
}
export function analysisReady(){return !hasAI(analysisMode())||(!loading&&loaded&&Boolean($('crawl-ai-model').value.trim()));}
export function selectedAIModel(){return hasAI(analysisMode())?$('crawl-ai-model').value.trim():null;}
export function lockAnalysisOptions(value){
  locked=value;
  document.querySelectorAll('input[name="analysis_mode"]').forEach(input=>{input.disabled=locked;});
  $('crawl-ai-options').hidden=!hasAI(analysisMode());
  $('crawl-ai-model').disabled=locked||!hasAI(analysisMode());
  $('crawl-ai-model').required=hasAI(analysisMode());
  $('crawl-ai-load-models').disabled=locked||fetchingModels;
  $('crawl-ai-config').hidden=!hasAI(analysisMode());
  $('analysis-mode-help').textContent=hasAI(analysisMode())?'AI dùng token của FreeLLMAPI. Model/profile chỉ áp dụng cho lượt này.':'Chỉ thu thập và lưu dữ liệu. Có thể phân tích AI sau tại trang Phân tích AI.';
}
async function loadConfig(){
  loading=true;callback();
  try{
    const data=await api('/api/analysis/ai/config');
    if(!touched)$('crawl-ai-model').value=data.model;
    $('crawl-ai-models').replaceChildren(...[...new Set([...data.models,data.model])].map(model=>new Option(model,model)));
    $('crawl-ai-model-status').textContent=data.configured?'Đang dùng cấu hình FreeLLMAPI đã lưu. Có thể đổi model/profile cho lượt này.':'Chưa có Unified API key. Hãy cấu hình FreeLLMAPI trước khi bắt đầu.';
    loaded=true;
  }catch(error){$('crawl-ai-model-status').textContent=error.message;}
  finally{loading=false;callback();}
}
export function initAnalysisOptions(onChange){
  callback=onChange;
  if(hasAI(analysisMode()))loadConfig();
  document.querySelectorAll('input[name="analysis_mode"]').forEach(input=>input.addEventListener('change',()=>{
    if(hasAI(analysisMode())&&!loaded&&!loading)loadConfig();
    callback();
  }));
  $('crawl-ai-model').addEventListener('input',()=>{touched=true;callback();});
  $('crawl-ai-load-models').addEventListener('click',async()=>{
    if(fetchingModels||locked)return;
    fetchingModels=true;callback();$('crawl-ai-model-status').textContent='Đang đọc danh sách model từ FreeLLMAPI…';
    try{
      const data=await api('/api/analysis/ai/test',{});
      const models=[...new Set([...data.models,'auto',...Array.from($('crawl-ai-models').options).map(option=>option.value)])];
      $('crawl-ai-models').replaceChildren(...models.map(model=>new Option(model,model)));
      $('crawl-ai-model-status').textContent='Đã đọc '+data.models.length+' model/profile. Thao tác này không phân tích bài hoặc dùng token suy luận.';
    }catch(error){$('crawl-ai-model-status').textContent=error.message;}
    finally{fetchingModels=false;callback();}
  });
}
