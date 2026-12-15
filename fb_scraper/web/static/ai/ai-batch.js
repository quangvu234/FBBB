import {$,api,el,toast} from './shell.js';

let configured=false,dirty=false,working=false,state={status:'idle'},onChange=()=>{};
const active=()=>['running','waiting','pausing'].includes(state.status);
const names={idle:'Chưa chạy',running:'Đang phân tích',waiting:'Đang chờ hạn mức',pausing:'Đang tạm dừng',paused:'Đã tạm dừng',completed:'Đã xử lý hết hàng đợi'};
function paint(){
  $('ai-batch-start').disabled=!configured||dirty||working||active();
  $('ai-batch-start').textContent='Phân tích tất cả'+(state.available_posts!==undefined?' '+state.available_posts:'')+' bài viết';
  $('ai-batch-pause').hidden=!active();$('ai-batch-pause').disabled=working||state.status==='pausing';
  $('ai-batch-resume').hidden=state.status!=='paused'||!state.pending;
  $('ai-batch-resume').disabled=!configured||dirty||working;
  $('ai-batch-retry').hidden=active()||!state.failed;
  $('ai-batch-retry').disabled=!configured||dirty||working;
  $('ai-batch-retry').textContent=(state.pending?'Tiếp tục + thử lại ':'Thử lại ')+(state.failed||0)+' bài lỗi';
  $('ai-batch-retry-help').hidden=$('ai-batch-retry').hidden;
  $('ai-batch-status').textContent=(names[state.status]||state.status)+(state.total?' · '+state.processed+'/'+state.total+' bài':'')+
    (state.current_post_id?' · Bài #'+state.current_post_id:'');
  $('ai-batch-progress').max=Math.max(1,state.total||0);$('ai-batch-progress').value=state.processed||0;
  $('ai-batch-counts').textContent=state.total ? 'Kết quả mới: '+state.done+' · Dùng cache: '+state.cached+' · Lỗi: '+state.failed+' · Còn chờ: '+state.pending+' · Token đã ghi nhận: '+(state.tokens||0) : '';
  const remaining=state.next_retry_at?Math.max(0,Math.ceil(state.next_retry_at-Date.now()/1000)):0;
  $('ai-batch-message').textContent=(state.message||'')+(remaining?' · Chờ khoảng '+remaining+' giây.':'');
  const errors=$('ai-batch-errors');errors.replaceChildren();
  for(const item of state.errors||[]){
    const row=el('p'),link=el('a','','Bài #'+item.post_id);link.href='/analysis/ai?selected='+item.post_id;
    row.append(link,el('span','',' · '+item.error));errors.append(row);
  }
}
export function configureBatch(ready,changed){configured=ready;dirty=changed;paint();}
export function batchActive(){return active();}
export async function loadBatch(){
  const old=active();state=await api('/api/analysis/ai/batch');paint();
  onChange(active(),old&&!active());
}
export function initBatch(changed){
  onChange=changed;
  for(const [id,action] of [['start','start'],['pause','pause'],['resume','resume'],['retry','retry-failed']]){
    $('ai-batch-'+id).addEventListener('click',async()=>{
      if(working)return;working=true;paint();
      try{state=await api('/api/analysis/ai/batch/'+action,{});paint();onChange(active(),false);}
      catch(error){toast(error.message);$('ai-batch-message').textContent=error.message;}
      finally{working=false;paint();}
    });
  }
  const timer=setInterval(()=>loadBatch().catch(error=>{$('ai-batch-message').textContent=error.message;}),2000);
  addEventListener('pagehide',()=>clearInterval(timer),{once:true});
}
