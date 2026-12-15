import {$,api,el,toast} from './shell.js';
import {loadAIHistory,renderAIResult} from './ai-result.js';
import {batchActive,configureBatch,initBatch,loadBatch} from './ai-batch.js';

const base='/api/analysis/ai/';
let configured=false,dirty=false,busy=false,keySource='none',historyRequest=0;
let postOffset=0,postTotal=0,selectedPost=null;
const aiName=()=>'FreeLLMAPI';
function status(text){$('ai-status').textContent=text;}
async function analyzeAI(request){
  $('ai-error').hidden=true;
  try{return await api(base+'analyze',request);}
  catch(error){
    $('ai-error').textContent='Lần phân tích này chưa có kết quả mới. '+error.message;
    $('ai-error').hidden=false;throw error;
  }
}
function updateRun(){
  const running=batchActive();
  $('ai-run').disabled=!configured||dirty||busy||running;
  $('ai-dirty').hidden=!dirty;
  $('ai-config').querySelectorAll('input,select,button').forEach(control=>{control.disabled=busy||running;});
  $('ai-clear-key').disabled=keySource!=='local'||dirty||busy||running;
  $('ai-test').disabled=!configured||dirty||busy||running;
  $('ai-prev').disabled=busy||postOffset===0;
  $('ai-next').disabled=busy||postOffset+50>=postTotal;
  configureBatch(configured,dirty||busy);
}
function paintConfig(data){
  dirty=false;configured=data.configured;keySource=data.key_source;
  $('ai-limit').value=data.max_input_chars;$('ai-timeout').value=data.timeout;
  $('ai-base-url').value=data.base_url;$('ai-model').value=data.model;
  $('ai-redact').checked=data.redact_contacts;$('ai-comments').checked=data.include_author_comments;
  $('ai-auto-repair').checked=data.auto_repair;
  $('ai-key-help').textContent='Lưu cục bộ: '+data.key_storage+'. Key không được trả lại trình duyệt.';
  $('ai-available-models').replaceChildren(...data.models.map(model=>new Option(model,model)));
  $('ai-key').value='';$('ai-key').placeholder=configured?'Đã có key · để trống để giữ':'Nhập Unified API key';
  $('ai-run').textContent='Phân tích bằng FreeLLMAPI';
  status(configured?'Đã cấu hình FreeLLMAPI ('+(keySource==='environment'?'biến môi trường':'lưu trên máy')+').':'Chưa có Unified API key FreeLLMAPI.');
  updateRun();
}
function payload(){
  if ($('ai-mode').value==='paste') return {text:$('ai-text').value};
  const id=Number($('ai-post').value);if(!id)throw new Error('Hãy chọn một bài đã thu thập.');return {post_id:id};
}
async function act(button,callback){
  if(busy)return;
  const controls=[...document.querySelectorAll('.ai-layout input,.ai-layout select,.ai-layout textarea,.ai-layout button')];
  const previous=controls.map(control=>control.disabled);
  busy=true;controls.forEach(control=>{control.disabled=true;});button.disabled=true;updateRun();
  try{await callback();}catch(error){toast(error.message);status(error.message);}
  finally{busy=false;controls.forEach((control,index)=>{control.disabled=previous[index];});button.disabled=false;updateRun();}
}
async function showHistory(){
  const sequence=++historyRequest;
  $('ai-error').hidden=true;
  const root=$('ai-result');$('ai-preview-result').hidden=true;
  if($('ai-mode').value==='paste'){root.replaceChildren(el('p','empty','Dán văn bản rồi bấm nút Phân tích.'));return;}
  const id=Number($('ai-post').value);
  $('ai-review-link').href='/analysis/results'+(id?'?post='+id:'');
  if(!id){root.replaceChildren(el('p','empty','Chưa có bài để phân tích. Hãy thu thập hoặc dán văn bản.'));return;}
  const content=el('div');await loadAIHistory(content,id);
  if(sequence===historyRequest)root.replaceChildren(...content.childNodes);
}
async function searchPosts(selected){
  const params=new URLSearchParams({limit:'50',offset:String(postOffset),q:$('ai-search').value});
  if(selected)params.set('ids',String(selected));
  const data=await api(base+'posts?'+params);
  postTotal=data.total;
  $('ai-post').replaceChildren(...data.items.map(p=>new Option('#'+p.post_id+' · '+(p.preview||'(Không có văn bản)').slice(0,100),p.post_id)));
  if(!data.items.length)$('ai-post').append(new Option('Không tìm thấy bài',''));
  $('ai-page-info').textContent=postTotal ? (postOffset+1)+'–'+Math.min(postOffset+50,postTotal)+' / '+postTotal+' bài' : '0 bài';
  updateRun();
  await showHistory();
}
export async function loadAIPage(){
  paintConfig(await api(base+'config'));
  await loadBatch();
  selectedPost=Number(new URLSearchParams(location.search).get('selected'))||null;
  await searchPosts(selectedPost);
}
export function initAIPage(){
  initBatch((_active,finished)=>{updateRun();if(finished)showHistory().catch(error=>toast(error.message));});
  $('ai-config').addEventListener('input',()=>{dirty=true;updateRun();});
  $('ai-config').addEventListener('submit',event=>{
    event.preventDefault();act(event.submitter,async()=>{
      const settings={base_url:$('ai-base-url').value,
        api_key:$('ai-key').value,model:$('ai-model').value,
        max_input_chars:Number($('ai-limit').value),timeout:Number($('ai-timeout').value),
        redact_contacts:$('ai-redact').checked,include_author_comments:$('ai-comments').checked,
        auto_repair:$('ai-auto-repair').checked};
      const saved=await api(base+'config',settings);paintConfig(saved);toast('Đã lưu cấu hình '+aiName()+'.');
    });
  });
  $('ai-test').addEventListener('click',event=>act(event.currentTarget,async()=>{
    const data=await api(base+'test',{});status(data.message);
    $('ai-available-models').replaceChildren(...data.models.map(model=>new Option(model,model)));
  }));
  $('ai-clear-key').addEventListener('click',event=>act(event.currentTarget,async()=>{paintConfig(await api(base+'clear-key',{}));toast('Đã xóa key lưu cục bộ.');}));
  $('ai-mode').addEventListener('change',()=>{
    const paste=$('ai-mode').value==='paste';$('ai-saved').hidden=paste;$('ai-paste').hidden=!paste;
    showHistory().catch(error=>toast(error.message));
  });
  $('ai-post').addEventListener('change',()=>showHistory().catch(error=>toast(error.message)));
  $('ai-search-button').addEventListener('click',event=>act(event.currentTarget,()=>{postOffset=0;selectedPost=null;return searchPosts();}));
  for(const [id,direction] of [['ai-prev',-1],['ai-next',1]])$(id).addEventListener('click',event=>act(event.currentTarget,()=>{
    postOffset=Math.max(0,postOffset+direction*50);return searchPosts(selectedPost);
  }));
  $('ai-search').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();$('ai-search-button').click();}});
  $('ai-preview').addEventListener('click',event=>act(event.currentTarget,async()=>{
    if(dirty)throw new Error('Hãy lưu cấu hình trước khi xem trước.');
    const data=await api(base+'preview',payload()),root=$('ai-preview-result');root.hidden=false;root.replaceChildren();
    root.append(el('h3','','Nội dung sẽ gửi · '+data.characters+' ký tự'+(data.truncated?' · Đã cắt bớt':'')));
    for(const segment of data.segments)root.append(el('h4','',segment.source_id),el('pre','ai-preview',segment.text));
  }));
  $('ai-analyze').addEventListener('submit',event=>{
    event.preventDefault();act($('ai-run'),async()=>{
      if(dirty||!configured)throw new Error('Hãy lưu cấu hình và API key trước.');
      historyRequest++;
      $('ai-run').textContent='Đang phân tích…';
      try{
        const record=await analyzeAI(payload());renderAIResult($('ai-result'),record);
        if(record.cached){
          const again=el('button','text-button','Phân tích lại bằng API (dùng token)');again.type='button';
          again.addEventListener('click',()=>act(again,async()=>renderAIResult($('ai-result'),await analyzeAI({...payload(),force:true}))));
          $('ai-result').append(again);
        }
        status(record.cached?'Đã dùng kết quả có sẵn.':'Đã nhận kết quả '+aiName()+'. Mở bài để xem nội dung và bằng chứng.');
      }finally{$('ai-run').textContent='Phân tích bằng '+aiName();}
    });
  });
}
