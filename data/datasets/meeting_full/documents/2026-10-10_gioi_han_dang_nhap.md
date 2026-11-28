# Cuộc họp 11 — Đề xuất giới hạn đăng nhập

**Ngày họp:** 10/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Luồng cookie qua HTTPS hoạt động ở staging; An muốn xem thêm các lần đăng nhập sai liên tiếp trước khi mở demo rộng hơn. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Em muốn bắt đầu từ điều đã quan sát. Về đăng nhập sai lặp lại, em thấy: nhiều mật khẩu sai cho cùng email giả tạo log dày nhưng chưa có cơ chế giảm tốc. Em đề nghị đề xuất giới hạn số lần thử trong khoảng ngắn kèm thông báo không lộ tài khoản. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Lan: Khóa cứng tài khoản theo email có thể bị người khác lợi dụng để chặn chủ tài khoản. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ thử email tồn tại và không tồn tại, nhiều địa chỉ IP và thời điểm hết hạn. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: Em cần phân biệt tải đăng nhập bất thường với lỗi kết nối PostgreSQL. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần đăng nhập sai lặp lại như sau: Nhóm mới ghi nhận đề xuất rate limiting cho đăng nhập; chưa phê duyệt ngưỡng hay triển khai. An nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

Huy: Điểm này xuất hiện khi em xem lại luồng demo. Về phản hồi lỗi xác thực, em thấy: backend hiện trả cùng thông điệp cho email không tồn tại và mật khẩu sai. Em đề nghị phác thảo mã lỗi giới hạn và thời điểm được thử lại mà không tiết lộ danh tính tài khoản. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Frontend cần biết mã ổn định nhưng không nên hiển thị chính xác số lần còn lại. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ kiểm tra đổi mật khẩu giả và phiên cũ có bị vô hiệu hóa đúng không. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Cookie HttpOnly phải giữ nguyên, không quay về localStorage để đơn giản hóa xử lý. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần phản hồi lỗi xác thực như sau: Nhóm giao Huy đề xuất contract 429 riêng cho đăng nhập, chờ An duyệt trường hợp ngoại lệ. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

Lan: Em thấy ghi chú trước còn thiếu một trạng thái. Về màn hình đăng nhập khi bị giới hạn, em thấy: thông báo hiện nay chỉ là lỗi chung nên người dùng có thể bấm liên tục. Em đề nghị thiết kế thông báo chờ thử lại với hỗ trợ bàn phím và trình đọc màn hình. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Huy: Đồng hồ đếm ngược phía client không được xem là bằng chứng server đã mở khóa. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ kiểm tra khi reload trang và khi hai tab cùng đăng nhập sai. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Nam: Em theo dõi thời gian server, tránh lệch đồng hồ browser làm thông báo sai. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần màn hình đăng nhập khi bị giới hạn như sau: Nhóm cho Lan chuẩn bị UI cho lỗi giới hạn, chưa bật tính năng khi backend chưa có contract. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

## Kết luận

- **đăng nhập sai lặp lại:** Nhóm mới ghi nhận đề xuất rate limiting cho đăng nhập; chưa phê duyệt ngưỡng hay triển khai. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **phản hồi lỗi xác thực:** Nhóm giao Huy đề xuất contract 429 riêng cho đăng nhập, chờ An duyệt trường hợp ngoại lệ. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **màn hình đăng nhập khi bị giới hạn:** Nhóm cho Lan chuẩn bị UI cho lỗi giới hạn, chưa bật tính năng khi backend chưa có contract. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của đăng nhập sai lặp lại, phản hồi lỗi xác thực và màn hình đăng nhập khi bị giới hạn được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
