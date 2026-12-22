# Kết nối 9Router

9Router cung cấp Chat Completions tương thích OpenAI. Base URL cục bộ mặc định
là `http://127.0.0.1:20128/v1`. Đối chiếu
[tài liệu tích hợp của 9Router](https://github.com/decolua/9router/blob/master/gitbook/content/en/integration/other-tools.md).

## Cấu hình trên giao diện

1. Mở **Phân tích → Phân tích AI → Cấu hình kết nối AI**.
2. Chọn **Gateway AI → 9Router**.
3. Nhập Base URL. Có thể dùng cổng khác trên máy này hoặc URL HTTPS của máy chủ
   9Router riêng, ví dụ `https://router.example/v1`.
4. Nhập API key được cấp trong dashboard 9Router. Không dùng key của
   FreeLLMAPI hay key trực tiếp của nhà cung cấp upstream ở ô này.
5. Nhập ID model hoặc tên combo có sẵn trong 9Router, rồi **Lưu cấu hình**.
6. Bấm **Kiểm tra kết nối** để đọc danh sách model. Nếu chưa biết ID, có thể
   giữ `auto` để lưu kết nối trước, chọn ID trong ô model và lưu lại. Bấm **Đặt làm mặc định** để áp dụng.
   `auto` không được bảo đảm tồn tại trong 9Router.
7. Xem trước văn bản rồi chạy một bài hoặc hàng đợi theo lượt thu thập.

Kiểm tra kết nối chỉ gọi `GET /v1/models`, không gửi bài để suy luận. Tên combo
có thể không nằm trong danh sách model; nhập đúng tên đã tạo trong dashboard.
Ứng dụng không tự tạo combo, model, tài khoản upstream hoặc mua quota.

Nếu key giới hạn model, phải chọn đúng model được cấp quyền. HTTP 403 với
thông báo model không được phép không có nghĩa Base URL sai hoặc key hỏng.
Ứng dụng hiện phân biệt lỗi `model_access` và tạm dừng hàng đợi để người dùng
đổi model, giữ các bài còn chờ. Model có hậu tố như `[1m]` được giữ nguyên.

## Key và chuyển gateway

Key được giữ riêng theo gateway trong `data/osint/.ai-config.json`. Trên
Windows, mỗi key được bảo vệ bằng DPAPI của tài khoản đang chạy ứng dụng.
Chuyển giữa 9Router và FreeLLMAPI khôi phục key/model/URL tương ứng; key không
được trả về trình duyệt. **Xóa key đã lưu** chỉ xóa key của gateway đang chọn.
Khi đổi Base URL của một kết nối đã có key, cần nhập lại key cho địa chỉ mới.

Có thể đặt `NINEROUTER_API_KEY` trong `.env` rồi chọn 9Router trên giao diện.
Key nhập qua giao diện được ưu tiên. `FREELLMAPI_API_KEY` chỉ dành cho FreeLLMAPI,
không được dùng thay cho key 9Router. Xóa key cục bộ không xóa biến môi trường.

## Hành vi phân tích

- Gửi `Authorization: Bearer <key>` đến endpoint đã chọn và dùng
  `POST /v1/chat/completions`. Không theo redirect và không đưa key vào URL.
- 9Router dùng chế độ `json_object`, kèm schema tham chiếu trong yêu cầu.
  Backend vẫn kiểm tra schema, quote và vị trí media trước khi lưu kết quả.
  Model cần hỗ trợ sinh JSON; kết nối thành công chưa chứng minh chất lượng.
- Lịch sử ghi `provider=9router`, model yêu cầu/thực tế, cấu hình, token và
  hợp đồng yêu cầu. Không suy đoán upstream nếu gateway không báo tuyến.
- Phân tích từng bài, hàng đợi và xử lý sau thu thập dùng gateway đã lưu.
- Phiên âm Whisper và OCR chạy cục bộ. Phân tích trực tiếp trong Media gửi ảnh hoặc khung hình đến model mặc định.

## Model mặc định

Trong **Cấu hình API**, chọn kết nối rồi bấm **Đặt làm mặc định**.
Mọi tác vụ phân tích gửi cùng ID model tới gateway. Để cố định model, nhập ID cụ thể.
Nếu dùng combo, 9Router quyết định model thực tế cho từng yêu cầu.
FBCollector không đổi kết nối khi lỗi hoặc hết hạn mức.
