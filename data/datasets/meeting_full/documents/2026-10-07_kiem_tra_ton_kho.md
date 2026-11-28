# Cuộc họp 10 — Điều tra tồn kho và lỗi giao diện

**Ngày họp:** 07/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Idempotency key đã được phê duyệt nhưng còn kiểm thử restart; chỉ mục sản phẩm đang chạy trên staging với dữ liệu giả. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Em đã so bản build mới với đường đang chạy. Về tồn kho khi đặt đồng thời, em thấy: ca hai người mua món cuối đạt, nhưng ca cập nhật số lượng giỏ ngay trước xác nhận trả lỗi khó hiểu. Em đề nghị thêm test kiểm tra server tính lại giá và tồn kho sau khi client thay đổi giỏ. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Lan: Thông báo hết hàng và giá thay đổi phải khác nhau để người dùng biết cách xử lý. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ lặp ca trên hai tab với cookie phiên đã thay localStorage. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Em cần giữ trace không chứa nội dung giỏ và tài khoản chi tiết. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần tồn kho khi đặt đồng thời như sau: Nhóm yêu cầu tách mã lỗi hết hàng và giá thay đổi; chưa đổi quy tắc giữ hàng. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

Lan: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về thông báo đặt đơn sau timeout, em thấy: giao diện đã giữ cùng idempotency key nhưng spinner kéo dài khi đường tra trạng thái đơn chậm. Em đề nghị thêm trạng thái có thể thử kiểm tra lại thay vì tự gửi đơn mới. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Huy: Nút thử lại cần nói rõ nó tra cứu, không thực hiện giao dịch lần nữa. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ xác nhận lời nhắc trên màn hình nhỏ và khi mất kết nối giữa hai lần tra. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Nam: Backend phải trả mã trạng thái ổn định để người dùng không thấy đơn biến mất. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần thông báo đặt đơn sau timeout như sau: Nhóm duyệt cải thiện lời nhắc và đường tra trạng thái, Lan thực hiện sau khi Huy chốt mã lỗi. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

Nam: Em mang theo kết quả của lần thử gần nhất. Về cảnh báo sau thêm chỉ mục, em thấy: thời gian đọc danh sách giảm trong các ca đã đo nhưng thời gian ghi sản phẩm cần tiếp tục theo dõi. Em đề nghị đặt cảnh báo riêng cho truy vấn đọc và ghi, không gộp với hàng chờ PgBouncer. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Lan: Một dashboard tổng hợp dễ che việc ghi chậm tăng khi chỉ mục phát huy tác dụng. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ đối chiếu log thử tải với trạng thái healthcheck của ba dịch vụ. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Huy: Nam giữ cấu hình quay lại migration nếu ghi vượt ngưỡng kiểm thử. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần cảnh báo sau thêm chỉ mục như sau: Nhóm giữ chỉ mục trên staging và theo dõi chi phí ghi; chưa có lý do bật Redis trở lại. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

## Kết luận

- **tồn kho khi đặt đồng thời:** Nhóm yêu cầu tách mã lỗi hết hàng và giá thay đổi; chưa đổi quy tắc giữ hàng. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **thông báo đặt đơn sau timeout:** Nhóm duyệt cải thiện lời nhắc và đường tra trạng thái, Lan thực hiện sau khi Huy chốt mã lỗi. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **cảnh báo sau thêm chỉ mục:** Nhóm giữ chỉ mục trên staging và theo dõi chi phí ghi; chưa có lý do bật Redis trở lại. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của tồn kho khi đặt đồng thời, thông báo đặt đơn sau timeout và cảnh báo sau thêm chỉ mục được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
