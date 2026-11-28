# Cuộc họp 19 — Hoãn vai trò quản trị

**Ngày họp:** 03/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Đề xuất vai trò admin ngày 31/10 đã được rà cùng các ca quyền; nhóm cần chốt phạm vi cho bản demo cuối. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Minh: Em muốn bắt đầu từ điều đã quan sát. Về vai trò admin, em thấy: bản demo chỉ trình diễn luồng người mua và dữ liệu sản phẩm được chuẩn bị trước. Em đề nghị hoãn giao diện và API quản trị mới đến khi có nhu cầu sử dụng rõ ràng. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Huy: Từ chối giao diện mới không có nghĩa được bỏ kiểm tra quyền ở endpoint đang tồn tại. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ thử tài khoản thường không thể sửa giá hoặc ẩn sản phẩm. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: Em không tạo tài khoản quản trị thật trên staging synthetic. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần vai trò admin như sau: Nhóm chính thức hoãn phát triển vai trò admin; chốt bản demo chỉ có luồng người mua. Mình nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

An: Điểm này xuất hiện khi em xem lại luồng demo. Về rào quyền cập nhật giá, em thấy: backend đã từ chối tài khoản thường nhưng một endpoint cũ vẫn trả mã lỗi không nhất quán. Em đề nghị đưa ca phân quyền vào bộ regression và thống nhất mã phản hồi. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Một đường bị quên có thể cho phép thay dữ liệu giả ngoài ý muốn. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ thử mọi phương thức sửa, ẩn và cập nhật tồn kho với cookie người mua. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em xem cảnh báo truy cập bị từ chối nhưng không diễn giải đó là tấn công thật. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần rào quyền cập nhật giá như sau: Nhóm giao Huy đồng nhất lỗi quyền và An giữ ca kiểm thử phân quyền cho các lần build. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

Nam: Em thấy ghi chú trước còn thiếu một trạng thái. Về nhật ký thay đổi staging, em thấy: migration, index và cấu hình PgBouncer đã có phiên bản riêng nhưng ghi chú phát hành chưa nối chúng theo ngày. Em đề nghị lập bảng mốc build, migration và khả năng quay lại cho buổi demo. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Lan: Nếu chỉ ghi tên image thì không biết database đang ở schema nào. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ đối chiếu snapshot cấu hình với kết quả restore gần nhất. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Huy: Bí mật môi trường không được xuất hiện trong bảng mốc này. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần nhật ký thay đổi staging như sau: Nhóm duyệt bảng mốc triển khai không chứa secrets, Nam cập nhật trước mọi lần thử staging. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

## Kết luận

- **vai trò admin:** Nhóm chính thức hoãn phát triển vai trò admin; chốt bản demo chỉ có luồng người mua. Người theo dõi: Minh; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **rào quyền cập nhật giá:** Nhóm giao Huy đồng nhất lỗi quyền và An giữ ca kiểm thử phân quyền cho các lần build. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **nhật ký thay đổi staging:** Nhóm duyệt bảng mốc triển khai không chứa secrets, Nam cập nhật trước mọi lần thử staging. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của vai trò admin, rào quyền cập nhật giá và nhật ký thay đổi staging được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
