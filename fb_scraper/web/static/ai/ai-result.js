import {api, el} from './shell.js';
import {date, analysisMethods} from './workspace.js';

const labels={scam:'Có dấu hiệu lừa đảo',legit:'Có vẻ hợp lệ',uncertain:'Chưa đủ thông tin'};
const intents={job_seeking:'Người tìm việc',recruitment:'Tuyển dụng',investment:'Đầu tư',warning_or_news:'Cảnh báo / tin tức',other:'Nội dung khác',mixed_unknown:'Chưa rõ / nhiều mục đích'};
export function renderAIResult(root, record) {
  root.replaceChildren();
  const result=record.result;
  root.append(analysisMethods([{method:'ai',analyzed_at:record.created_at,model:record.model,stale:record.stale}]));
  root.append(el('p','ai-verdict ai-'+result.suggested_label,'Đề xuất AI: '+labels[result.suggested_label]),
    el('p','muted','Mục đích bài: '+intents[result.intent]),el('p','ai-reason',result.reason));
  if (record.cached) root.append(el('p','ai-status','Đang dùng kết quả đã có, không gọi lại API.'));
  if (record.stale) root.append(el('p','ai-status','Nội dung đã thay đổi sau lần phân tích này. Hãy xem lại hoặc phân tích lại.'));
  if (record.input_snapshot.truncated) root.append(el('p','ai-status','Đầu vào bị cắt theo giới hạn ký tự. Kết quả chỉ dựa trên phần đã gửi.'));
  if (result.evidence.length) {
    root.append(el('h3','','Bằng chứng được trích'));
    for (const item of result.evidence) {
      const source=item.source_id==='post'?'Nội dung bài viết':item.source_id.startsWith('ocr:')?'Chữ trong ảnh bài viết':item.source_id.includes(':ocr:')?'Chữ trong ảnh bình luận tác giả':'Bình luận tác giả';
      const quote=el('blockquote','ai-quote');quote.append(el('small','muted',source+' · '+item.source_id),el('p','',item.quote));root.append(quote);
    }
  }else root.append(el('h3','','Bằng chứng được trích'),el('p','ai-status','AI chưa cung cấp trích dẫn ở lần phân tích này. Chưa có đoạn nguồn để đối chiếu nhận định.'));
  if (result.missing_information.length) {
    root.append(el('h3','','Cần kiểm tra thêm'));const list=el('ul');
    for (const item of result.missing_information) list.append(el('li','',item));root.append(list);
  }
  root.append(el('p','muted',date(record.created_at)+' · '+record.model+' · '+record.prompt_version+
    (record.usage.total_tokens!==undefined ? ' · '+record.usage.total_tokens+' token' : '')));
  const snapshot=record.config_snapshot||{},route=snapshot.routing||{};
  const processing=snapshot.response_processing;
  if(processing?.repair_attempted)root.append(el('p','muted','Đã tự hiệu chỉnh phản hồi AI một lần · '+processing.request_count+' yêu cầu. Token hiển thị cộng các lượt có số liệu.'+
    (processing.usage_complete?'':' Một số lượt không trả thống kê token.')));
  else if(processing?.normalized?.length)root.append(el('p','muted','Đã chuẩn hóa định dạng phản hồi tại máy; không gọi thêm API.'));
  if(snapshot.provider==='freellmapi')root.append(el('p','muted','Qua FreeLLMAPI · Yêu cầu: '+record.requested_model+
    (route.served_provider?' · Provider thực tế: '+route.served_provider:'')+
    (route.routed_via?' · Tuyến: '+route.routed_via:'')));
  root.append(el('p','muted','Đây là gợi ý từ AI, có thể sai. Hãy đối chiếu bằng chứng và xác minh nguồn thông tin.'));
}

export async function loadAIHistory(root, postId) {
  const data=await api('/api/analysis/ai/posts/'+postId);
  if (!data.items.length) {root.replaceChildren(el('p','empty','Bài này chưa có kết quả phân tích AI.'));return;}
  renderAIResult(root,data.items[0]);
  if (data.items.length>1) {
    const history=el('details'),body=el('div');history.append(el('summary','','Các lần phân tích trước ('+(data.items.length-1)+', tối đa 20 lần gần nhất)'),body);
    for (const item of data.items.slice(1)) {
      const entry=el('details'),result=el('div');entry.append(el('summary','',date(item.created_at)+' · '+item.model),result);
      renderAIResult(result,item);body.append(entry);
    }
    root.append(history);
  }
}

// Chỉ đọc lịch sử đã lưu; không gọi mô hình AI.
export function aiPostPanel(postId) {
  const panel=el('div','ai-form'),link=el('a','primary-button','Mở phân tích AI cho bài này');
  link.href='/analysis/ai?selected='+encodeURIComponent(postId);
  const result=el('div','ai-inline-result');result.append(el('p','muted','Đang đọc kết quả AI đã lưu…'));
  panel.append(el('h3','','Kết quả AI và bằng chứng'),result,link);
  api('/api/analysis/ai/posts/'+encodeURIComponent(postId)).then(data=>{
    if(data.items.length)renderAIResult(result,data.items[0]);
    else result.replaceChildren(el('p','empty','Bài này chưa có kết quả AI đã lưu.'));
  }).catch(error=>result.replaceChildren(el('p','empty','Chưa đọc được kết quả AI. '+error.message)));
  return panel;
}
