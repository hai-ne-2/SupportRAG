# Cuộc họp 20 — Giữ phạm vi thanh toán giả lập

**Ngày họp:** 05/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Một số người xem thử đề nghị mã giảm giá; nhóm rà xem yêu cầu đó có thuộc luồng demo đã định hay không. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Lan: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về mã giảm giá trong giỏ, em thấy: mock giao diện có chỗ nhập mã nhưng backend chưa có quy tắc áp dụng hay thứ tự giảm giá. Em đề nghị giữ ô nhập khỏi bản demo cho tới khi có yêu cầu nghiệp vụ được viết rõ. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Huy: Một ô đẹp nhưng không hoạt động làm người dùng tưởng tổng tiền đã được giảm. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ kiểm tra tổng tiền vẫn do server tính và không đọc con số sửa ở client. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em không thêm biến cấu hình khuyến mãi chưa có luật nghiệp vụ. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần mã giảm giá trong giỏ như sau: Nhóm từ chối thêm mã giảm giá vào bản demo này; Lan bỏ ô nhập khỏi màn hình giỏ. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

Huy: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về giá của đơn giả lập, em thấy: giá sản phẩm có thể thay trong khi người dùng giữ giỏ mở rất lâu. Em đề nghị trả lỗi giá thay đổi với chi tiết để người dùng xác nhận lại trước đặt đơn. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Lan: Tự lấy giá mới mà không hỏi sẽ làm tổng tiền khác kỳ vọng. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ thử cập nhật giá giữa hai bước và đảm bảo idempotency key không che lỗi. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Nam: Em giữ thời gian log để so mốc thay giá với mốc đặt đơn. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần giá của đơn giả lập như sau: Nhóm phê duyệt yêu cầu xác nhận lại khi giá đổi trước đặt đơn, Huy cập nhật contract. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

An: Em đã so bản build mới với đường đang chạy. Về ca kiểm thử thanh toán giả lập, em thấy: trạng thái thanh toán chỉ là mô phỏng nhưng một nhãn trên UI trông như đã thu tiền thật. Em đề nghị đổi lời nhắc rõ đây là giao dịch thử và không có cổng thanh toán. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Lan: Test chức năng không đủ nếu người xem hiểu sai trạng thái đơn. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ kiểm tra cả màn hình xác nhận, lịch sử đơn và email giả trong môi trường thử. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Em không cấu hình webhook thanh toán hay bí mật bên thứ ba. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần ca kiểm thử thanh toán giả lập như sau: Nhóm yêu cầu hiển thị rõ thanh toán giả lập ở mọi màn hình liên quan, An xác nhận lời nhắc. An nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

## Kết luận

- **mã giảm giá trong giỏ:** Nhóm từ chối thêm mã giảm giá vào bản demo này; Lan bỏ ô nhập khỏi màn hình giỏ. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **giá của đơn giả lập:** Nhóm phê duyệt yêu cầu xác nhận lại khi giá đổi trước đặt đơn, Huy cập nhật contract. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **ca kiểm thử thanh toán giả lập:** Nhóm yêu cầu hiển thị rõ thanh toán giả lập ở mọi màn hình liên quan, An xác nhận lời nhắc. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của mã giảm giá trong giỏ, giá của đơn giả lập và ca kiểm thử thanh toán giả lập được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
