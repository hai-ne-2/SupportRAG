# Cuộc họp 15 — Chốt phân trang catalog

**Ngày họp:** 22/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Huy đã trình contract cursor có cặp thời gian tạo và ID, An đã thử các sản phẩm trùng timestamp. Nhóm cần quyết định cách giữ thứ tự khi danh mục thay đổi giữa hai lượt lấy trang. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về cursor pagination, em thấy: fixture trùng thời gian tạo được trả đủ khi dùng ID làm tie-break và giới hạn mỗi trang. Em đề nghị đưa contract cursor vào API staging kèm tham số danh mục. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Lan: Client cần bỏ cursor cũ khi bộ lọc đổi, nếu không sẽ thấy danh sách trộn. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ kiểm tra trang đầu, trang cuối và sản phẩm mới chen vào sau lượt đầu. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Nam: Em theo dõi kích thước response cùng thời gian SQL để thấy tác động thật. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần cursor pagination như sau: Nhóm phê duyệt cursor pagination cho catalog staging, giao Huy triển khai endpoint. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

Lan: Em đã so bản build mới với đường đang chạy. Về nút tải thêm, em thấy: giao diện đã thử trả từng trang nhưng còn giữ cursor khi người dùng đổi danh mục. Em đề nghị xóa cursor và danh sách cũ khi bộ lọc đổi, giữ vị trí khi quay lại giỏ. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Huy: Nếu request trang hai về chậm, không được ghi đè danh mục mới. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ kiểm tra đổi bộ lọc giữa hai request và tình huống không còn trang. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Em giữ trace theo cursor rút gọn, không đưa toàn bộ URL vào log công khai. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần nút tải thêm như sau: Nhóm giao Lan tích hợp nút tải thêm với contract mới, chưa bật cuộn vô hạn. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

An: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về bộ test phân trang, em thấy: ca trùng timestamp đạt ở bản thử nhưng chưa chạy cùng debounce trên staging. Em đề nghị chạy regression test khi tìm kiếm nhanh, đổi danh mục và tải thêm. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Lan: Hai tính năng đều thay chuỗi request nên test riêng lẻ chưa đủ. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ đếm ID xuất hiện chính xác một lần trong phạm vi dữ liệu giả cố định. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Nam: Em ghi phiên bản dữ liệu test để lần sau không nhầm mất bản ghi do fixture đổi. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần bộ test phân trang như sau: Nhóm giữ phân trang ở trạng thái chờ xác nhận tích hợp cho đến khi An chạy ca kết hợp. An nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

## Kết luận

- **cursor pagination:** Nhóm phê duyệt cursor pagination cho catalog staging, giao Huy triển khai endpoint. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **nút tải thêm:** Nhóm giao Lan tích hợp nút tải thêm với contract mới, chưa bật cuộn vô hạn. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **bộ test phân trang:** Nhóm giữ phân trang ở trạng thái chờ xác nhận tích hợp cho đến khi An chạy ca kết hợp. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của cursor pagination, nút tải thêm và bộ test phân trang được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
