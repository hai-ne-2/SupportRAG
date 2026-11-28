# Cuộc họp 9 — Chốt contract đặt đơn an toàn

**Ngày họp:** 04/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Tài liệu contract nháp đã được Huy và An đối chiếu trên dữ liệu giả; hôm nay nhóm quyết định có đưa idempotency key vào endpoint hay không. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Em thấy ghi chú trước còn thiếu một trạng thái. Về idempotency key của đặt đơn, em thấy: cùng key và cùng payload trả về cùng mã đơn trong thử nghiệm, còn payload khác nhận lỗi xung đột. Em đề nghị chấp thuận client tạo key một lần cho một ý định đặt đơn rồi gửi cùng request khi retry. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Lan: Nếu key bị tái dùng vô hạn thì dữ liệu lưu dấu tăng và ý định mới khó phân biệt. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ kiểm tra retry sau timeout, thao tác hai tab và thay đổi giỏ trước khi gửi lại. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Nam: Em theo dõi dung lượng bảng lưu key và thời gian dọn bản ghi hết hạn. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần idempotency key của đặt đơn như sau: Nhóm phê duyệt idempotency key cho endpoint đặt đơn ở staging; Huy triển khai contract đã kiểm thử. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

An: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về giới hạn của kiểm thử đơn lặp, em thấy: bộ ca hiện chỉ bao phủ một kiểu timeout và hai request gần nhau. Em đề nghị mở rộng kiểm thử nhiều worker cùng lúc và khởi động lại backend giữa hai lần gửi. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Không được suy từ một ca đạt rằng mọi sự cố mạng đều an toàn. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ đối chiếu số dòng hàng, tồn kho và tổng tiền sau mỗi đường retry. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em cần giữ đồng hồ log thống nhất giữa container backend và PostgreSQL. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần giới hạn của kiểm thử đơn lặp như sau: Nhóm yêu cầu bộ ca cạnh tranh và restart trước khi đóng lỗi đơn trùng. An nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

Lan: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về phục hồi trạng thái giỏ hàng, em thấy: sau timeout, frontend chưa biết nên hiển thị đơn đã tạo hay cho người dùng thử lại. Em đề nghị giữ key trong phiên thao tác và tra trạng thái đơn trước khi tạo ý định mới. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Huy: Nếu trang được tải lại, thông điệp không thể chỉ nói lỗi chung chung. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ kiểm tra điện thoại mạng yếu và giỏ hàng đổi số lượng sau retry. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Nam: Key không được ghi vào URL công khai hoặc log trình duyệt có thông tin phiên. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần phục hồi trạng thái giỏ hàng như sau: Nhóm giao Lan cập nhật trạng thái xác nhận đơn theo contract mới, không tự tạo key khác khi retry. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

## Kết luận

- **idempotency key của đặt đơn:** Nhóm phê duyệt idempotency key cho endpoint đặt đơn ở staging; Huy triển khai contract đã kiểm thử. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **giới hạn của kiểm thử đơn lặp:** Nhóm yêu cầu bộ ca cạnh tranh và restart trước khi đóng lỗi đơn trùng. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **phục hồi trạng thái giỏ hàng:** Nhóm giao Lan cập nhật trạng thái xác nhận đơn theo contract mới, không tự tạo key khác khi retry. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của idempotency key của đặt đơn, giới hạn của kiểm thử đơn lặp và phục hồi trạng thái giỏ hàng được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
