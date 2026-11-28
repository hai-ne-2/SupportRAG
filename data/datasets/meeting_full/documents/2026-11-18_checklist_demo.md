# Cuộc họp 28 — Rà soát điều kiện trình diễn

**Ngày họp:** 18/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Vòng kiểm thử ngày 17/11 đã kết thúc; nhóm cần thống nhất danh sách còn mở trước buổi trình diễn nội bộ. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về điều kiện nghiệm thu luồng mua, em thấy: đặt đơn đồng thời, retry cùng key, giá đổi và phiên hết hạn đã đạt trên bộ dữ liệu giả. Em đề nghị ghi checklist với kết quả và phiên bản build, giữ riêng ca chưa được thử. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Không thể suy ra hoạt động production từ một buổi test staging. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ kiểm tra lại lỗi phân quyền và logout hai tab sau bản build mới. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em giữ bản sao cấu hình staging để chạy lại chính xác. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần điều kiện nghiệm thu luồng mua như sau: Nhóm nhận checklist QA cho demo nội bộ; không gọi đó là chứng nhận production. An nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

Nam: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về kế hoạch triển khai bản demo, em thấy: image backend, frontend và migration đã có mốc, đường quay lại PgBouncer còn sẵn. Em đề nghị đóng băng phiên bản build demo và chỉ cho phép sửa lỗi có bằng chứng. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Lan: Đổi đồng thời image và dữ liệu giả sát giờ trình diễn sẽ khó truy nguyên. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ chạy smoke test sau mỗi lần restart container. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Huy: Redis phải được ghi rõ là tắt, không tự bật lại khi khởi động. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần kế hoạch triển khai bản demo như sau: Nhóm phê duyệt đóng băng cấu hình staging demo, Nam ghi phiên bản và phương án quay lại. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

Lan: Em đã so bản build mới với đường đang chạy. Về hướng dẫn người xem thử, em thấy: màn hình giỏ, đăng nhập và thanh toán giả lập đã có lời nhắc nhưng chưa có đường giải thích lỗi hết hàng. Em đề nghị soạn hướng dẫn ngắn mô tả dữ liệu giả và cách báo lỗi bằng mã tương quan. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Huy: Người xem có thể hiểu nhầm thanh toán giả là giao dịch thật nếu chỉ đọc trạng thái đơn. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ đọc lại mọi nhãn trước khi gửi hướng dẫn. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Em không đưa thông tin bí mật hoặc đường quản trị vào tài liệu demo. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần hướng dẫn người xem thử như sau: Nhóm giao Lan hoàn thiện hướng dẫn demo synthetic, Minh duyệt trước khi phát cho người xem. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

## Kết luận

- **điều kiện nghiệm thu luồng mua:** Nhóm nhận checklist QA cho demo nội bộ; không gọi đó là chứng nhận production. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **kế hoạch triển khai bản demo:** Nhóm phê duyệt đóng băng cấu hình staging demo, Nam ghi phiên bản và phương án quay lại. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **hướng dẫn người xem thử:** Nhóm giao Lan hoàn thiện hướng dẫn demo synthetic, Minh duyệt trước khi phát cho người xem. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của điều kiện nghiệm thu luồng mua, kế hoạch triển khai bản demo và hướng dẫn người xem thử được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
