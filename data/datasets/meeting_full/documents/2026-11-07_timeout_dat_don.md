# Cuộc họp 21 — Xử lý timeout và retry đặt đơn

**Ngày họp:** 07/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Idempotency đã chạy trên staging; nhóm thử mạng chậm để biết người dùng nhìn thấy gì khi backend xử lý lâu. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về retry sau timeout đặt đơn, em thấy: lượt thử cho thấy đơn được ghi nhưng response tới client muộn, và cùng key trả lại đơn cũ. Em đề nghị giữ quy tắc tra trạng thái trước khi gửi một ý định mới. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Lan: Timeout phía client không được đồng nghĩa với giao dịch thất bại. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ kiểm tra reload tab và gửi lại cùng key với payload không đổi. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Nam: Em tách timeout gateway khỏi thời gian giao dịch database trong log. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần retry sau timeout đặt đơn như sau: Nhóm giữ idempotency hiện tại và giao An bổ sung ca timeout vào regression test. An nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

Huy: Em mang theo kết quả của lần thử gần nhất. Về thời gian chờ endpoint tạo đơn, em thấy: đường ghi dòng hàng có lúc kéo dài khi môi trường chạy nhiều ca test cùng lúc. Em đề nghị ghi thời gian theo bước và tối ưu truy vấn khi có bằng chứng ổn định. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Lan: Tăng timeout vô hạn sẽ che việc session bị giữ lâu. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ so thời gian tạo đơn với hàng chờ PgBouncer và số dòng đơn. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Nam: Em đặt cảnh báo khi thời gian giao dịch vượt ngưỡng đã đo. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần thời gian chờ endpoint tạo đơn như sau: Nhóm chưa đổi timeout backend; Huy cần thêm dữ liệu theo bước trước khi đề nghị điều chỉnh. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

Lan: Em muốn bắt đầu từ điều đã quan sát. Về thông điệp sau khi mất mạng, em thấy: người dùng hiện chỉ thấy spinner khi trả lời chậm và không biết đơn đã tồn tại. Em đề nghị hiện nút kiểm tra trạng thái đơn với mô tả rõ không tạo đơn thứ hai. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Huy: Lời nhắc phải có đường thoát khi key hết hiệu lực. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ kiểm tra focus và nút quay lại trên điện thoại sau lần tra trạng thái. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: Em giữ mã tương quan để hỗ trợ khi người dùng báo không thấy đơn. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần thông điệp sau khi mất mạng như sau: Nhóm phê duyệt nút tra trạng thái và lời nhắc timeout, Lan hoàn thiện giao diện. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

## Kết luận

- **retry sau timeout đặt đơn:** Nhóm giữ idempotency hiện tại và giao An bổ sung ca timeout vào regression test. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **thời gian chờ endpoint tạo đơn:** Nhóm chưa đổi timeout backend; Huy cần thêm dữ liệu theo bước trước khi đề nghị điều chỉnh. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **thông điệp sau khi mất mạng:** Nhóm phê duyệt nút tra trạng thái và lời nhắc timeout, Lan hoàn thiện giao diện. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của retry sau timeout đặt đơn, thời gian chờ endpoint tạo đơn và thông điệp sau khi mất mạng được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
