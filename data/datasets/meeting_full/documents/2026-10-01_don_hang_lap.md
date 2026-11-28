# Cuộc họp 8 — Theo dõi request đặt đơn lặp

**Ngày họp:** 01/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Chỉ mục vừa được duyệt cho staging; nhóm chuyển sang quan sát hành vi đặt đơn khi mạng chập chờn và người dùng nhấn nút nhiều lần. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Em mang theo kết quả của lần thử gần nhất. Về request đặt đơn trùng, em thấy: hai lần nhấn liên tiếp trên kết nối chậm có thể tạo hai yêu cầu có cùng giỏ hàng dù tồn kho vẫn hợp lệ. Em đề nghị thử một mã yêu cầu ổn định để backend nhận ra lần gửi lặp. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Lan: Chặn nút ở giao diện không đủ nếu trình duyệt tự gửi lại sau timeout. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ đo số đơn thực, tổng tiền và tồn kho sau hai request giống nhau. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Nam: Huy cần log mã yêu cầu mà không ghi thông tin cá nhân vào trace. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần request đặt đơn trùng như sau: Nhóm ghi nhận idempotency key là đề xuất, chưa phê duyệt contract cho endpoint đặt đơn. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

Huy: Em muốn bắt đầu từ điều đã quan sát. Về phân biệt timeout và thất bại giao dịch, em thấy: request có thể thành công trong database nhưng response bị mất trước khi tới trình duyệt. Em đề nghị phân tích cách trả cùng kết quả cho lần gửi lại với cùng key và cùng payload. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Lan: Cùng key nhưng giỏ hàng khác phải là lỗi rõ ràng, không âm thầm dùng đơn trước. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ gửi lại sau timeout và đổi số lượng trong lần thứ hai để kiểm tra xung đột. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: PgBouncer vẫn chỉ quản lý kết nối, không quyết định tính duy nhất của đơn hàng. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần phân biệt timeout và thất bại giao dịch như sau: Nhóm giao Huy viết contract nháp cho idempotency, chờ An phản biện trước khi duyệt. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

Lan: Điểm này xuất hiện khi em xem lại luồng demo. Về trạng thái nút đặt đơn, em thấy: giao diện hiện mở lại nút ngay khi timeout dù server có thể đang hoàn tất đơn. Em đề nghị hiển thị trạng thái đang xác nhận và đường tra lại đơn bằng mã yêu cầu. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Huy: Khóa nút mãi sẽ làm người dùng không biết phải làm gì khi mạng gián đoạn. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ kiểm tra tải lại trang và chuyển tab ngay sau khi nhấn đặt đơn. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em cần giữ log tương ứng giữa frontend và backend để điều tra ca trùng. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần trạng thái nút đặt đơn như sau: Nhóm cho Lan thử trạng thái đang xác nhận, chưa coi việc khóa nút là bảo đảm chống đơn lặp. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

## Kết luận

- **request đặt đơn trùng:** Nhóm ghi nhận idempotency key là đề xuất, chưa phê duyệt contract cho endpoint đặt đơn. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **phân biệt timeout và thất bại giao dịch:** Nhóm giao Huy viết contract nháp cho idempotency, chờ An phản biện trước khi duyệt. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **trạng thái nút đặt đơn:** Nhóm cho Lan thử trạng thái đang xác nhận, chưa coi việc khóa nút là bảo đảm chống đơn lặp. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của request đặt đơn trùng, phân biệt timeout và thất bại giao dịch và trạng thái nút đặt đơn được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
