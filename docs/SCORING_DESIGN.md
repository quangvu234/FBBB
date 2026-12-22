# FBCollector — thiết kế chấm điểm cảnh báo

**Phiên bản đang áp dụng** — `fbcollector-score-1.0`. Các trọng số ban đầu chưa được hiệu chỉnh trên mẫu đại diện.
Định dạng lưu `editorial-alert-v1` được giữ để đọc dữ liệu cũ. Dùng `result.scoring.version` và `rules_sha256` để phân biệt phiên bản bộ điểm.
Các phân tích cũ không được tự chấm lại. Chọn phân tích lại từng bài để tạo bản mới.

## 1. Phạm vi đã thống nhất

| Câu | Quyết định |
| --- | --- |
| 1C, 2B | Gộp các hành vi trùng nhau trong Điều 7 và Điều 13 của [Luật An ninh mạng 116/2025/QH15](https://vanban.chinhphu.vn/?classid=1&docid=216499&orggroupid=1&pageid=27160). Chỉ xét nội dung liên quan trực tiếp đến Việt Nam. |
| 3D, 4D, 10B | Xét từng nhận định trong tiêu đề, caption, hình ảnh, âm thanh và video. Chấm bình luận riêng. Phản ứng trong bình luận có thể bổ sung điểm cho lời dẫn dắt có trong bài. |
| 5, 6B, 7 | Tách lời tác giả khỏi lời trích, đưa tin và phản bác. Phần tác giả tự viết vẫn có thể tạo cảnh báo theo tiêu chí biên tập về lãnh đạo và cách vận hành Nhà nước. |
| 8B, 9C | Cáo buộc sai phạm thiếu nguồn đối chiếu cần thêm bằng chứng. Đọc riêng tiêu đề và thân bài rồi kiểm tra mối liên hệ. |
| 11B, 12C, 13C | Ba điểm riêng từ 0 đến 100. Gộp bằng chứng trùng, chỉ cộng thêm cho hành vi độc lập. |
| 14C, 15B, 16A | Một lượt LLM để đọc hiểu. Python quyết định theo quy tắc. Ưu tiên giảm cảnh báo giả. |
| 17A, 18D | Có thể nhận kết quả model tự đánh giá cao dù thiếu trích dẫn chính xác. Việc xác minh giả mạo media do người dùng thực hiện. |
| 19B, 20C | Phản hồi cho cả ba trạng thái, không bắt buộc ghi nguyên nhân. Thử trọng số mới trên mẫu đã gán nhãn và chờ phê duyệt. |

## 2. Tách hai căn cứ cảnh báo

Mỗi phát hiện có thể mang một hoặc cả hai loại căn cứ. Giao diện ghi rõ loại nào đã dẫn tới cảnh báo.

- **Tiêu chí biên tập của dự án** xét lời tác giả tự viết hoặc tán thành. Ví dụ như phê bình đích danh lãnh đạo Đảng khi bàn về chính sách, mỉa mai lãnh đạo Nhà nước hoặc chê bai cách vận hành của Nhà nước trong phần phản bác. Chỉ nhắc tên, nêu sự kiện, phản ánh bất cập hoặc kiến nghị ôn hòa chưa đủ. Phải chỉ ra lời nào hướng đến ai hoặc điều gì. Khi đối tượng hay ý mỉa mai chưa rõ, chọn Cần thêm bằng chứng.
- **Dấu hiệu cần đối chiếu điều luật** mô tả hành vi quan sát được, lưu điểm, khoản, điều tham chiếu và điều kiện còn thiếu. Không suy ra vi phạm, động cơ, thiệt hại hoặc tính sai sự thật từ điểm số. Phê bình hay mỉa mai theo tiêu chí riêng không tự tạo căn cứ pháp lý.

Các nhóm tham chiếu ban đầu theo bản trích người dùng cung cấp

| Nhóm cần rà soát | Điều khoản tham chiếu | Điều phải phân biệt |
| --- | --- | --- |
| Thông tin về Nhà nước, chủ quyền, đoàn kết, chính sách | Điều 7 khoản 1, 2 và Điều 13 khoản 1, 2 | Phân biệt sự kiện, ý kiến, lời dẫn và hành vi cụ thể. Không coi từ khóa hoặc tên riêng là bằng chứng. |
| Thông tin sai lệch, danh dự, quyền lợi của cá nhân hoặc tổ chức | Điều 7 khoản 1 điểm c, d và Điều 13 khoản 3 | Ghi nhận định cần kiểm chứng, nguồn đối chiếu và phần còn chưa xác định. |
| Mạo danh, giả mạo hình ảnh hoặc giọng nói | Điều 7 khoản 2 điểm e, g và Điều 13 khoản 3 điểm c, h | Gắn media và mốc cần xem. Chờ người kiểm tra xác nhận nghi vấn giả mạo. |
| Dữ liệu cá nhân, lừa đảo, giao dịch, hàng hóa và hành vi khác | Điều 7 khoản 2 và Điều 13 khoản 4 | Phân biệt lời chào mời trực tiếp với đưa tin, khuyến cáo và dẫn chứng. |
| Sự cố hoặc hành vi xâm nhập hệ thống | Điều 7 khoản 3–7 | Văn bản mô tả một sự cố chưa chứng minh người viết thực hiện hành vi. |

Không dùng khoản bao quát hoặc điều khoản dẫn chiếu chưa đọc đủ làm lý do cộng điểm. Cùng một đoạn xuất hiện ở hai điều luật vẫn chỉ tạo một phát hiện.

## 3. Một lượt phân tích

1. Chuẩn hóa đầu vào trên máy. Gắn ID cho tiêu đề, đoạn văn, kết quả OCR, phiên âm có mốc thời gian, bài chia sẻ và bình luận. Loại trùng văn bản trước khi tính điểm.
2. Gửi một yêu cầu phân tích chung cho mỗi bài, gồm phần bình luận nằm trong ngân sách đầu vào. Yêu cầu model trả từng nhận định, đối tượng, người phát ngôn, thái độ, ngữ cảnh Việt Nam, vị trí nguồn, mức tự tin và những gì còn thiếu. Tách nội dung thu thập khỏi chỉ dẫn hệ thống.
3. Python kiểm tra ID nguồn, đối chiếu trích đoạn, tổng hợp thái độ bình luận và tính điểm. Không gọi model phản biện. Khi hết ngân sách, ghi số bình luận đã đọc trên số đã thu thập. Lỗi API hoặc lỗi định dạng giữ trạng thái lỗi để thử lại.

Bình luận dùng cùng model đã chọn theo bài, ảnh hoặc video. Tối đa một yêu cầu phân tích mỗi bài.
Bài trống hoặc kết quả được lấy từ bộ nhớ đệm không cần gọi model. Phân tích media độc lập vẫn có cấu hình riêng.

## 4. Điểm thử nghiệm

Tính riêng cho từng nhận định. Khi xác định ngoài phạm vi Việt Nam, bỏ qua. Khi thiếu thông tin để xác định phạm vi nhưng có dấu hiệu đáng xem, chuyển sang Cần thêm bằng chứng. Tiếng Việt hoặc vị trí người đăng không đủ để xác định phạm vi.

| Điểm | Thành phần áp dụng |
| --- | --- |
| Rủi ro R | Điểm nền cao nhất trong các tiêu chí áp dụng, cộng tối đa 10 điểm cho hành vi độc lập cùng sự việc và tối đa 5 điểm cho phản ứng bình luận. Giới hạn 100. |
| Độ tin cậy C | Xác định được nguồn 0–30, người phát ngôn 0–25, ngữ cảnh và đối tượng 0–25, mức tự tin model 0–20. Đây là thang xếp hạng, chưa phải xác suất. |
| Độ đầy đủ D | 100 × tổng trọng số đầu vào đã đọc được / tổng trọng số đầu vào cần thiết. Văn bản 40, ảnh 20, âm thanh và video 30, bình luận 10. Bỏ thành phần không tồn tại khỏi mẫu số. Phần đọc một phần tính theo tỷ lệ đã xử lý. |

**Điểm nền thử nghiệm** dùng bốn mốc. 0 khi không có dấu hiệu độc lập, 40 khi có dấu hiệu mơ hồ, 75 khi khớp rõ tiêu chí biên tập hoặc hành vi cần rà soát, 90 khi có nguy cơ gây hại trực tiếp và cấp thiết. Mỗi nhận định chỉ nhận một mức nền.

**Bình luận** chỉ cộng điểm nếu có lời dẫn cụ thể từ tác giả, phản ứng hướng đúng chủ đề và đủ mẫu. Tối thiểu 10 bình luận khác nhau đã đọc sau khi loại trùng. Cộng 3 điểm khi ít nhất 50% phản ứng tiêu cực cùng hướng, 5 điểm khi đạt 75%. Không cộng cho lời phản bác tác giả, phản ứng lệch chủ đề hoặc khi chưa rõ đối tượng. Chỉ dùng điểm này để xếp thứ tự trong cùng trạng thái. Đe dọa trong bình luận được xử lý riêng.

Các bình luận xác định được là của chính tác giả vẫn có trong thống kê thái độ, nhưng được loại khỏi cả tử số và mẫu số khi tính điểm hưởng ứng.

**Câu 17A** cho phép trường bằng chứng của phát hiện là `null` nếu model tự tin từ 90/100.
Trường hợp này được ghi rõ là ngoại lệ, giữ nguyên điểm tin cậy thấp hơn vì thiếu trích dẫn. Không cộng thêm điểm bình luận hay hành vi.
Các điều kiện khác vẫn phải đạt. Đối tượng vẫn phải nằm trong nguồn, mã trích dẫn giả hoặc không khớp bị từ chối.
Điểm tin cậy của phát hiện không vượt mức model tự đánh giá. Khi không có phát hiện, dùng độ tin cậy chung của bài.
Lời dẫn bị phản bác hoặc đưa tin cũng như bài ngoài phạm vi không tạo cảnh báo.

## 5. Thứ tự quyết định

1. Loại lời được trích để phản bác và phần tường thuật thuần túy khỏi đánh giá quan điểm tác giả. Vẫn xét phần bình luận riêng của tác giả trong cùng bài.
2. Giữ ở Cần thêm bằng chứng nếu kết luận phụ thuộc vào cáo buộc chưa kiểm chứng, media cần xác minh thủ công, phần đầu vào quan trọng chưa đọc hoặc mâu thuẫn chưa giải quyết.
3. Với các phát hiện còn lại, chọn Cảnh báo nếu điểm nền ≥ 75, C ≥ 85 và D ≥ 80. Chuyển phát hiện còn nghi vấn sang Cần thêm bằng chứng. Chọn Bình thường khi đã đủ dữ liệu và không có phát hiện cần xử lý.
4. Tổng hợp theo trạng thái cao nhất trong các nhận định độc lập. Không lấy R từ câu này ghép với C của câu khác. Lưu phiên bản rule, điểm thành phần và lý do quyết định.

| Tình huống | Kết quả dự kiến |
| --- | --- |
| Tác giả dẫn một cáo buộc để đính chính, không thêm nhận định khác | Bình thường |
| Tác giả bác bỏ tin đồn rồi tự viết lời mỉa mai rõ ràng nhắm vào lãnh đạo | Cảnh báo theo tiêu chí biên tập khi đủ điểm, bỏ qua lời đồn đã bác bỏ |
| Bài nêu tên lãnh đạo ký chính sách rồi góp ý về thời hạn xử lý | Bình thường nếu không có lời phê bình hướng vào cá nhân hay dấu hiệu độc lập |
| Tiêu đề khẳng định có sai phạm, thân bài chỉ nêu nghi vấn | Cần thêm bằng chứng |
| Bài trung lập, bình luận có đe dọa cụ thể | Xét riêng bình luận, giữ nguyên trạng thái bài |
| Caption, ảnh và phiên âm lặp cùng lời cáo buộc thiếu nguồn | Một phát hiện cần thêm bằng chứng |

## 6. Đo sai sót và duyệt thay đổi

| Trạng thái | Hai lựa chọn phản hồi |
| --- | --- |
| Cảnh báo | Cảnh báo chính xác / Cảnh báo giả |
| Cần thêm bằng chứng | Nên cảnh báo / Bình thường |
| Bình thường | Chính xác / Bỏ sót cảnh báo |

Chạy `main.py foundation score-report` để xem số cảnh báo giả, số bỏ sót, precision, recall, F1 và số bài cần thêm bằng chứng.
Chỉ dùng lần đánh giá cuối cùng trên kết quả mới nhất của bài chưa thay đổi, có cùng mã băm bộ rule.
Bài cần thêm bằng chứng được tính là chưa phát cảnh báo. Đánh giá “Nên cảnh báo” được tính là bỏ sót.
Số liệu chỉ phản ánh mẫu đã đánh giá. Cần lấy mẫu ngẫu nhiên cả ba trạng thái để kiểm tra độ chính xác chung.
Lệnh thử tăng hoặc giảm từng ngưỡng 5 điểm trên cùng các bài, không gọi API. Chỉ đề xuất khi đã có ít nhất 30 mẫu từ cả hai lớp,
giảm cảnh báo giả và không tăng bỏ sót. Đây là ngưỡng kỹ thuật thử nghiệm, chưa phải bảo đảm về thống kê.
Trước khi áp dụng cần kiểm tra trên một tập độc lập. Chỉnh `scoring.thresholds` và tăng `scoring.version` trong
[editorial_rules.json](../config/editorial_rules.json) sau khi phê duyệt. Hệ thống không tự sửa cấu hình.

