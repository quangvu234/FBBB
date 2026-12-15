# Phân tích dấu hiệu lừa đảo bằng AI

## Phạm vi hiện tại

Ứng dụng chỉ dùng AI qua FreeLLMAPI để phân tích bài viết. Đã gỡ bộ luật từ khóa,
điểm 0–100, ngưỡng mức rủi ro, bộ lọc trước lưu và duyệt/gán nhãn thủ công.
Từ khóa trong `analysis/store.py` chỉ dùng để tìm kiếm bài Facebook.

## Luồng xử lý

1. DOM hoặc Browser Use thu thập bài và lưu ngay vào SQLite.
2. Pipeline bổ sung bình luận, ảnh và OCR theo lựa chọn.
3. Nếu bật AI trên trang Thu thập, `web/collection/analysis.py` lấy các bài trong `post_hits` của lượt đó.
4. `analysis/ai/inputs.py` chuẩn bị các đoạn có mã nguồn: nội dung bài, OCR ảnh bài,
   tùy chọn bình luận và OCR bình luận của tác giả đã xác minh. Cắt độ dài và che thông tin theo cấu hình.
5. `analysis/ai/service.py` kiểm tra cache theo đầu vào, phiên bản prompt và cấu hình/model.
6. `analysis/ai/client.py` gọi FreeLLMAPI; `contracts.py`, `responses.py` kiểm tra JSON và trích dẫn.
   Cơ chế sửa phản hồi có giới hạn nằm trong `repair.py`; không lưu phản hồi không hợp lệ.
7. Lưu kết quả, snapshot đầu vào/cấu hình, model, token và thời gian trong `groq_assessments`.
   Tên bảng được giữ vì tương thích dữ liệu cũ; không còn tích hợp Groq trực tiếp.
8. Dashboard, danh sách và thống kê tác giả dùng kết quả AI mới nhất còn khớp `posts.data_version`.
   Thay đổi nội dung/OCR/bình luận làm kết quả cũ cần phân tích lại.

## Kết quả

| Trường | Ý nghĩa |
|---|---|
| `intent` | Người tìm việc, tuyển dụng, đầu tư, cảnh báo/tin tức, khác hoặc chưa rõ |
| `suggested_label` | `scam`, `legit`, `uncertain`: nhận định từ AI |
| `reason` | Lý do cho nhận định |
| `evidence` | Trích dẫn kèm `source_id` khớp đầu vào đã gửi |
| `missing_information` | Thông tin còn thiếu để kiểm chứng |

Đây là nhận định có thể sai, cần đọc bằng chứng và xác minh nguồn thông tin.
Không có điểm số, nhãn duyệt, tập train/test hay huấn luyện mô hình trong luồng này.

## Cách sử dụng

1. Chạy `python main.py web`, mở `/analysis/ai`.
2. Lưu Unified API key, Base URL cục bộ của FreeLLMAPI và model/profile.
3. Xem trước nội dung sẽ gửi, rồi phân tích một bài hoặc chọn Phân tích tất cả.
4. Xem nhận định và bằng chứng ở `/analysis/results`, chi tiết bài hoặc dashboard.

Ô AI trên trang Thu thập được bật mặc định; có thể tắt để chỉ lưu dữ liệu.
Browser Use vẫn cần model và token để điều hướng ngay cả khi tắt phân tích sau crawl.
Nhập file hoặc xử lý OCR không tự gọi model. Mở lịch sử/kết quả không gọi model.
Hàng đợi xử lý tuần tự, dùng cache và nghỉ giữa các yêu cầu để hạn chế tiêu token.
Model/profile có thể chọn riêng cho mỗi lượt, không thay cấu hình chung.

## Lưu trữ và tương thích

Giữ `crawl_runs`, `post_hits`, `entities`, bài/bình luận/media cùng lịch sử AI.
Các bảng `detection_rules`, `analysis_settings`, `post_analysis`, `risk_assessments`,
`labels`, `keyword_suggestions` và migration cũ chỉ phục vụ tương thích lịch sử;
ứng dụng không đọc chúng để quyết định kết quả/cảnh báo hiện tại.
API chấm điểm, chỉnh luật/ngưỡng và ghi nhãn cũ trả 404.
Không xóa dữ liệu đã thu thập khi chuyển sang AI.
