# Cuộc họp 23 — Phát hiện dữ liệu giá cũ ở cache thử

**Ngày họp:** 11/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Proof of concept Redis có kết quả hit tốt nhưng ca đổi giá của An phát hiện thông tin không đồng bộ. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về giá cũ trong Redis thử nghiệm, em thấy: sau khi Huy đổi giá, một key danh mục còn trả giá trước đó tới lúc TTL kết thúc. Em đề nghị dừng đề xuất đưa Redis lên staging cho đến khi quy tắc vô hiệu hóa được kiểm chứng. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Lan: Cache không thể được coi là thành công chỉ dựa trên thời gian trả kết quả. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ thử đổi giá và ẩn sản phẩm ngay trước và sau một cache hit. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Nam: Em lưu log của môi trường riêng để đối chiếu nhưng không bật dịch vụ ở staging. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần giá cũ trong Redis thử nghiệm như sau: Nhóm hoãn đưa Redis lên staging vì ca giá cũ; proof of concept chưa đạt điều kiện dữ liệu đúng. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

Huy: Em đã so bản build mới với đường đang chạy. Về key cache theo bộ lọc, em thấy: bản thử dùng key cho danh mục và trang nhưng chưa xóa mọi biến thể khi giá đổi. Em đề nghị thiết kế version theo danh mục và vô hiệu hóa key khi cập nhật sản phẩm. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Lan: Xóa từng key bằng tên sản phẩm dễ sót các trang và bộ lọc kết hợp. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ kiểm tra cả danh mục cũ lẫn mới khi sản phẩm được chuyển nhóm. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Em cần cách quan sát số key và hạn bộ nhớ mà không ghi nội dung sản phẩm thật. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần key cache theo bộ lọc như sau: Nhóm giao Huy sửa cơ chế invalidation trong môi trường thử, chưa thay luồng staging. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

Lan: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về trạng thái giao diện khi dữ liệu cũ, em thấy: màn hình hiển thị giá từ response và giỏ nhận giá mới khi server tính lại. Em đề nghị giữ lời nhắc xác nhận giá đổi nhưng không dùng nó để biện hộ cho cache sai. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Huy: Người dùng đã thấy giá cũ có thể mất niềm tin ngay cả khi đặt đơn bị chặn. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ so ảnh màn hình trước sau khi giá đổi và sau khi tải lại trang. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Nam: Em không dùng log frontend chứa email hoặc cookie để minh họa lỗi. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần trạng thái giao diện khi dữ liệu cũ như sau: Nhóm giữ cơ chế xác nhận giá hiện tại và yêu cầu dữ liệu danh sách đúng trước khi bật Redis. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

## Kết luận

- **giá cũ trong Redis thử nghiệm:** Nhóm hoãn đưa Redis lên staging vì ca giá cũ; proof of concept chưa đạt điều kiện dữ liệu đúng. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **key cache theo bộ lọc:** Nhóm giao Huy sửa cơ chế invalidation trong môi trường thử, chưa thay luồng staging. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **trạng thái giao diện khi dữ liệu cũ:** Nhóm giữ cơ chế xác nhận giá hiện tại và yêu cầu dữ liệu danh sách đúng trước khi bật Redis. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của giá cũ trong Redis thử nghiệm, key cache theo bộ lọc và trạng thái giao diện khi dữ liệu cũ được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
