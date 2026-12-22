# FBCollector

Hệ thống

Xem [quy tắc chấm điểm của FBCollector](docs/SCORING_DESIGN.md).
Model đọc nội dung và bình luận trong một yêu cầu. Python tính ba điểm theo từng nhận định, kiểm tra trích dẫn và quyết định trạng thái.
Tệp [editorial_rules.json](config/editorial_rules.json) lưu cấu hình chấm điểm.
Mỗi kết quả lưu mã băm của cấu hình đã dùng. Dữ liệu cũ vẫn xem được trong lịch sử.

## Giao diện Material 3

Giao diện FBCollector dùng hệ màu ngữ nghĩa, nút và thẻ bo góc, thanh điều hướng thích ứng theo [Material 3](https://m3.material.io/). Desktop có thanh điều hướng mở rộng hoặc thu gọn; điện thoại dùng menu trượt, hỗ trợ bàn phím và giao diện sáng/tối.

- **Tổng quan**: số liệu thực, công việc chờ xử lý, độ phủ phân tích theo ngày thu thập, chất lượng dữ liệu và hoạt động gần đây.
- **Thu thập**: nhập URL/từ khóa, tùy chọn xử lý, theo dõi tiến độ và mở lịch sử từng lượt.
- **Công việc** hiển thị tác vụ đang chạy, đang chờ, đã tạm dừng và lịch thu thập kế tiếp. Khi mở một trang, bạn có thể bấm thanh tiến độ phía trên để xem bước phân tích, số bài đã xử lý và thời gian chờ API. Trạng thái tự cập nhật mỗi 2 giây khi tab đang hiển thị. Mục gần đây chỉ là bản tóm tắt, các yêu cầu phân tích riêng lẻ được giữ trong bộ nhớ đến khi tắt máy chủ.
- **Data**: tìm kiếm, lọc trạng thái, xem nhanh, chọn tối đa 200 bài để xuất hoặc phân tích các bài còn thiếu kết quả trong lựa chọn.
- **Chi tiết bài viết** có hai tab Bài viết và Phân tích & bằng chứng. Nếu bài có cảnh báo, bạn có thể đánh giá ngay phía trên hai tab.
- **Cấu hình API** (`/ai-config`): lưu nhiều kết nối 9Router, FreeLLMAPI hoặc API tương thích OpenAI. Mỗi kết nối có tên, Base URL, model và API key riêng; để trống key khi sửa sẽ giữ key của đúng cấu hình đó. Có thể chọn mặc định, kiểm tra kết nối và xóa cấu hình không còn dùng.

Các màn hình dùng dữ liệu đã lưu, không thêm số liệu minh họa. Mở trang, lọc và đọc bằng chứng không gọi model. Phân tích, thu thập và xử lý media vẫn là các thao tác riêng do người dùng bắt đầu.

## Khởi động trên Windows

Chạy tại thư mục chứa `main.py` bằng PowerShell.

```powershell
.\.venv\Scripts\python.exe main.py web --open
```

Giao diện mặc định ở http://127.0.0.1:8765. Nếu server phiên bản cũ vẫn chạy, dừng bằng Ctrl+C trước khi khởi động phiên bản mới. `web --open` dùng lại server đang chạy nếu cổng đã được dùng bởi ứng dụng.

Môi trường hiện tại được kiểm thử bằng Python 3.13.6. Khi cài lần đầu, dùng Python 3.13 và các phiên bản thư viện được ghim trong requirements.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Cấu hình Chrome trong `.env` theo `.env.example`. Chrome của project dùng hồ sơ đăng nhập riêng `fb_profile`. Chỉ thu thập nội dung có quyền truy cập, dừng khi gặp đăng nhập, checkpoint hoặc CAPTCHA để người dùng xử lý.

## Media: ảnh, video và âm thanh

Mở **Media** ở thanh điều hướng (`/posts/media`). Thư viện dạng lưới có tìm kiếm, lọc loại và phân trang 24 tệp. Bấm media để mở bài viết chứa nó, kể cả media trong bình luận.

Chọn **Phân tích ảnh / video**, tích media trong lưới hoặc tải tệp lên. Model mặc định cần hỗ trợ hình ảnh. Có thể thêm yêu cầu phân tích. Mỗi lượt tối đa 8 tệp; ảnh tối đa 25 MB. Ảnh được gửi dưới dạng hình ảnh; video lấy mẫu tối đa 12 khung kèm mốc thời gian và lời phiên âm đã có. Kết quả mô tả, chữ nhìn thấy, quan sát và giới hạn được lưu riêng trong `media_ai_analyses`, có model/provider/prompt/hash và lịch sử. Chỉ gọi API khi bấm bắt đầu phân tích; kết quả và đánh giá bài viết được giữ riêng.

Mở **Trích xuất âm thanh và chữ trong video** để nhập tệp tối đa 512 MB,
30 phút; bỏ trống ID bài để tạo bản ghi mới, hoặc nhập ID để gắn vào bài đang có.
Chọn model phiên âm và ngôn ngữ; có thể bật OCR khung hình video. Cài phần mở rộng:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-media.txt
```

Phiên âm chạy cục bộ bằng faster-whisper trên CPU; lần dùng đầu tải model vào
`data/models/whisper/`. PyAV đi kèm thư viện FFmpeg nên không cần cài `ffmpeg.exe`.
Model Base đã được chuẩn bị trong môi trường phát triển hiện tại. Tệp gốc và tệp dẫn
xuất nằm trong `data/osint/media/`; ảnh nhập nằm trong `data/osint/images/`. Database hiện dùng schema v18 và tự sao lưu trước migration.

Bấm mốc thời gian để phát lại lời thoại. Khi xử lý xong, chọn **Phân tích**
để dùng lời phiên âm/OCR làm nguồn đầu vào; phiên âm không tự gọi gateway AI.
Mỗi lần xử lý giữ một phiên bản riêng; lần lỗi/dừng không thay kết quả hoàn tất trước đó.
Trích dẫn AI giữ ID phiên bản và mốc thời gian để nghe/xem lại từ chi tiết tuyên bố.

Khi thu thập, bật **Lấy văn bản từ video** để tải video công khai truy cập được,
phiên âm và tùy chọn OCR khung hình trước khi gọi AI. Hỗ trợ tệp trực tiếp và
DASH tĩnh không mã hóa; giữ nguyên caption và báo thiếu nếu không đọc được media.
Trong **Theo URL**, dán permalink để chỉ thu thập bài/video đó.
OCR video lấy mẫu tối đa
120 khung hình, không mô tả toàn bộ cảnh/hành động. Chỉ nhận dạng track âm thanh đầu tiên;
chưa tách người nói. Phiên âm và OCR có thể sai, cần nghe/xem lại trước khi xác minh.
Codec gốc phụ thuộc trình duyệt; video có âm thanh cung cấp thêm bản WAV để nghe lại.
Xem [thiết kế và vận hành media](docs/MEDIA_WORKFLOW.md).

## Quy trình sử dụng

Ở trang **Thu thập**, nhập URL/từ khóa rồi bấm **Cấu hình** để mở modal.
Các nhóm gồm phạm vi bài/bình luận,
trích chữ trong ảnh, phiên âm video và bật hoặc tắt phân tích.
Đóng cửa sổ hoặc bấm **Áp dụng cấu hình** giữ lựa chọn trong trang hiện tại;
chỉ **Bắt đầu thu thập** mới chạy tác vụ. Khi đang chạy, modal chỉ cho xem.

Phân tích đối chiếu tiêu đề, thân bài, chữ OCR và phiên âm. Bình luận có dấu hiệu đe dọa được đánh dấu riêng.
Xem [quy tắc quyết định và cách hiệu chỉnh](docs/SCORING_DESIGN.md).
Ứng dụng không tự phân tích lại toàn bộ dữ liệu khi đổi tiêu chí.

Nền tảng P0 dùng schema v18: raw JSON nén theo ngày ngoài DB, ảnh lưu theo hash, dấu vân tay
văn bản/ảnh/audio/video, bằng chứng media có timestamp/bbox khi có dữ liệu định vị,
và lưu phiên bản đầu vào phân tích. Kho tài liệu KB/RAG đã được gỡ khỏi giao diện, API
và luồng phân tích mới. Gate chất lượng tối thiểu áp dụng cho lượt AI tự động, không gán nhãn đúng/sai. Xem [phạm vi P0](docs/FOUNDATION_P0.md).

Tạo tập chờ gán nhãn từ dữ liệu thật bằng `main.py foundation sample --count 200 --output data/evaluation/pending.jsonl`.
Không tự điền nhãn hay báo độ chính xác khi chưa có người duyệt; dữ liệu chưa đủ
thì manifest ghi số mẫu còn thiếu. Xem [đối chiếu ba tài liệu và điều kiện nghiệm thu](docs/ROADMAP_EXECUTION.md)
để biết phần đã triển khai và phần còn chờ tập vàng/provider thật. `foundation baseline`
tạo báo cáo một lệnh; `foundation sample-media` tạo tập media chờ chú giải, không tự điền nhãn.

1. Vào **Cấu hình API**, bấm **Thêm cấu hình**, nhập tên, API key, Base URL và model. Có thể tạo nhiều cấu hình cùng nhà cung cấp với các key khác nhau. 9Router cục bộ dùng `http://127.0.0.1:20128/v1`; nhập ID model hoặc tên combo thực tế và bấm **Kiểm tra kết nối** để tải danh sách model. Xem [hướng dẫn 9Router](docs/NINEROUTER.md). Ứng dụng không tự tạo model, combo hoặc profile trong gateway.
2. Vào **Thu thập**, nhập URL công khai hoặc từ khóa chủ đề. Đặt giới hạn bài, bình luận và tùy chọn OCR. Playwright đọc nội dung trang mà không gọi model để điều hướng.
3. Có thể nhập file JSON, JSONL, CSV hoặc SQLite ở **Bài viết → Nhập dữ liệu**. Nhập file không tự gọi AI.
4. Mở **Phân tích** trên menu. Chọn **Bài chưa phân tích** để xử lý bài còn thiếu kết quả, **Toàn bộ** để chạy lại cả bài đã có kết quả hoặc **Một bài** để tìm một bài hay dán văn bản thử. Xem trước tiêu đề, nội dung, OCR và phần bình luận tác giả theo cấu hình. Thông tin liên hệ được che theo lựa chọn.
5. Xem điểm rủi ro, tin cậy và độ đầy đủ bên cạnh kết quả. Các điều khoản chỉ dùng để tham chiếu. Điểm không kết luận vi phạm.
6. Mở **Data** để xem từng bài và các bằng chứng đã lưu.
   Bài có kết quả nhưng nguồn đã đổi được đánh dấu **Cần phân tích lại**.

Kho KB/RAG đã gỡ; phiên bản này không tự tìm kiếm web hay gọi dịch vụ kiểm chứng bên ngoài. Bộ nhãn không xếp loại tác giả theo quan điểm chính trị.

Key được lưu riêng theo gateway và bảo vệ bằng Windows DPAPI. Có thể dùng
`NINEROUTER_API_KEY` hoặc `FREELLMAPI_API_KEY` trong `.env`, tương ứng với gateway
đã chọn trên giao diện. Key không được trả lại trình duyệt.

## Dữ liệu riêng cho phiên bản mới

| Vị trí                       | Nội dung                                            |
| ---------------------------- | --------------------------------------------------- |
| `data/osint/osint.db`        | Database của OSINT Workspace                        |
| `data/osint/images/`         | Ảnh của các lượt thu thập mới                       |
| `data/osint/*.jsonl`         | Snapshot xuất từ database mới                       |
| `data/osint/.ai-config.json` | Cấu hình gateway mới, key bảo vệ bằng Windows DPAPI |
| `data/models/easyocr/`       | Bộ model OCR dùng chung để tránh tải lại            |
| `fb_profile/`                | Hồ sơ Chrome hiện có                                |

Database `data/posts.db`, ảnh, bản sao lưu và cấu hình cũ được giữ nguyên. Dữ liệu cũ không tự nhập hoặc đổi nhãn. Có thể chủ động nhập bài cũ qua Nhập dữ liệu rồi phân tích lại bằng hợp đồng mới. Trong lần chuyển đổi này, cấu hình kết nối FreeLLMAPI hiện có được sao chép sang vùng mới để tiếp tục dùng, file cũ được giữ nguyên. Với bản cài đặt mới, nhập key trên giao diện hoặc đặt `FREELLMAPI_API_KEY` trong `.env`.

Schema v18 có 28 bảng. Trước khi nâng cấp, ứng dụng tự tạo bản sao SQLite
`osint.before-v18-*.db`. Bảng phân tích và tệp xuất JSONL mới dùng tên
`ai_assessments`. Các bản xuất cũ được giữ riêng.
Xem [cấu trúc dữ liệu](docs/DATABASE_SCHEMA.md) và [bản đồ mã nguồn](docs/PROJECT_INVENTORY.md).

## Lệnh đọc dữ liệu và xuất snapshot

```powershell
.\.venv\Scripts\python.exe main.py analyze list --limit 20
.\.venv\Scripts\python.exe main.py analyze show 13
.\.venv\Scripts\python.exe main.py analyze history 13
.\.venv\Scripts\python.exe main.py analyze report
.\.venv\Scripts\python.exe main.py storage --export-jsonl
```

ID ở `show` và `history` là ID nội bộ của database hiện tại.

## Thành phần chính

| Module                   | Vai trò                                                                   |
| ------------------------ | ------------------------------------------------------------------------- |
| `fb_scraper/posts`       | Thu thập bài viết bằng Playwright                                         |
| `fb_scraper/ocr`         | OCR tiếng Việt và tiếng Anh                                               |
| `fb_scraper/analysis/ai` | Chuẩn bị dữ liệu, hợp đồng JSON, kiểm tra bằng chứng, gateway và hàng đợi |
| `fb_scraper/web`         | Dashboard, thu thập, bài viết, phân tích và lịch sử                       |

## Cấu hình và bình luận

Trong **Cấu hình API → Phân tích và quyền riêng tư**, nhập số nguyên dương cho số bình luận tối đa mỗi bài và số ký tự tối đa mỗi yêu cầu.
Mặc định là 100 bình luận và 12.000 ký tự. Hai giá trị dùng chung cho các kết nối.
Bài viết, văn bản dán, OCR, phiên âm và bình luận dùng chung giới hạn ký tự. Model và gateway có giới hạn token riêng.
Chỉ gửi bình luận nguyên vẹn vừa ngân sách ký tự còn lại, che thông tin liên hệ và bỏ trường tác giả.
Ứng dụng đếm theo ID, hiển thị số đã đọc, số chưa đọc và loại trùng nội dung trước khi tính điểm bổ sung.
Khi danh sách ID model trả về bị thiếu hoặc trùng, ứng dụng giữ kết quả bài và vô hiệu điểm bình luận.

Kho tài liệu đối chiếu đã được gỡ: không còn trang quản lý, menu, mã nhập/duyệt/truy hồi, tùy chọn RAG hoặc các lệnh `kb-*`. Cấu hình RAG cũ bị vô hiệu hóa. Migration v15 gỡ các bảng KB và chỉ mục FTS; dữ liệu cũ nằm trong bản sao trước migration. Snapshot nằm sẵn trong kết quả AI lịch sử vẫn được giữ.

Trong **Cấu hình API**, chọn một kết nối đã lưu và bấm **Đặt làm mặc định**.
Tất cả lượt phân tích dùng model của kết nối này, bao gồm bài viết, bình luận,
ảnh, video, các bài chọn trong Data và các lượt thu thập tự động.
Nếu thay đổi kết nối hoặc model khi hàng đợi đang tạm dừng, hãy tạo lượt mới.

Với **Bài chưa phân tích** (mặc định)
và **Toàn bộ**, bạn có thể chọn một lượt thu thập hoặc tất cả các lượt. **Toàn bộ** yêu cầu
xác nhận trước khi bắt đầu, bỏ qua bộ nhớ đệm và lưu kết quả mới bên cạnh lịch sử cũ.
Với **Một bài**, tìm theo nội dung, tác giả hoặc nhập mã dạng `#123`.

Chọn **Tạm dừng** để giữ hàng đợi và tiếp tục sau.
Chọn **Hủy lượt phân tích** ngay trên thẻ **Phân tích hàng loạt** trong **Công việc** hoặc ở trang
**Phân tích** để kết thúc lượt đang chạy, đang chờ hoặc đã tạm dừng.
Sau khi xác nhận, hệ thống không gửi thêm bài. Yêu cầu đã gửi có thể hoàn tất và tính phí.
Các kết quả đã lưu được giữ nguyên. Bài chưa xử lý có thể được chọn trong lượt mới.

OCR và phiên âm chạy cục bộ. Khi phân tích bài viết, model đọc phần văn bản trích xuất.
Khi gửi trực tiếp ảnh hoặc khung hình từ **Media**, model mặc định cần hỗ trợ hình ảnh.
Ứng dụng không tự chuyển sang model khác khi gặp lỗi.

Các key tiếp tục được bảo vệ bằng Windows DPAPI và không được trả về trình duyệt hay lưu trong snapshot phân tích. Cấu hình hiện có được đọc tương thích và chỉ chuyển sang danh sách nhiều kết nối khi bạn lưu thay đổi. API tùy chỉnh cần hỗ trợ `chat/completions` và phản hồi JSON theo giao thức OpenAI.

## Văn bản video khi crawl và một bài viết cụ thể

Trong **Thu thập**, bật **Trích văn bản từ video trước khi phân tích**. Worker tải các video công khai có nguồn native truy cập được, lưu tệp gốc cùng SHA-256, xếp hàng phiên âm tiếng Việt bằng faster-whisper/base rồi đợi hoàn tất trước bước AI. Có thể bật OCR khung hình. Caption vẫn giữ nguyên; phiên âm/OCR là các nguồn riêng có mốc thời gian và bằng chứng. Giới hạn hiện tại là 20 video/lượt, 512 MB và 30 phút/video.

Nguồn dùng blob/MSE được thử đọc URL video native từ dữ liệu đã có của đúng bài công khai. Hỗ trợ cả DASH tĩnh không có bảo vệ nội dung: tải hai luồng vào máy và ghép audio/video bằng PyAV, giữ bản nguồn cùng SHA-256. Không xử lý luồng có ContentProtection hoặc DRM. Nếu không lấy được tệp đầy đủ, ứng dụng báo phần media còn thiếu và chỉ phân tích caption/nguồn đã đọc được. Kết quả lưu mức độ bao phủ media và không mặc định đã xem toàn bộ video.

Trong **Theo URL**, nhập một permalink công khai để thu thập/phân tích đúng bài đó. Có thể bật trích video, OCR và bình luận như lượt thông thường. Chế độ này dùng Playwright; không lấy bài được gợi ý thay thế. URL bài cụ thể cũng được nhận diện ở chế độ Tự nhận diện.

## Data

Menu **Data** (`/posts`) gộp kho bài viết và danh sách cảnh báo.
Cột **Kết quả** hiển thị điểm rủi ro trên thang 100 của lần phân tích hiện hành.
Di chuột lên điểm để xem độ tin cậy và độ đầy đủ dữ liệu. Khi nguồn thay đổi, cột này
hiện **Cần phân tích lại**. Mặc định 10 bài/trang, có thể chọn 20/30/50 và chuyển trang.

Danh sách mặc định xếp theo thời gian thu thập mới nhất. Có thể đổi sang cũ nhất
hoặc xếp theo tên tác giả A → Z hay Z → A. Bộ lọc áp dụng trên tất cả các trang.

- **Mức độ** gồm Cảnh báo, Cần thêm bằng chứng, Bình thường và bộ lọc riêng cho bài Chưa đủ dữ liệu.
- **Phân tích** gồm Đã phân tích, Chưa phân tích, Cần phân tích lại, Đã chấm điểm và Phân tích chưa có điểm.
- **Đánh giá** lọc các kết quả còn hiệu lực theo trạng thái đã đánh giá, chưa đánh giá hoặc từng lựa chọn
  của người đánh giá. Chẳng hạn có thể tìm Cảnh báo giả hoặc Bỏ sót cảnh báo.
- **Nguồn** giới hạn danh sách theo nguồn thu thập. Ô tìm kiếm tra nội dung, tên tác giả và tên nguồn.

**Cần thêm bằng chứng** chỉ áp dụng khi có phát hiện
cụ thể với điểm rủi ro lớn hơn 0 cần kiểm tra. Khi không có phát hiện như vậy,
việc chưa rõ phạm vi Việt Nam hoặc độ tin cậy chung thấp tự nó không làm tăng rủi ro.
Bài đủ nội dung được xếp **Bình thường** với 0 điểm. Bài thiếu văn bản, bị cắt,
thiếu ngữ cảnh quan trọng hoặc có tiêu đề chưa được phần thân làm rõ sẽ hiện
**Chưa đủ dữ liệu** và **Chưa thể chấm**. Chi tiết bài ghi lý do.
Nếu người đọc thay đổi nhãn, cột kết quả vẫn ghi rõ điểm gốc của lần phân tích.

Mở kết quả hiện hành để xác nhận, báo cảnh báo giả hoặc ghi nhận bài bị bỏ sót.
Chạy `main.py foundation score-report` để so sánh các ngưỡng trên phản hồi có cùng cấu hình chấm điểm.
Để sửa lựa chọn, mở lại bài trong Data và bấm **Đổi đánh giá**.

Bấm bài để mở `/posts/detail?post_id=<id>`. Bài chưa phân tích vẫn đọc được và có
liên kết phân tích bài đó. Trang chi tiết chia các tab Bài viết, Phân tích & bằng
chứng. Bộ lọc, trang và số bài/trang được giữ khi quay lại. Các liên
kết `/review` cũ chuyển đến danh sách chung; liên kết bài cũ mở đúng chi tiết.

Ô chọn đầu bảng chỉ áp dụng cho trang đang xem. **Chọn tất cả** chọn toàn bộ bài khớp
bộ lọc tại thời điểm bấm. Có thể bỏ chọn từng bài trước khi xuất JSON hoặc phân tích.
Đổi trang hay đổi thứ tự vẫn giữ lựa chọn. Đổi bộ lọc hoặc tìm kiếm sẽ xóa lựa chọn.
**Phân tích bài đã chọn** chạy một lần mới cho từng bài đã chọn, kể cả bài đã có kết quả.
Trong **Một bài**, bấm **Phân tích lại** để chạy mới cho bài đã lưu. Cả hai thao tác đều
bỏ qua bộ nhớ đệm, giữ lịch sử cũ và có thể phát sinh chi phí API.

Ảnh và audio/video hiện dưới nội dung theo tệp thực có; không có tab media trống
hoặc nút thêm media trong chi tiết. Kết quả mới, lịch sử và trang chi tiết bài viết
đều ẩn các mục riêng về trích dẫn nguồn, câu hỏi và giới hạn phân tích.
Bằng chứng gắn với từng phát hiện và dữ liệu gốc vẫn được giữ.

### Phản hồi 9Router dạng SSE

Client yêu cầu `stream: false` và nhận cả JSON lẫn phản hồi `text/event-stream` từ gateway. Với SSE, ghép các delta của cùng một phản hồi, giữ model/usage/refusal/finish reason và chỉ đưa phản hồi đã có tín hiệu kết thúc sang bộ kiểm tra hợp đồng. Luồng đứt, dữ liệu sai dạng hoặc HTML không được lưu làm kết quả; hàng đợi tạm dừng khi gặp lỗi transport để tránh làm lỗi hàng loạt bài. HTTP 503 vẫn cần gateway/upstream phục hồi; lỗi trích dẫn vẫn phải sửa ở phản hồi model, không bỏ qua kiểm tra bằng chứng.

### Cấu hình kết nối và trạng thái tuyến

Trang Cấu hình API hỗ trợ tối đa 50 kết nối riêng, hiển thị số đã lưu. Danh sách dài có thanh cuộn riêng. Thông tin trạng thái phân biệt thiếu key, đang tạm nghỉ và đã hết thời gian nghỉ; kiểm tra trạng thái này chỉ đọc dữ liệu cục bộ. Lỗi tạm nghỉ có số giây đếm ngược, không tự gửi lại yêu cầu model. Đổi key/model/endpoint chỉ xóa trạng thái tạm nghỉ của cấu hình tương ứng; không đổi model hoặc lấy key từ cấu hình khác.

Gateway HTTP 503 có `Retry-After` được xử lý như thời gian chờ thực tế của upstream (giây hoặc HTTP-date, tối đa 7 ngày). Circuit không rút ngắn thời gian chờ ba giờ thành một giờ; giao diện một bài và hàng đợi hiển thị đếm ngược, không tự gửi lại. Đã kiểm thử header 11.059 giây bằng gateway giả lập.

## Module Thu thập dùng chung

Bốn tab Lượt thu thập, Nguồn theo dõi, Từ khóa tìm kiếm và Lịch sử thu thập dùng chung một module:

- `fb_scraper/web/collection/pages.py`: khai báo bốn trang và thanh tab duy nhất.
- `fb_scraper/web/collection/api.py`: API `/api/collect/*` cho cả bốn phần; giữ các endpoint cũ để tương thích.
- `fb_scraper/web/templates/collect/`: khung `workspace.html` và bốn nội dung con.
- `fb_scraper/web/static/collect/`: một entry point `collect.js`, mã từng chức năng và các tùy chọn crawl.

Các địa chỉ `/`, `/collect/sources`, `/collect/keywords`, `/history` tiếp tục hoạt động. Cả bốn tab cùng chọn mục Thu thập trên menu. Trang nhập dataset thuộc Nội dung, dùng module riêng `posts/import.js`. Cấu trúc database và dữ liệu không thay đổi.

## Thu thập tự động

1. Mở **Thu thập → Nguồn theo dõi** để thêm Trang hoặc nhóm, hoặc **Từ khóa tìm kiếm** để thêm từ khóa. Bật mục muốn theo dõi.
2. Mở **Cấu hình** để đặt giới hạn, công cụ, OCR, phiên âm video và tùy chọn phân tích. Hai tab này mặc định chỉ thu thập. Các tùy chọn xử lý dùng cùng biểu mẫu với thu thập qua URL.
3. Trong **Thu thập tự động**, bấm **Đặt lịch**, chọn một mục, nhập số phút, giờ hoặc ngày rồi bấm **Lưu lịch**. Lịch đầu tiên chạy sau khoảng đã chọn. Nút thu thập thủ công vẫn chạy các mục đang bật theo phạm vi đã chọn.
4. Mỗi mục có một lịch riêng. Đặt lại lịch của cùng mục sẽ thay tùy chọn đã lưu bằng cấu hình trên màn hình. Mỗi lượt dùng model mặc định khi bắt đầu. Lịch không lưu model hay API key.
5. Xem lần chạy kế tiếp, tạm dừng, tiếp tục hoặc xóa lịch ngay trong thẻ lịch. Tắt theo dõi cũng tạm dừng lịch. Khi bật lại, bấm **Tiếp tục** để tính lại thời gian chờ. Xóa từ khóa sẽ xóa lịch tương ứng. Để dừng tác vụ đang chạy, dùng nút dừng ở **Lượt thu thập**.

Máy chủ `main.py web` kiểm tra mỗi 10 giây, kể cả khi đóng tab giao diện. Giữ máy hoạt động và phiên Chrome sẵn sàng. Nếu ứng dụng nghỉ qua nhiều chu kỳ, mỗi lịch quá hạn chạy bù một lượt. Trong cùng máy chủ, các lượt chạy lần lượt. Khoảng lặp tính từ lúc bắt đầu lượt. **Lịch sử thu thập** đánh dấu các lượt tự động. Không cần chạy thêm `monitor --loop` cho cùng nguồn.

## Khởi chạy trên Windows

Mở `start_ui.cmd` để chạy giao diện. Khi server đã có sẵn, launcher dùng lại server đó. Sau khi lệnh launcher kết thúc, cửa sổ chờ phím bấm thay vì tự đóng, kể cả khi có lỗi; mã thoát ban đầu được giữ. Khi server đang chạy trực tiếp trong terminal, giữ terminal đó mở; Ctrl+C dừng server.
