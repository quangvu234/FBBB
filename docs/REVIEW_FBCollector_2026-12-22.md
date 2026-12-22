# Rà soát kỹ thuật FBCollector

Ngày 22/12/2026 · Mốc Git `9cf1c80` và các thay đổi trong thư mục làm việc tại thời điểm rà soát. Các đường dẫn và số dòng dưới đây tính từ thư mục gốc của dự án.

## Kết luận

FBCollector có thể hỗ trợ người đọc tìm lại bài gốc, xem nội dung đã trích xuất và lập danh sách nhận định cần kiểm tra. **Chưa nên dùng số cảnh báo để báo cáo số bài xuyên tạc, quy kết động cơ hoặc đánh giá tác giả.** Có ba lý do trực tiếp.

1. Một số tiêu chí biên tập có thể tự tạo cảnh báo với lời phê bình, trong khi nhóm nghi vấn sai lệch lại được chuyển sang chờ kiểm chứng. Hai loại kết quả đo hai việc khác nhau.
2. Một phát hiện có thể qua bước chấm điểm dù thiếu bằng chứng về hành vi và loại nguồn do model khai báo không có trong đầu vào.
3. Dữ liệu nhập, OCR và lịch sử phiên bản có thể làm thay đổi nguồn phát ngôn, gắn nhầm chữ vào ảnh hoặc làm mất hiệu lực của kết quả đã duyệt.

Nên xử lý các lỗi mức cao trước khi dùng dữ liệu thật trong báo cáo. Sau đó mới đánh giá chất lượng trên tập gán nhãn độc lập. Không có số liệu độ chính xác thực tế trong lần rà soát này.

## Phạm vi và cách kiểm tra

- Đọc luồng CLI, nhập liệu, lưu trữ và lịch sử, các điểm giao tiếp của bộ thu thập với kho dữ liệu, xử lý media, AI, API, giao diện, đánh giá và tài liệu. Đọc sâu các đường đi có thể làm thay đổi bằng chứng hoặc quyết định. Kiểm tra cú pháp toàn bộ mã không đồng nghĩa với đã chạy từng nhánh.
- Dùng Python 3.13.6 trong `.venv` và Node 24.23.0. Tạo các DB SQLite và tệp thử trong thư mục tạm riêng. Dùng dữ liệu tự tạo, phản hồi model giả lập qua hợp đồng Pydantic và bộ kiểm tra bằng chứng, cùng bộ OCR giả lập trả lỗi. Không đọc kho bài thật, `.env` hay hồ sơ Chrome.
- Không chạy phiên Facebook, lịch thu thập thực, model bên ngoài, OCR/Whisper thực hoặc trình duyệt tương tác. Không thẩm định nội dung điều luật, tài liệu Word hay tính xác thực của bài đăng. Không sửa mã ứng dụng, cấu hình hay dữ liệu.
- **Tái hiện** nghĩa là đã quan sát được hành vi trong kiểm tra ngoại tuyến. **Đọc mã** nghĩa là kết luận dựa trên luồng xử lý. **Thiết kế** đánh dấu quyết định có chủ đích cần xem lại theo mục tiêu nghiên cứu.

## Kiến trúc và điểm đáng giữ

| Khâu | Thành phần chính | Nhận xét |
|---|---|---|
| Điều phối | `main.py`, `web/collection`, `posts/pipeline.py` trong `fb_scraper` | CLI nạp module theo lệnh. Bài mới được lưu trước các bước bổ sung dễ lỗi. Có nhật ký lượt chạy và trạng thái tạm dừng. |
| Lưu trữ | `fb_scraper/storage` | SQLite, migration có sao lưu, lịch sử bài, raw nén và kiểm tra hash. Cần phân biệt thời điểm thu nhận với thời điểm phân tích. |
| Media | `fb_scraper/ocr`, `fb_scraper/media` | Có phiên bản xử lý, mốc thời gian, khung hình và giao dịch công bố kết quả. OCR ảnh tĩnh còn thiếu ràng buộc với phiên bản tệp. |
| Phân tích | `fb_scraper/analysis/ai`, `config` | Model trích xuất nhận định, Python kiểm tra và chấm điểm. Có bản lưu prompt, tiêu chí, đầu vào, model và khả năng truy ngược mã đoạn. |
| Duyệt | `storage/ai_reviews.py`, `web/dashboard`, `web/static` trong `fb_scraper` | Giữ riêng kết quả gốc và phản hồi. Kiểm tra phiên bản khi lưu giúp tránh ghi đè đánh giá mới. |
| Đánh giá | `analysis/evaluation.py`, `analysis/triage_dataset.py`, `analysis/ai/score_report.py` trong `fb_scraper` | Có khung lấy mẫu và chấm ngoại tuyến. Các bộ nhãn và đơn vị đánh giá cần được thống nhất trước khi báo cáo. |

## Mức cao

### 01. Có thể cảnh báo dựa trên một loại nguồn không tồn tại — Tái hiện

[`fb_scraper/analysis/ai/editorial_contract.py:101–123`](../fb_scraper/analysis/ai/editorial_contract.py#L101), [`fb_scraper/analysis/ai/editorial_policy.py:95–114`](../fb_scraper/analysis/ai/editorial_policy.py#L95), [`fb_scraper/analysis/ai/scoring.py:108–164`](../fb_scraper/analysis/ai/scoring.py#L108), [`config/editorial_rules.json:133–138`](../config/editorial_rules.json#L133).

Thử một bài chia sẻ chỉ có đoạn `post` ghi “Shop opens at 10”. Model giả lập trích đúng chữ “Shop” cho đối tượng, nhưng không có trích dẫn cho hành vi. Khi nguồn phát hiện là văn bản bài, kết quả là `CONTEXT_REVIEW`. Khi model khai nguồn là bình luận của tác giả dù đầu vào không có bình luận, kết quả là `ALERT`, rủi ro 75, tin cậy 68, độ đầy đủ 100. Đây là lỗi kiểm tra đầu ra, chưa đo tần suất model thực sinh phản hồi như vậy.

Ngoại lệ cho phép thiếu trích dẫn khi model tự tin từ 90 là chủ đích trong `docs/SCORING_DESIGN.md` mục 4. Vấn đề phát sinh vì chỉ khi có bằng chứng thì backend mới kiểm tra loại nguồn. Việc trích đúng tên cũng không chứng minh hành vi được gán cho đối tượng.

**Đề xuất** yêu cầu bằng chứng khớp cho hành vi trước khi cảnh báo. Khi không có đoạn nguồn tương ứng, từ chối phát hiện hoặc giữ ở trạng thái cần xem xét. Với bài chia sẻ, chỉ quy lời cho người chia sẻ khi có đoạn chứng minh. Kiểm tra riêng trường hợp có tên nhưng không có hành vi, sai loại nguồn, thiếu bằng chứng và lời phản bác.

### 02. Cảnh báo biên tập bị gộp với nhiệm vụ kiểm chứng — Thiết kế và tái hiện

[`config/editorial_rules.json:125–138,164–191`](../config/editorial_rules.json#L125), [`config/editorial_system_prompt.txt:12–18`](../config/editorial_system_prompt.txt#L12), [`fb_scraper/analysis/ai/scoring.py:141–148,203–240`](../fb_scraper/analysis/ai/scoring.py#L141), [`docs/EVALUATION_GUIDE.md:9–18`](../docs/EVALUATION_GUIDE.md#L9).

Hai tiêu chí `leader_criticism` và `state_derision` có điểm nền 75, bằng ngưỡng cảnh báo. Trong khi đó `misinformation` và `allegation` cần nguồn độc lập. Ứng dụng hiện không tự đối chiếu bên ngoài. Theo hợp đồng hiện hành, trạng thái `supported` hoặc `contradicted` phải có nguồn đối chiếu được duyệt. Đây là giới hạn đúng cần giữ.

Lỗi đo lường nằm ở ánh xạ cố định từ quyết định sang `suggested_label`. Trong thử nghiệm, bài có một tuyên bố thực tế `unverified` và không có phát hiện cảnh báo được gắn `no_claims`. Ngược lại, một cảnh báo thuần biên tập có thể mang `needs_verification` dù không có tuyên bố thực tế. Hướng dẫn đánh giá định nghĩa hai nhãn này theo sự tồn tại của tuyên bố.

**Đề xuất** tách các trường và thống kê theo từng câu hỏi. Bài có tuyên bố kiểm chứng được không? Tuyên bố có nguồn độc lập xác nhận, bác bỏ hay còn bỏ ngỏ? Có tiêu chí biên tập cần người đọc xem lại không? Tách riêng ý kiến, phê bình chính sách, phản biện và trích dẫn. Không suy ra ý đồ từ thái độ tiêu cực hoặc lượt hưởng ứng.

### 03. Nhập tệp làm mất ngữ cảnh, có thể quy sai lời — Tái hiện

[`fb_scraper/analysis/importer.py:207–249`](../fb_scraper/analysis/importer.py#L207), [`fb_scraper/common/models.py:17–35`](../fb_scraper/common/models.py#L17), [`fb_scraper/storage/post_store.py:95–115`](../fb_scraper/storage/post_store.py#L95), [`fb_scraper/analysis/ai/editorial_inputs.py:11–36`](../fb_scraper/analysis/ai/editorial_inputs.py#L11).

Nhập một bản ghi có `is_shared=true`, tiêu đề riêng và thân bài một dòng. Sau khi đọc lại, `post_context.is_shared=false` và `title_context.title_origin=absent`. Bộ nhập không chuyển các trường chia sẻ, bài gốc và tiêu đề. Đường ghi bài cũng chưa lưu tiêu đề mới vào metadata mà bước phân tích đọc. Cơ chế bảo vệ lời dẫn chia sẻ ở mục 01 vì thế có thể không được kích hoạt.

**Đề xuất** định nghĩa hợp đồng nhập và xuất cho các trường trên. Phân biệt chưa biết với xác nhận không chia sẻ. Khi nguồn không cho phép phân biệt lời dẫn và lời gốc, hiển thị giới hạn này. Kiểm thử một vòng nhập → lưu → chuẩn bị đầu vào → xuất với cả tiêu đề riêng và tiêu đề suy ra.

### 04. Nhập liệu có thể bỏ sót bản ghi và tự tạo bình luận — Tái hiện

[`fb_scraper/analysis/importer.py:63–68,217–249,264–287`](../fb_scraper/analysis/importer.py#L63), [`fb_scraper/storage/post_store.py:129–139`](../fb_scraper/storage/post_store.py#L129).

| Dữ liệu thử | Kết quả quan sát | Tiêu chí sửa |
|---|---|---|
| Hai dòng chỉ có `ocr_text` khác nhau, cùng tập, thiếu ID, người viết và ngày | Một dòng được lưu, một dòng bị tính trùng. Khóa dự phòng bỏ qua OCR. | Hai nội dung khác nhau phải được bảo toàn. Đưa OCR và định danh tệp khi có vào căn cứ phân biệt bản ghi. |
| Trường `comments` là số 4 | Có bình luận văn bản “4” trong DB và danh sách gửi phân tích thái độ. | Phân biệt số lượng với mảng bình luận theo kiểu dữ liệu. Kiểm tra cả số trong CSV. |
| Hai tập khác nhau có cùng `id` cục bộ, nội dung khác | Lần nhập sau cập nhật nội dung và nguồn của bài trước. | Chỉ hợp nhất khi có định danh toàn cục đáng tin cậy. Tách ID cục bộ theo tập và báo xung đột. |

Cập nhật khi trùng mã bài thật là hành vi được mô tả trong bộ nhập. Điểm rủi ro là `id` trong tệp bất kỳ cũng được coi như mã bài toàn cục. Không nên nhập gộp nhiều bộ dữ liệu có số thứ tự bắt đầu lại từ 1 trước khi xử lý trường hợp này.

### 05. Chữ OCR cũ có thể trỏ sang ảnh mới — Tái hiện

[`fb_scraper/ocr/service.py:26–58`](../fb_scraper/ocr/service.py#L26), [`fb_scraper/storage/media_store.py:112–135`](../fb_scraper/storage/media_store.py#L112), [`fb_scraper/analysis/ai/inputs.py:60–76`](../fb_scraper/analysis/ai/inputs.py#L60), [`fb_scraper/media/registry.py:28–43`](../fb_scraper/media/registry.py#L28).

Khi nội dung tệp thay đổi và lần đọc mới thất bại, hàm OCR giữ chữ cũ nhưng vẫn cập nhật hash tệp. Đã thử với tệp thay đổi và bộ đọc giả lập trả lỗi. Đầu vào tiếp theo có chữ của bản cũ kèm hash mới. Cập nhật media không gửi OCR mới cũng có thể kế thừa chữ cũ. Bước kiểm tra ảnh xác nhận quan hệ với bài và loại ảnh, chưa chứng minh chữ thuộc đúng phiên bản.

**Đề xuất** lưu OCR theo cặp mã media và hash tệp. Chỉ kế thừa kết quả nếu hash khớp. Giữ bản cũ trong lịch sử và đánh dấu bản hiện tại chưa đọc được khi hash thay đổi. Kiểm thử cả đọc lại thành công, đọc lỗi cùng hash và đọc lỗi khác hash.

### 06. Che liên hệ chưa đồng nhất giữa các đường dữ liệu — Tái hiện và đọc mã

[`fb_scraper/analysis/ai/inputs.py:60–76,194–212`](../fb_scraper/analysis/ai/inputs.py#L60), [`fb_scraper/analysis/ai/responses.py:90–101`](../fb_scraper/analysis/ai/responses.py#L90), [`fb_scraper/analysis/evaluation.py:30–58`](../fb_scraper/analysis/evaluation.py#L30), [`fb_scraper/media/visual_analysis.py:105–135,175–198`](../fb_scraper/media/visual_analysis.py#L105), [`fb_scraper/web/templates/settings.html:94–95`](../fb_scraper/web/templates/settings.html#L94).

- **Tái hiện** với email giả trong OCR. `segment.text` đã thành `[EMAIL]`, nhưng `regions[].text` vẫn còn email gốc trong JSONL dùng gán nhãn. Đã kiểm tra riêng `wire_segments()` của phân tích văn bản và không thấy email trong phần này. Không được suy rộng lỗi xuất tệp thành kết luận rằng đường gửi văn bản cũng đã gửi email đó.
- **Đọc mã** cho thấy phân tích media độc lập nối phiên âm vào yêu cầu trực tiếp, chưa dùng `redact_contacts`. Ảnh và khung hình cũng có thể hiển thị thông tin liên hệ. Nhãn cài đặt “Che thông tin liên hệ trước khi gửi” không nêu giới hạn này.

**Đề xuất** tách bản gốc nội bộ khỏi bản chia sẻ. Chỉ xuất các trường cần để gán nhãn, loại hoặc che chữ vùng OCR, áp dụng lựa chọn che cho phiên âm và cho xem trước phạm vi gửi media. Kiểm thử bằng chuỗi giả duy nhất và tìm chuỗi đó trên toàn bộ bản xuất lẫn yêu cầu giả lập.

## Mức trung bình

### 07. Phiên bản dữ liệu có thể thay đổi sai theo cả hai hướng — Tái hiện

`fb_scraper/storage/schema_v7.sql:101–131`, [`fb_scraper/storage/post_store.py:22–52,107–140`](../fb_scraper/storage/post_store.py#L22), [`fb_scraper/common/content.py:48–60`](../fb_scraper/common/content.py#L48), [`fb_scraper/analysis/ai/batch_scope.py:35–55`](../fb_scraper/analysis/ai/batch_scope.py#L35).

- Lưu lại cùng bài, cùng chữ sau khi đã duyệt. Số dòng `post_versions` vẫn là 1, các đoạn gửi AI giống nhau, nhưng `data_version` tăng từ 1 lên 2. Kết quả cũ mất trạng thái hiện hành. Trigger phản ứng với việc cột xuất hiện trong câu UPDATE dù giá trị không đổi.
- Lưu “Shop open” rồi cập nhật bản đầy đủ ngắn hơn “Shop”. Hai lần quan sát đều còn trong raw, nhưng nội dung hiện hành vẫn là “Shop open”. Quy tắc giữ bản dài giúp tránh ghi đè bởi bản thu gọn, đồng thời có thể bỏ qua một chỉnh sửa thật.

**Đề xuất** tách lần quan sát, phiên bản nội dung và phiên bản đầu vào phân tích. So sánh những giá trị thực sự dùng trước khi vô hiệu hóa kết quả. Với bản ngắn hơn, ghi nhận trạng thái rút gọn hoặc nguồn xác nhận bản đầy đủ. Khi không chắc, giữ cả hai và cho người đọc biết có khác biệt.

### 08. Truy vết có thể gắn cả dữ liệu đến sau lúc gửi AI — Tái hiện

[`fb_scraper/analysis/ai/inputs.py:164–188`](../fb_scraper/analysis/ai/inputs.py#L164), [`fb_scraper/analysis/ai/editorial_inputs.py:12–19`](../fb_scraper/analysis/ai/editorial_inputs.py#L12), [`fb_scraper/analysis/ai/assessments.py:103–133`](../fb_scraper/analysis/ai/assessments.py#L103), [`fb_scraper/analysis/foundation_cli.py:103–123`](../fb_scraper/analysis/foundation_cli.py#L103).

Chuẩn bị đầu vào sau quan sát số 1, ghi quan sát số 2 rồi mới lưu kết quả của đầu vào cũ. Hệ thống đánh dấu `stale=true` đúng, nhưng `analysis_raw_refs` của kết quả này chứa cả 1 và 2. Truy vấn lấy toàn bộ quan sát của bài tại thời điểm lưu. Tiêu đề cũng được đọc qua kết nối mới sau khi đọc thân bài.

**Đề xuất** cố định các mã quan sát sử dụng và tiêu đề trong cùng ảnh chụp dữ liệu với thân bài. Phân biệt “đã dùng cho lần này” và “lịch sử liên quan đến bài”. Khi thử có cập nhật xen giữa, kết quả cũ chỉ được tham chiếu nguồn đã có lúc chuẩn bị.

### 09. Độ bao phủ có thể báo đủ khi còn thiếu phần lớn nội dung — Tái hiện

[`fb_scraper/analysis/ai/scoring.py:52–74,95–105,207–218`](../fb_scraper/analysis/ai/scoring.py#L52), [`fb_scraper/analysis/ai/inputs.py:79–94`](../fb_scraper/analysis/ai/inputs.py#L79), [`fb_scraper/analysis/ai/media_evidence.py:10–43`](../fb_scraper/analysis/ai/media_evidence.py#L10), [`fb_scraper/web/static/ai/ai-result.js:135–149`](../fb_scraper/web/static/ai/ai-result.js#L135).

| Trường hợp thử | Hành vi |
|---|---|
| Chỉ có phiên âm, đưa vào 2.000/20.000 ký tự của một tệp | Điểm bao phủ 100 do đếm ID tệp. Cờ cắt vẫn tồn tại và giúp chặn cảnh báo trong nhánh có phát hiện. |
| Có caption và một video chưa đọc, model không báo thiếu ngữ cảnh, không có phát hiện | Độ bao phủ 57 nhưng quyết định `NO_ALERT`, mức tin cậy cao. Ngưỡng bao phủ chỉ chặn nhánh có phát hiện. |
| Tệp hiện tại có hash A, hai lượt hoàn tất lần lượt cho A rồi B | Thống kê báo có văn bản từ lượt A. Bước lấy đoạn chọn lượt B trước rồi bỏ vì khác hash. Đầu vào không có phiên âm. |

**Đề xuất** dùng cùng một truy vấn chọn lượt hoàn tất mới nhất khớp hash. Tách “đã trích xuất” và “đã gửi”. Tính tỷ lệ theo lượng văn bản được gửi của từng loại. Khi nguồn chính chưa đọc, hiển thị rõ “chỉ đánh giá phần đã đọc” hoặc “chưa đủ dữ liệu” tùy mức thiếu.

### 10. Giao diện bỏ qua tuyên bố cần kiểm tra và giới hạn — Đọc mã

[`fb_scraper/analysis/ai/editorial_policy.py:118–164,172–203`](../fb_scraper/analysis/ai/editorial_policy.py#L118), [`fb_scraper/web/static/ai/ai-result.js:150–165,175–429`](../fb_scraper/web/static/ai/ai-result.js#L150), [`fb_scraper/web/dashboard/assessments.py:47–53,84–99`](../fb_scraper/web/dashboard/assessments.py#L47).

Nhánh hiện hành `renderEditorial()` hiển thị điểm, tiêu đề, đối tượng và phát hiện, nhưng không hiển thị danh sách `claims_to_verify`, `limitations` hay `reviewer_questions` do backend trả về. Nhánh lịch sử cũ có đọc `claims`. Dashboard lấy `evidence[0]`, trong khi backend thêm bằng chứng đối tượng trước bằng chứng phát hiện. Vì vậy người duyệt có thể nhìn thấy một đoạn nhắc tên thay vì căn cứ của phát hiện khiến bài được cảnh báo.

**Đề xuất** ưu tiên đoạn `findings[scoring.finding - 1].proof` khi có phát hiện quyết định. Nếu thiếu, ghi rõ chưa có trích dẫn cho hành vi. Hiển thị từng tuyên bố, tình trạng kiểm chứng, nguồn và câu hỏi còn mở, kể cả khi không có cảnh báo. Thử trường hợp đối tượng ở đoạn đầu và phát hiện ở đoạn sau.

### 11. Dashboard và báo cáo chấm điểm không tính cùng một phản hồi — Tái hiện

[`fb_scraper/storage/ai_reviews.py:16–23,61–75`](../fb_scraper/storage/ai_reviews.py#L16), [`fb_scraper/analysis/ai/score_report.py:42–72`](../fb_scraper/analysis/ai/score_report.py#L42), [`fb_scraper/web/static/ai/ai-result.js:102–111`](../fb_scraper/web/static/ai/ai-result.js#L102).

Gửi phản hồi `incorrect` không ghi chú cho một kết quả `CONTEXT_REVIEW` qua hàm xử lý API. API chấp nhận, dashboard tính một cảnh báo đã duyệt, nhưng `score-report` trả `labeled=0, skipped=1`. Báo cáo đòi ghi chú khớp chính xác hai chuỗi tiếng Việt. Giao diện hiện tự điền chuỗi đó, nên sai lệch chủ yếu xuất hiện với API, dữ liệu lịch sử hoặc khi đổi câu chữ.

**Đề xuất** dùng mã quyết định có cấu trúc chung cho API, dashboard và báo cáo. Giữ ghi chú là văn bản tùy chọn. Nếu thiếu căn cứ để diễn giải phản hồi cũ, chia `skipped` theo nguyên nhân. Báo cáo cần nêu mẫu số và phiên bản prompt, model, bộ quy tắc đã dùng.

### 12. Hàng đợi đếm bước kiểm tra cục bộ như một lượt gọi model — Tái hiện

[`fb_scraper/analysis/ai/editorial.py:88–94`](../fb_scraper/analysis/ai/editorial.py#L88), [`fb_scraper/analysis/ai/service.py:51–75,117–134`](../fb_scraper/analysis/ai/service.py#L51), [`fb_scraper/analysis/ai/batch.py:384–400,458–471`](../fb_scraper/analysis/ai/batch.py#L384), [`fb_scraper/web/collection/analysis.py:157–166`](../fb_scraper/web/collection/analysis.py#L157).

Với bài không có đoạn văn bản, bước kiểm tra cục bộ lưu `request_count=0` trong `config_snapshot.response_processing`. Hàng đợi đọc `result.processing` ở cấp ngoài và mặc định là 1. Thử trực tiếp `_process()` cho kết quả `done`, `gate=None` và yêu cầu nghỉ giữa bài. Không có yêu cầu mạng hay token phát sinh trong phép thử.

**Đề xuất** dùng một hợp đồng kết quả chung cho bước cục bộ, bộ nhớ đệm và model. Tách số bài đã xử lý khỏi số lần gọi dịch vụ. Kiểm tra với hai bài trống liên tiếp và một bài có dữ liệu.

### 13. Phương pháp lấy mẫu chưa khớp với hệ thống đang chạy — Đọc mã

[`fb_scraper/analysis/triage_dataset.py:82–123`](../fb_scraper/analysis/triage_dataset.py#L82), [`fb_scraper/analysis/evaluation.py:13–53`](../fb_scraper/analysis/evaluation.py#L13), [`fb_scraper/analysis/ai/editorial_policy.py:190–203`](../fb_scraper/analysis/ai/editorial_policy.py#L190), [`fb_scraper/analysis/ai/score_report.py:74–110`](../fb_scraper/analysis/ai/score_report.py#L74).

Luồng lấy mẫu phân tầng chỉ xét 10.000 ID đầu, đọc `triage`, `uncertainty` và `consensus` của các định dạng trước. Kết quả hiện tại dùng `alert.decision`, `scoring` và gán `intent=other`. Một số tầng vì vậy rơi vào giá trị mặc định. Luồng `sample` dùng ba nhãn cũ và chuẩn bị đầu vào khác lần chạy thật. `score-report` đo mẫu đã được duyệt và thử ngưỡng trên chính mẫu đó.

**Đề xuất** định nghĩa rõ đơn vị đánh giá theo bài, theo tuyên bố và theo trích dẫn. Lấy mẫu có cả bài bình thường, chưa rõ, thiếu dữ liệu và cảnh báo. Giữ các bản sao cùng nhóm, tách tập hiệu chỉnh khỏi tập kiểm thử, ghi nhận tỷ lệ bất đồng giữa hai người duyệt. Báo cáo riêng cảnh báo giả, bỏ sót, tỷ lệ hoãn và tỷ lệ có bằng chứng đúng nguồn. Kết quả từ phản hồi tự chọn chỉ mô tả nhóm được duyệt.

### 14. Nhãn tài khoản có thể làm lệch tập quan sát — Đọc mã và thiết kế

[`fb_scraper/storage/subjects.py:65–85,101–146`](../fb_scraper/storage/subjects.py#L65), [`fb_scraper/posts/pipeline.py:151–174`](../fb_scraper/posts/pipeline.py#L151), [`fb_scraper/storage/migration.py:119–126`](../fb_scraper/storage/migration.py#L119).

Trạng thái `safe` và `dangerous` do người dùng đặt thủ công. Danh sách đặt số bài cảnh báo cạnh nhãn của tài khoản hoặc nhóm. Trong một số luồng, chỉ cần có bản ghi xác minh là bài bị lọc, bất kể loại nhãn. Việc sửa ghi đè trạng thái, bỏ xác minh xóa dòng. Vì thế số liệu có thể đổi theo lịch sử gán nhãn và khó giải thích lại bằng trạng thái hiện tại.

**Đề xuất** tách đánh giá bài khỏi nhận định về người hoặc nhóm. Với báo cáo học thuật, bỏ nhãn quy kết cá nhân, dùng dữ liệu đã giảm thông tin nhận dạng, công bố số bài bị loại cùng tiêu chí loại. Không suy diễn quan điểm của một nhóm từ nội dung của thành viên.

## Mức thấp và khả năng bảo trì

- **Chế độ từ điển**. [`fb_scraper/analysis/search_strategy.py:22–33,89–107`](../fb_scraper/analysis/search_strategy.py#L22) chấp nhận `mode: disabled` nhưng khi gọi `shadow()` vẫn trả `mode=shadow` và có cụm khớp. Đã thử với YAML tạm chứa “học tập”. Cờ `enforced=false` vẫn đúng. Nên bỏ qua xử lý khi đã tắt và kiểm tra cả cờ `search_shadow` trong [`fb_scraper/analysis/ai/inputs.py:217–224`](../fb_scraper/analysis/ai/inputs.py#L217).
- **Tài liệu dữ liệu**. [`README.md:114–130`](../README.md#L114) ghi v18, 28 bảng và tên sao lưu cũ. [`fb_scraper/storage/schema.py:8–47`](../fb_scraper/storage/schema.py#L8) và DB mới cho v19 với 29 bảng ứng dụng. Xuất JSONL tạo 25 tệp theo danh mục riêng. Nên ghi rõ những gì bản xuất có và phạm vi bản sao lưu SQLite.
- **Kiểm thử**. Không tìm thấy bộ test tự động hoặc workflow CI được Git theo dõi theo quy ước thông thường. `scripts/check_code_size.py` chỉ cảnh báo độ dài. Kết quả hiện chỉ có `batch.py` vượt 500 dòng. Ưu tiên kiểm thử hành vi hơn tách tệp chỉ để đạt ngưỡng.

## Nhật ký xác minh

| Phép kiểm tra | Kết quả |
|---|---|
| Biên dịch trong bộ nhớ 154 tệp Python, gồm `main.py` và script | Đạt |
| Kiểm tra cú pháp và liên kết import/export của 33 module JavaScript theo `web/assets.py` | Đạt, chưa thực thi DOM |
| Đối chiếu phiên bản thư viện và `pip check` | Các gói trực tiếp chính và media khớp. Thiếu `sentence-transformers` tùy chọn của `requirements-search.txt`. Không phát hiện xung đột giữa các gói đã cài. |
| Tạo DB mới, lưu bài và phản hồi, xuất JSONL, đọc lại raw, sao lưu | Đạt với mẫu nhỏ. Manifest báo `complete`. Chưa phục hồi lên máy khác. |
| Mô phỏng v18 bằng DB tạm không có bảng v19, chạy nâng cấp | Tạo bản sao, giữ phản hồi, `integrity_check=ok`, không có lỗi khóa ngoại. Chưa thử trên DB v18 lịch sử thật. |
| Mã trích dẫn không tồn tại, phát ngôn phản bác, đầu vào trống | Lần lượt bị từ chối, `NO_ALERT`, `INSUFFICIENT_DATA` |
| Lưu phản hồi từ phiên bản đánh giá cũ | Bị từ chối với mã 409 như mong đợi |

## Thứ tự xử lý đề nghị

1. **Trước khi dùng dữ liệu thật** hoàn tất mục 01–06. Mỗi phát hiện phải truy ngược được đúng lời, đúng nguồn và đúng phiên bản. Mẫu chia sẻ phải qua kiểm tra che thông tin trên toàn bộ trường xuất.
2. **Trước khi trình diễn** xử lý mục 07–12. Dùng bài giả có một nhận định trung lập, một bài chia sẻ kèm phản bác, một video thiếu phiên âm và một lần duyệt đồng thời. Đối chiếu kết quả ở API, giao diện, lịch sử và báo cáo.
3. **Trước khi công bố số liệu** xử lý mục 13–14, cập nhật tài liệu và chạy kiểm thử hồi quy. Báo cáo tách số bài cần xem xét, số tuyên bố có thể kiểm chứng và số tuyên bố đã có nguồn độc lập. Giữ trạng thái chưa xác định khi thiếu căn cứ.
