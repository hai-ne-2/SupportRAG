# Cuộc họp 12 — Phê duyệt giới hạn đăng nhập

**Ngày họp:** 13/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: An và Huy đã thử nhiều đường đăng nhập sai bằng tài khoản synthetic; hôm nay nhóm chốt ngưỡng thử cho staging. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về rate limiting đăng nhập, em thấy: bản thử theo địa chỉ IP và tài khoản giảm lặp request mà không lộ email tồn tại. Em đề nghị áp dụng giới hạn tạm trên staging với phản hồi 429 và thời gian thử lại. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Mạng dùng chung nhiều người có thể bị ảnh hưởng nếu chỉ nhìn địa chỉ IP. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ kiểm tra tài khoản đúng sau khi hết khoảng chờ và trường hợp hai người cùng IP. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em đo log và giữ khả năng tắt chính sách nếu chặn nhầm demo. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần rate limiting đăng nhập như sau: Nhóm phê duyệt rate limiting cho đăng nhập trên staging với ngưỡng thử đã kiểm chứng; Huy triển khai. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

An: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về đường mở khóa sau giới hạn, em thấy: trong bản thử, thời điểm hết khoảng chờ hoạt động nhưng chưa kiểm tra restart worker. Em đề nghị lưu ca restart và ca request đồng thời vào regression test. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Lan: Một response 429 đúng không đảm bảo người dùng hợp lệ đăng nhập lại được. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ đo cả mã phản hồi và khả năng tạo phiên cookie sau thời gian chờ. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Nam: Em đồng bộ thời gian container để log không mâu thuẫn khi điều tra. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần đường mở khóa sau giới hạn như sau: Nhóm chưa đóng kiểm thử rate limiting cho đến khi ca restart và mở khóa đạt. An nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

Lan: Em đã so bản build mới với đường đang chạy. Về thông báo lỗi đăng nhập, em thấy: bản giao diện nháp đọc mã 429 và hiện hướng dẫn chờ thay vì gợi ý mật khẩu sai. Em đề nghị nối UI với contract đã chốt và bỏ đồng hồ đếm ngược khi backend không trả hạn chính xác. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Huy: Người dùng cần biết đây là giới hạn tạm, không phải tài khoản bị khóa vĩnh viễn. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ kiểm tra trình đọc màn hình đọc đúng thông báo và trạng thái focus. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Không ghi email giả trong log lỗi giao diện gửi lên staging. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần thông báo lỗi đăng nhập như sau: Nhóm duyệt tích hợp thông báo 429, Lan hoàn thiện và An kiểm tra khả năng truy cập. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

## Kết luận

- **rate limiting đăng nhập:** Nhóm phê duyệt rate limiting cho đăng nhập trên staging với ngưỡng thử đã kiểm chứng; Huy triển khai. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **đường mở khóa sau giới hạn:** Nhóm chưa đóng kiểm thử rate limiting cho đến khi ca restart và mở khóa đạt. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **thông báo lỗi đăng nhập:** Nhóm duyệt tích hợp thông báo 429, Lan hoàn thiện và An kiểm tra khả năng truy cập. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của rate limiting đăng nhập, đường mở khóa sau giới hạn và thông báo lỗi đăng nhập được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
