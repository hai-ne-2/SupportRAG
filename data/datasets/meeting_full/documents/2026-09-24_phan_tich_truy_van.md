# Cuộc họp 6 — Phân tích danh sách sản phẩm

**Ngày họp:** 24/09/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Sau cuộc họp 20/09, PgBouncer vẫn chạy trên staging và Redis mới là ý tưởng khảo sát; hôm nay nhóm xem execution plan trước khi chọn một thay đổi mới. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Điểm này xuất hiện khi em xem lại luồng demo. Về chỉ mục danh mục sản phẩm, em thấy: execution plan cho thấy bộ lọc danh mục đi qua nhiều dòng trước khi sắp theo thời gian tạo. Em đề nghị thử chỉ mục ghép trên bản sao dữ liệu giả rồi so thời gian đọc và ghi. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Thêm chỉ mục có thể làm thao tác cập nhật giá chậm hơn và không sửa request trùng từ trình duyệt. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ đo cùng bộ lọc và số dòng, so cả trường hợp danh mục rỗng. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Migration phải có đường quay lại và không được chạy lẫn với thử PgBouncer. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần chỉ mục danh mục sản phẩm như sau: Nhóm duyệt thử chỉ mục trên bản sao staging, chưa triển khai thay đổi vào môi trường demo chính. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

Lan: Em thấy ghi chú trước còn thiếu một trạng thái. Về debounce ô tìm kiếm, em thấy: mỗi ký tự hiện gửi một request và kết quả cũ đôi khi về sau kết quả mới. Em đề nghị thử chờ ngắn sau khi người dùng ngừng gõ và hủy request đã lỗi thời. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Huy: Nếu chờ quá lâu thì người dùng tưởng ô tìm kiếm không hoạt động. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ kiểm tra gõ nhanh, xóa từ khóa và đổi danh mục trong khi request cũ còn chạy. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Nam: Log cần gắn request ID để phân biệt hủy chủ động với timeout từ backend. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần debounce ô tìm kiếm như sau: Nhóm chấp thuận thử debounce trên frontend, chưa coi đó là lời giải cho SQL chậm. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

An: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về đề xuất Redis, em thấy: chưa có số liệu tỷ lệ lặp truy vấn hoặc quy tắc làm mới khi giá và tồn kho thay đổi. Em đề nghị giữ Redis ở danh sách khảo sát và yêu cầu đo luồng không cache trước. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Cache nhanh nhưng trả giá cũ sẽ phá niềm tin hơn vài trăm mili giây chờ. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ đổi giá và ẩn sản phẩm rồi đối chiếu kết quả mà người dùng thật sự nhìn thấy. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em chưa tạo container Redis trên staging vì chưa có quyết định vận hành. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần đề xuất Redis như sau: Nhóm tiếp tục hoãn Redis; chỉ mục và debounce được đo trước khi bàn lại caching. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

## Kết luận

- **chỉ mục danh mục sản phẩm:** Nhóm duyệt thử chỉ mục trên bản sao staging, chưa triển khai thay đổi vào môi trường demo chính. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **debounce ô tìm kiếm:** Nhóm chấp thuận thử debounce trên frontend, chưa coi đó là lời giải cho SQL chậm. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **đề xuất Redis:** Nhóm tiếp tục hoãn Redis; chỉ mục và debounce được đo trước khi bàn lại caching. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của chỉ mục danh mục sản phẩm, debounce ô tìm kiếm và đề xuất Redis được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
