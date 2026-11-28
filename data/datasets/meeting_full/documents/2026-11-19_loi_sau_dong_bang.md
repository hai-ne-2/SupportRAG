# Cuộc họp 29 — Sửa lỗi đặt đơn trong bản đóng băng

**Ngày họp:** 19/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Bản build demo đã đóng băng, nhưng một ca smoke sau restart phát hiện thông báo đặt đơn không khớp trạng thái server. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về thông báo sau restart backend, em thấy: khi backend vừa khởi động lại, đường tra đơn trả chậm và UI có lúc hiện nút tạo đơn mới. Em đề nghị mở lỗi mức ưu tiên cao và tạm dừng phát bản demo ra ngoài nhóm. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Lan: Idempotency vẫn ngăn đơn trùng nhưng lời nhắc sai có thể khiến người dùng lặp thao tác. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ thử cùng key sau restart và xác nhận đúng mã đơn trên hai tab. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Nam: Em lưu thời điểm restart và log request ID để Huy điều tra. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần thông báo sau restart backend như sau: Nhóm tạm hoãn phát bản demo cho tới khi lỗi thông báo sau restart được sửa và kiểm tra lại. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

Lan: Em mang theo kết quả của lần thử gần nhất. Về trạng thái nút kiểm tra đơn, em thấy: component đang coi timeout tra trạng thái là tín hiệu có thể tạo ý định đặt đơn mới. Em đề nghị giữ nút tra lại thay vì đổi sang nút đặt đơn khi chưa nhận trạng thái cuối. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Huy: Lời nhắc phải phân biệt không tìm được đơn với chưa nhận được response. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ kiểm tra màn hình điện thoại và thao tác bàn phím sau lần tra lại. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Nam: Em giữ cùng build backend khi Lan sửa UI để so đúng nguyên nhân. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần trạng thái nút kiểm tra đơn như sau: Nhóm cho phép sửa lỗi giao diện trong bản đóng băng, Lan chịu trách nhiệm và An xác nhận. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

Huy: Em muốn bắt đầu từ điều đã quan sát. Về contract tra đơn sau restart, em thấy: backend trả cùng kết quả theo idempotency key nhưng phản hồi đầu sau restart chậm hơn bình thường. Em đề nghị ghi mã trạng thái chờ ổn định để frontend không suy diễn thất bại. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Lan: Tăng timeout một cách tùy tiện có thể kéo dài trải nghiệm lỗi. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ lặp ca ngay sau restart và sau khi dịch vụ ổn định. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: Em kiểm tra healthcheck trước khi mở request cho người xem thử. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần contract tra đơn sau restart như sau: Nhóm giao Huy bổ sung mã trạng thái chờ và giữ nguyên ngữ nghĩa idempotency đã duyệt. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

## Kết luận

- **thông báo sau restart backend:** Nhóm tạm hoãn phát bản demo cho tới khi lỗi thông báo sau restart được sửa và kiểm tra lại. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **trạng thái nút kiểm tra đơn:** Nhóm cho phép sửa lỗi giao diện trong bản đóng băng, Lan chịu trách nhiệm và An xác nhận. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **contract tra đơn sau restart:** Nhóm giao Huy bổ sung mã trạng thái chờ và giữ nguyên ngữ nghĩa idempotency đã duyệt. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của thông báo sau restart backend, trạng thái nút kiểm tra đơn và contract tra đơn sau restart được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
