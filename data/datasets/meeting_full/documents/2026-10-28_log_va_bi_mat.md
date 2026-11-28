# Cuộc họp 17 — Đối chiếu log và bí mật staging

**Ngày họp:** 28/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Lỗi cursor đã được sửa trong bản thử; nhóm rà soát log và cách cấp bí mật trước vòng demo có nhiều người xem. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Nam: Em thấy ghi chú trước còn thiếu một trạng thái. Về quyền truy cập cấu hình staging, em thấy: file mẫu trong repository chỉ có giá trị giả nhưng quyền đọc biến môi trường trên staging chưa được rà lần cuối. Em đề nghị lập danh sách ai được xem bí mật và diễn tập thay key của môi trường giả. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Lan: Đổi key giữa ca test sẽ làm kết quả đăng nhập sai khó phân biệt với hồi quy code. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ kiểm tra bản build cũ không còn đọc key đã thu hồi. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Huy: Không in key vào log và giữ lịch sử thay đổi chỉ ở mức thời điểm, người thực hiện. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần quyền truy cập cấu hình staging như sau: Nhóm duyệt diễn tập xoay bí mật staging bằng giá trị giả, Nam chịu trách nhiệm ghi biên bản. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

Huy: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về mã theo dõi lỗi API, em thấy: một lỗi đặt đơn hiện qua hai lớp trả về cùng thông điệp chung nên khó ghép log frontend với backend. Em đề nghị trả mã tương quan ngắn không chứa email, token hoặc nội dung giỏ. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Mã tham chiếu không được xem là cách che lỗi khỏi người dùng. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ thử truy lại ca hết hàng và ca timeout bằng cùng một mã. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em cấu hình log giữ mã tương quan qua proxy và backend. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần mã theo dõi lỗi API như sau: Nhóm phê duyệt mã tương quan cho lỗi API, Huy triển khai và Lan hiển thị khi cần hỗ trợ. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

Lan: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về ảnh sản phẩm giả, em thấy: một số ảnh placeholder tải từ đường dẫn không ổn định và làm trang trông như bị lỗi dữ liệu. Em đề nghị đóng gói ảnh demo tĩnh và chỉ hiển thị fallback khi ảnh thiếu. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Huy: Ảnh tĩnh không sửa được truy vấn catalog hoặc lỗi phân trang. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ kiểm tra alt text và trạng thái ảnh chậm trên màn hình nhỏ. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Nam: Em đo kích thước tài nguyên tĩnh để không đẩy ảnh quá lớn vào image. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần ảnh sản phẩm giả như sau: Nhóm duyệt đóng gói ảnh giả ổn định cho demo, Lan thực hiện cùng kiểm tra accessibility. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

## Kết luận

- **quyền truy cập cấu hình staging:** Nhóm duyệt diễn tập xoay bí mật staging bằng giá trị giả, Nam chịu trách nhiệm ghi biên bản. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **mã theo dõi lỗi API:** Nhóm phê duyệt mã tương quan cho lỗi API, Huy triển khai và Lan hiển thị khi cần hỗ trợ. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **ảnh sản phẩm giả:** Nhóm duyệt đóng gói ảnh giả ổn định cho demo, Lan thực hiện cùng kiểm tra accessibility. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của quyền truy cập cấu hình staging, mã theo dõi lỗi API và ảnh sản phẩm giả được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
