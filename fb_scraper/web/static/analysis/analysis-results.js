// Danh sách và chi tiết kết quả AI; không có thao tác duyệt hay nhập điểm.
import {$,api} from './shell.js';
import {initPosts} from './posts.js';
import {renderArticle} from './post-detail.js';
let controller;
export function initResults(){
  if($('post-list'))controller=initPosts({limit:10});
  else{
    $('close-dialog')?.addEventListener('click',()=>$('post-dialog').close());
    $('post-dialog')?.addEventListener('click',event=>{if(event.target===$('post-dialog'))$('post-dialog').close();});
  }
  for(const id of ['detail-prev','detail-next'])if($(id))$(id).hidden=true;
}
export async function loadPosts(){if(controller)await controller.load();}
export async function openPost(id){
  const post=await api('/api/analysis/posts/'+encodeURIComponent(id));
  if(controller)return controller.open(post.post_id);
  $('detail-title').textContent=post.author||'Bài viết';
  renderArticle(post,$('post-detail'));
  if(!$('post-dialog').open)$('post-dialog').showModal();
}
export function setFilters(values={}){
  if($('search-posts')&&values.q)$('search-posts').value=values.q;
  if($('level-filter')&&values.level)$('level-filter').value=values.level;
}
