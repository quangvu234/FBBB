# Phân tích theo bộ tiêu chí nội dung

Ứng dụng chỉ chạy `editorial-alert-v1` cho bài viết. Ba tệp đầu vào là
`config/editorial_rules.json`, `config/editorial_system_prompt.txt` và
`config/editorial_post_prompt.txt`. Phân tích bình luận và media độc lập có
đầu ra riêng. Các kết quả bài viết theo tiêu chí trước đây vẫn đọc được.

`analysis/ai/service.py` chuẩn bị dữ liệu dùng chung cho xem trước và phân tích.
`editorial.py` gửi các đoạn đã đánh mã. `editorial_policy.py` đối chiếu cặp
mã nguồn và mã trích dẫn với danh sách đã gửi, rồi khôi phục vị trí từ media.
`assessments.py` lưu kết quả, liên kết bản gốc và bằng chứng trong cùng giao dịch.

## Hành vi

- T0–T5 xác định đối tượng trong văn bản; C1–C9 mô tả nội dung, không phải
  điểm đánh giá hoặc hồ sơ người đăng.
- Chỉ nhắc tên không đủ để cảnh báo. Sắc thái tiêu cực rõ gắn với đối tượng
  trong phạm vi có thể xuất hiện ở tiêu đề, thân bài hoặc lời được trích.
- Mỗi target, finding, claim và nguồn đối chiếu đều phải tham chiếu
  `source_id / quote_id` có trong đầu vào. Backend phục hồi trích dẫn, bbox,
  frame và thời gian; model không được tự cấp vị trí media.
- Backend tính thứ tự: C9 trực tiếp thể hiện/tán thành, chắc chắn vừa/cao →
  P1; C5 chắc chắn vừa/cao → P2; cảnh báo khác hoặc cần ngữ cảnh → P3;
  NO_ALERT → NONE. Đây là thứ tự duyệt nội dung, không phải mức vi phạm.
- Lời trích, thuật lại và phản bác được hiển thị rõ. C9 không chấp nhận ba
  trường hợp này. C8 mô tả kêu gọi ôn hòa, không tự trở thành bạo lực.
- Một bài NO_ALERT vẫn có thể chứa khẳng định thực tế trung lập cần đối chiếu.
- Kho KB/RAG đã gỡ khỏi luồng mới. `supported / contradicted` và nguồn KB
  chỉ còn để đọc/kiểm tra tương thích dữ liệu lịch sử; đầu vào mới không truy hồi
  tài liệu. Kết luận và URL do người xác minh nhập vẫn được lưu riêng.
- Không tự tải URL để giả lập kiểm chứng. Không suy trách nhiệm cá nhân từ
  chức vụ, không nhận diện danh tính qua ảnh và không lập hồ sơ quan điểm.

## Tiêu đề và dữ liệu thiếu

Văn bản thử có thể cung cấp `title`. Với bài đã lưu, dùng `metadata.title`
nếu có. Nếu không có, chỉ suy đoán dòng đầu ngắn khi tách được phần thân
và có dấu hiệu hình thức: ngăn bằng dòng trống, viết hoa, Markdown hoặc
tiền tố tiêu đề. Dòng đầu bình thường không tự trở thành tiêu đề.

Nguồn title và body được tách trước khi lập danh mục trích dẫn. Xem trước
và phân tích dùng cùng cách chuẩn bị nguồn. Nếu đầu vào bị cắt, kết quả
không được khẳng định toàn bộ thân bài thiếu căn cứ; trả `unclear` thay thế.
Bài chia sẻ chưa tách được lời dẫn/nguyên tác được hạ mức chắc chắn và để
voice chưa rõ khi cần.

Phần nhận định bài viết dùng tối đa một request model, không tự sửa hay gọi lại sau
lỗi JSON, hết token, timeout, quota hoặc lỗi quyền. Đầu vào thiếu văn bản
có thể dừng cục bộ với 0 request. Gateway, giới hạn quota và nhật ký gọi
model vẫn dùng hạ tầng hiện có.

Văn bản ngắn nhưng không trống vẫn được phân tích: chẳng hạn chỉ nhắc
“Chính phủ” không bị gate nhầm thành thiếu ngữ cảnh trước khi kiểm tra tiêu
chí. Không tự loại một bài vì ít hơn ba từ trong chế độ mới.

## Lịch sử, cache và hàng đợi

- Schema v18 giữ ID của bài, kết quả, nguồn, bằng chứng và đánh giá trước đây.
- Mỗi lượt mới giữ prompt nguyên văn, schema, quy tắc/hash tệp, nguồn đã
  gửi, gateway/model, token và liên kết supersedes như trước.
- Đổi prompt hoặc tệp quy tắc làm thay cache key; không ghi đè kết quả cũ.
- Theo bộ tiêu chí mới, bài chỉ có kết quả v3/hai trục vẫn thuộc nhóm chưa
  phân tích. Bài đã có editorial được bỏ qua, trừ khi chọn thêm dữ liệu đổi.
- Hàng đợi cũ không được tiếp tục bằng tiêu chí mới. Chọn phạm vi và bắt
  đầu hàng đợi mới một cách chủ động; không tự gọi lại toàn bộ dữ liệu.
- Bộ lọc bài và Dashboard phân biệt cảnh báo sắc thái với kết quả kiểm
  chứng của tiêu chí cũ. CSV bổ sung alert_decision, priority, analysis_version.

`suggested_label`, `intent`, `topics`, `claims`, `evidence` vẫn tồn tại trong
bản ghi cho API/lưu trữ tương thích. Với editorial, không dùng nhãn tương
thích để diễn giải sai/đúng; dùng `alert.decision`, `claims_to_verify.status`
để đọc kết quả.
