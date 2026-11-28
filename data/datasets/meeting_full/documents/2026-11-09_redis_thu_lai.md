# Cuộc họp 22 — Xem lại Redis bằng số liệu mới

**Ngày họp:** 09/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Redis đã bị loại khỏi bản demo cuối tháng Chín; catalog nay có thêm bộ lọc và tập giả lớn hơn, nên Huy xin xem lại bằng chứng chứ không coi quyết định cũ tự mất hiệu lực. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Điểm này xuất hiện khi em xem lại luồng demo. Về thử Redis riêng cho catalog, em thấy: một nhóm truy vấn danh sách công khai lặp lại nhiều lần dù chỉ mục và phân trang đã hoạt động. Em đề nghị xin proof of concept cache kết quả chỉ cho danh sách công khai trên môi trường tách biệt. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Dữ liệu giá và trạng thái hiển thị có thể cũ khi sản phẩm thay đổi. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ đổi giá và ẩn sản phẩm trong lúc cache còn hiệu lực, so với PostgreSQL. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em dựng container thử riêng và không nối vào staging chính. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần thử Redis riêng cho catalog như sau: Nhóm cho phép proof of concept Redis riêng; quyết định không dùng Redis trên staging vẫn còn hiệu lực. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

An: Em thấy ghi chú trước còn thiếu một trạng thái. Về quy tắc vô hiệu hóa cache, em thấy: đường cập nhật giá đang được người trong nhóm kích hoạt với dữ liệu giả. Em đề nghị yêu cầu mô tả khi nào key cache bị xóa trước khi nhìn số đo tốc độ. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Lan: Hit rate cao không có giá trị nếu người dùng thấy sản phẩm đã ẩn. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ kiểm tra thay giá, ẩn và tạo sản phẩm mới ở cùng danh mục. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Nam: Em ghi cấu hình TTL và version test cho từng lượt chạy. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần quy tắc vô hiệu hóa cache như sau: Nhóm giao An tiêu chí dữ liệu mới cho proof of concept; chưa phê duyệt bật cache. An nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

Nam: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về chi phí vận hành Redis, em thấy: một dịch vụ mới cần theo dõi bộ nhớ, cách khôi phục và hành vi khi bị tắt. Em đề nghị đo thêm độ trễ khi cache miss và khi Redis không sẵn sàng. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Chỉ báo cáo trường hợp cache hit sẽ tạo ấn tượng sai về hiệu năng. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ thử tắt container giữa lượt tìm kiếm và bảo đảm API vẫn dùng database. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Huy: Secret và dữ liệu thử không được chép sang image production. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần chi phí vận hành Redis như sau: Nhóm giới hạn thử nghiệm Redis ở môi trường riêng, Nam ghi chi phí vận hành cùng kết quả đo. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

## Kết luận

- **thử Redis riêng cho catalog:** Nhóm cho phép proof of concept Redis riêng; quyết định không dùng Redis trên staging vẫn còn hiệu lực. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **quy tắc vô hiệu hóa cache:** Nhóm giao An tiêu chí dữ liệu mới cho proof of concept; chưa phê duyệt bật cache. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **chi phí vận hành Redis:** Nhóm giới hạn thử nghiệm Redis ở môi trường riêng, Nam ghi chi phí vận hành cùng kết quả đo. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của thử Redis riêng cho catalog, quy tắc vô hiệu hóa cache và chi phí vận hành Redis được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
