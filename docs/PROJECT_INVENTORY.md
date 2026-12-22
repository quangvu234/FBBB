# Danh mục dự án FBCollector

Cập nhật ngày 22/12/2026 cho schema v18. Đường dẫn bên dưới tính từ thư mục `fb_scraper/`.

## Chức năng đang có

| Nhóm | Khả năng |
| --- | --- |
| Thu thập | Đọc bài công khai theo URL, Trang/nhóm/hồ sơ và từ khóa; dùng Playwright; giới hạn bài và bình luận; chế độ một permalink cụ thể; dừng worker có thời hạn. |
| Bình luận | Đọc bình luận và phản hồi, giữ quan hệ cha/gốc, gộp các lần quan sát và ghi rõ mức độ thu thập đầy đủ. |
| Nhập/xuất | Nhập CSV, JSON, JSONL, SQLite; xuất CSV báo cáo và JSONL các bảng hiện hành. |
| Lưu trữ | SQLite WAL, ràng buộc khóa ngoại, phiên bản bài viết, nhật ký lượt thu thập và migration có sao lưu. |
| Nguồn và từ khóa | Quản lý nguồn theo dõi, từ khóa, lịch sử truy vấn và hiệu quả thu thập; lệnh monitor chạy thu thập theo nguồn đến hạn. |
| OCR | Trích chữ trong ảnh và vùng chữ, lưu kết quả để đưa vào lần phân tích sau. |
| Âm thanh/video | Nhập media cục bộ hoặc tải video công khai khi crawl; phiên âm bằng faster-whisper, lấy mẫu khung hình và OCR; tác vụ chạy ở tiến trình riêng, AI chờ văn bản hoàn tất. |
| Bằng chứng | Trích dẫn nguồn đã lưu, gắn media/đoạn phiên âm/thời điểm/khung hình/bbox khi có dữ liệu tương ứng. |
| AI | Phân tích nội dung, tiêu đề, ngữ cảnh, bằng chứng và cảnh báo theo tiêu chí; các kết quả cũ vẫn đọc được. |
| Cấu hình API | Nhiều kết nối 9Router, FreeLLMAPI, API tương thích OpenAI; Base URL/key/model riêng; phân công model theo bài viết, bình luận, ảnh và video. |
| Hàng đợi | Phân tích bài chưa có kết quả theo lượt crawl, toàn bộ hoặc bài được chọn; tạm dừng/tiếp tục/thử lại; giữ phân công và phiên bản cấu hình lúc bắt đầu. |
| Thái độ bình luận | Gọi AI riêng, thống kê tích cực/tiêu cực/trung lập/chưa rõ trên phần đã đọc, công khai số bình luận chưa xử lý. |
| Truy vết | Raw bất biến, fingerprint văn bản/ảnh/âm thanh, bản media theo hash, model/prompt/cấu hình và log token/quota của lần gọi. |
| Đánh giá chất lượng | Tạo tập chờ gán nhãn, xuất phiếu cho người gán nhãn, gộp phiếu và đo precision/recall trên mẫu đã xác nhận. |
| Vận hành | Chạy cục bộ; bảo vệ key bằng DPAPI; kiểm tra Host/Origin/token cho thao tác ghi; sao lưu, kiểm tra toàn vẹn media và thông tin model. |

Luồng bài viết/crawl tiếp tục dùng OCR và phiên âm. Trang Media bổ sung phân tích vision độc lập: chọn ảnh/video trong lưới hoặc tải lên, chọn kết nối/model, tối đa 8 tệp; gửi ảnh hoặc tối đa 12 khung video có mốc thời gian, kèm lời phiên âm đã có. Kết quả mô tả/chữ/quan sát/giới hạn được lưu riêng có lịch sử, không thay kết quả bài viết. Chưa triển khai diarization hoặc xem mọi cảnh liên tục. Có thể tải video công khai có URL native truy cập được, phiên âm/OCR trước AI; nguồn không tải được được báo thiếu. Phân công model nội dung chọn theo thứ tự video → ảnh → văn bản; bình luận là lượt riêng.

Data hiển thị danh sách bài viết tại `/posts` và chi tiết tại `/posts/detail?post_id=<id>`.
Có thể lọc theo mức độ, trạng thái phân tích, nguồn và trạng thái đánh giá cảnh báo.
Chi tiết bài viết và kết quả phân tích cho phép chọn **Cảnh báo chính xác** hoặc **Cảnh báo giả**.
Mỗi lựa chọn gắn với lần phân tích hiện hành và được lưu riêng trong `ai_reviews`.

## Điểm vào theo nghiệp vụ

| Muốn thay đổi | Đọc trước | Tiếp theo |
| --- | --- | --- |
| Khởi động | `../main.py`, `web/server.py` | `web/startup.py`, `storage/database.py` |
| Điều hướng, công việc | `web/static/shared/workspace.js` | `web/activity.py`, `web/static/shared/activity.js` |
| Thu thập thủ công và định kỳ | `web/collection/sources.py`, `schedules.py` | `jobs.py` khởi chạy `worker.py` trong tiến trình riêng |
| Bài, bình luận, ảnh | `posts/collector.py`, `posts/reader.py` | `storage/post_store.py`, `storage/comment_store.py`, `storage/media_store.py` |
| Phiên âm, OCR khung hình | `media/jobs.py` | `media/worker.py`, `media/engine.py` |
| Phân tích ảnh và video độc lập | `web/media_api.py` | `media/visual_analysis.py` |
| API, giới hạn, chọn model | `analysis/ai/config.py`, `profiles.py`, `stages.py` | `client.py`, `routing.py`, `transport_response.py` |
| Phân tích từng bài và sau thu thập | `web/api/ai.py`, `web/collection/analysis.py` | `analysis/ai/service.py` |
| Phân tích hàng loạt | `analysis/ai/batch_scope.py` | `analysis/ai/batch.py` |
| Tổng quan và bộ lọc | `web/dashboard/assessments.py` | `web/dashboard/service.py`, `web/work_queues.py` |
| Nâng cấp và xuất dữ liệu | `storage/migration.py`, `storage/schema.py` | `storage/migration_v18.py`, `storage/database.py` |

## Luồng phân tích bài viết

1. Chọn cấu hình nội dung và bình luận. Kiểm tra phiên bản cấu hình của hàng đợi đã lưu.
2. `inputs.py` chọn dữ liệu, che thông tin liên hệ theo cấu hình và giới hạn ký tự.
   `editorial_inputs.py` xác định tiêu đề. Bản xem trước dùng cùng bước chuẩn bị.
3. Tra cache theo dữ liệu, cấu hình và prompt. Nếu không đủ văn bản, trả trạng thái thiếu ngữ cảnh tại máy.
4. `editorial_contract.py` quy định cấu trúc kết quả. `editorial_policy.py` khôi phục
   trích dẫn và vị trí từ đoạn nguồn đã đánh mã. `comment_sentiment.py` xử lý bình luận riêng.
5. `analysis/ai/assessments.py` kiểm tra phiên bản bài và lưu lịch sử vào `ai_assessments`,
   kèm liên kết bằng chứng và bản thu gốc. Bản ghi cũ được giữ nguyên.

## Cách đọc các bộ đếm

- **Chưa phân tích** gồm các bài chưa có kết quả theo tiêu chí hiện hành.
- **Đã phân tích** gồm các bài có kết quả, kể cả bài cần cập nhật.
- **Cần phân tích lại** là một phần của nhóm đã phân tích. Các kết quả này không tạo cảnh báo hiện hành.
- **Cảnh báo** dựa trên `alert.decision`. Danh sách khẳng định cần đối chiếu là dữ liệu riêng.

## Tương thích dữ liệu

Xem [tài liệu SQLite](DATABASE_SCHEMA.md). Các tệp SQL và migration cũ vẫn cần cho
DB phiên bản trước. Các tài liệu nghiên cứu, lộ trình và thiết kế cũ mô tả từng
giai đoạn của dự án. [Luồng hiện hành](EDITORIAL_IMPLEMENTATION.md) mô tả phiên bản đang chạy.
