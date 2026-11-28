# Cuộc họp 14 — Thiết kế phân trang catalog

**Ngày họp:** 19/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Chỉ mục đã cải thiện đường đọc đã đo, nhưng trang danh sách đang trả nhiều sản phẩm hơn mức màn hình cần. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Điểm này xuất hiện khi em xem lại luồng demo. Về phân trang sản phẩm, em thấy: API hiện trả nhiều bản ghi giả cho một lượt mở trang và truy vấn cuối trang tốn thời gian hơn. Em đề nghị đề xuất cursor dựa trên thời gian tạo và ID để thứ tự ổn định. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Nếu chỉ dựa vào thời gian, hai sản phẩm tạo cùng lúc có thể bị lặp hoặc bỏ sót. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ kiểm tra thêm sản phẩm giữa hai lần lấy trang và thay danh mục lọc. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em đo kích thước response, không dùng PgBouncer để che chi phí truyền dữ liệu. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần phân trang sản phẩm như sau: Nhóm ghi nhận đề xuất cursor pagination, chờ Huy trình contract và An thử dữ liệu cùng timestamp. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

Lan: Em thấy ghi chú trước còn thiếu một trạng thái. Về cuộn danh sách trên điện thoại, em thấy: màn hình hiện tải toàn bộ danh sách trước khi người dùng nhìn thấy sản phẩm đầu. Em đề nghị thiết kế nút tải thêm thay vì tự cuộn vô hạn ngay bản demo. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Huy: Vô hạn cuộn khó giữ vị trí khi người dùng quay lại từ giỏ hàng. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ kiểm tra bàn phím, trạng thái không còn trang và danh mục đã đổi. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Nam: Em cần giữ request ID để phân biệt nhấn hai lần với retry mạng. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần cuộn danh sách trên điện thoại như sau: Nhóm cho Lan thử giao diện tải thêm, chưa chốt khi contract phân trang còn nháp. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

An: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về tính ổn định thứ tự catalog, em thấy: bộ dữ liệu giả có nhiều sản phẩm cùng thời điểm tạo nên là ca tốt để lộ cursor thiếu tie-break. Em đề nghị lập fixture trùng timestamp và thay đổi giá giữa hai trang. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Một kết quả nhanh nhưng thiếu sản phẩm là lỗi chức năng không thể bỏ qua. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ so ID trên toàn bộ trang, tìm cả bản ghi lặp lẫn bản ghi mất. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Cần biết phiên bản dataset của từng lượt đo để tránh so hai tập khác nhau. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần tính ổn định thứ tự catalog như sau: Nhóm giao An bộ ca trùng timestamp trước khi phê duyệt phân trang. An nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

## Kết luận

- **phân trang sản phẩm:** Nhóm ghi nhận đề xuất cursor pagination, chờ Huy trình contract và An thử dữ liệu cùng timestamp. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **cuộn danh sách trên điện thoại:** Nhóm cho Lan thử giao diện tải thêm, chưa chốt khi contract phân trang còn nháp. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **tính ổn định thứ tự catalog:** Nhóm giao An bộ ca trùng timestamp trước khi phê duyệt phân trang. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của phân trang sản phẩm, cuộn danh sách trên điện thoại và tính ổn định thứ tự catalog được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
