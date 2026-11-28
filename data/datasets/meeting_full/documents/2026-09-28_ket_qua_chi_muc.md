# Cuộc họp 7 — Đối chiếu chỉ mục và tìm kiếm

**Ngày họp:** 28/09/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Nhóm mang kết quả thử trên dữ liệu giả đã cố định; buổi trước chỉ cho phép thí nghiệm, chưa bật chỉ mục ở staging chính. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về chỉ mục ghép danh mục và thời gian, em thấy: ba lượt truy vấn cùng bộ lọc giảm quét bảng trên bản sao nhưng thao tác ghi tăng nhẹ. Em đề nghị đưa migration chỉ mục lên staging với khả năng quay lại và theo dõi đường ghi. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Lan: Một lần đo không chứng minh hiệu quả cho mọi từ khóa hoặc số lượng sản phẩm. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ lặp ca tìm kiếm phổ biến, cập nhật giá và tạo sản phẩm trước khi xác nhận. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Nam: Em giữ mốc migration và cảnh báo thời gian ghi để biết lúc nào quay lại. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần chỉ mục ghép danh mục và thời gian như sau: Nhóm phê duyệt chỉ mục ghép cho staging, giao Huy triển khai sau khi An chốt bộ ca đối chiếu. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

Lan: Em đã so bản build mới với đường đang chạy. Về debounce và kết quả cũ, em thấy: bản thử giảm request khi gõ nhanh nhưng một kết quả chậm vẫn có thể ghi đè danh sách mới. Em đề nghị gắn thứ tự truy vấn ở client và chỉ hiển thị response thuộc từ khóa mới nhất. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Huy: Hủy HTTP không luôn có nghĩa server đã dừng xử lý nên cần thêm điều kiện hiển thị. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ kiểm tra đổi danh mục liên tục và quay lại trang sản phẩm từ giỏ hàng. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Em giữ log request ID để Huy phân biệt tải thực tế với request bị client bỏ. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần debounce và kết quả cũ như sau: Nhóm duyệt sửa cơ chế hiển thị kết quả mới nhất, Lan triển khai cùng debounce. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

An: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về quyết định Redis cho bản demo, em thấy: sau chỉ mục và debounce, lỗi dữ liệu cũ vẫn chưa có phương án vô hiệu hóa đáng tin. Em đề nghị không đưa Redis vào phiên bản demo hiện tại và lưu kết quả khảo sát để xem lại khi có nhu cầu. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Lan: Từ chối bây giờ không cấm proof of concept riêng trong tương lai nếu có dữ liệu mới. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ chạy lại giá mới và sản phẩm bị ẩn để bảo đảm đường không cache vẫn đúng. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Nam: Em không dành thêm container hay cảnh báo mới cho Redis ở staging. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần quyết định Redis cho bản demo như sau: Nhóm không chọn Redis cho bản demo hiện tại; đề xuất ngày 20/09 được khép ở phạm vi này. Mình nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

## Kết luận

- **chỉ mục ghép danh mục và thời gian:** Nhóm phê duyệt chỉ mục ghép cho staging, giao Huy triển khai sau khi An chốt bộ ca đối chiếu. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **debounce và kết quả cũ:** Nhóm duyệt sửa cơ chế hiển thị kết quả mới nhất, Lan triển khai cùng debounce. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **quyết định Redis cho bản demo:** Nhóm không chọn Redis cho bản demo hiện tại; đề xuất ngày 20/09 được khép ở phạm vi này. Người theo dõi: Minh; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của chỉ mục ghép danh mục và thời gian, debounce và kết quả cũ và quyết định Redis cho bản demo được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
