# Cuộc họp 25 — Phát hiện sản phẩm ẩn còn trong cache

**Ngày họp:** 15/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Redis đã được bật có cờ tắt trên staging trong phạm vi danh sách công khai; An mở rộng test sang thao tác ẩn sản phẩm giữa các trang. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Em thấy ghi chú trước còn thiếu một trạng thái. Về sản phẩm đã ẩn trên trang hai, em thấy: khi một sản phẩm chuyển sang trạng thái ẩn, trang đầu cập nhật nhưng một biến thể của trang hai còn hiện sản phẩm đó. Em đề nghị đánh dấu rollout Redis chưa đạt và giữ log để phân tích invalidation theo cursor. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Lan: Ca giá đổi đã đạt không chứng minh mọi cách ẩn sản phẩm đều đúng. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ so từng ID trang một và trang hai với PostgreSQL sau khi ẩn. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Nam: Em giữ cờ tắt sẵn sàng, không xóa cache lỗi trước khi lưu bằng chứng synthetic. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần sản phẩm đã ẩn trên trang hai như sau: Nhóm xác nhận lỗi sản phẩm ẩn còn hiện; Redis staging chưa đạt nghiệm thu mở rộng. An nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

Huy: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về invalidation theo cursor, em thấy: key trang hai được tạo trước lúc sản phẩm đổi trạng thái nên không nằm trong danh sách key xóa trực tiếp. Em đề nghị đề xuất vô hiệu hóa theo version danh mục thay vì duyệt từng cursor. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Lan: Xóa toàn bộ cache không thể là giải pháp lâu dài nếu gây miss hàng loạt. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ thử ẩn, hiện lại và chuyển danh mục liên tiếp trên cùng dữ liệu giả. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em theo dõi số key tồn tại và độ trễ fallback khi cờ tắt. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần invalidation theo cursor như sau: Nhóm giao Huy điều tra version key, chưa phê duyệt giữ Redis bật cho demo rộng. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

Nam: Có một chi tiết dễ bị bỏ qua nếu chỉ xem log tổng hợp. Về cờ tắt Redis trên staging, em thấy: đường fallback về PostgreSQL đã thử ở môi trường riêng nhưng chưa kích hoạt trong một vòng test staging. Em đề nghị chuẩn bị tắt feature flag và giữ phép đo trước sau với cùng bộ lọc. Em cần phản biện ở cả giao diện lẫn backend trước khi nhóm coi đề nghị này là quyết định.

Lan: Nếu tắt cờ giữa các request, frontend phải không hiển thị kết quả cũ từ response chậm. Nếu hợp đồng API đổi, Lan cần một ví dụ lỗi và một ví dụ thành công để sửa màn hình.

An: Về kiểm thử, em sẽ đối chiếu danh sách sau khi cờ tắt với nguồn PostgreSQL. Em giữ một ca đường lỗi bên cạnh luồng thuận; chỉ một request thành công chưa đủ đóng việc.

Huy: Nam ghi thời điểm đổi cờ, không đổi đồng thời PgBouncer hay chỉ mục. Em lưu mốc cấu hình để tách tác động của thay đổi này khỏi PgBouncer đang chạy.

Minh: Mình chốt phần cờ tắt Redis trên staging như sau: Nhóm chuẩn bị rollback Redis trên staging trong buổi kế tiếp; Nam chịu trách nhiệm thực hiện. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Nếu bằng chứng không đạt, nhóm sẽ mở lại quyết định đúng phạm vi vừa thống nhất.

## Kết luận

- **sản phẩm đã ẩn trên trang hai:** Nhóm xác nhận lỗi sản phẩm ẩn còn hiện; Redis staging chưa đạt nghiệm thu mở rộng. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **invalidation theo cursor:** Nhóm giao Huy điều tra version key, chưa phê duyệt giữ Redis bật cho demo rộng. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **cờ tắt Redis trên staging:** Nhóm chuẩn bị rollback Redis trên staging trong buổi kế tiếp; Nam chịu trách nhiệm thực hiện. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của sản phẩm đã ẩn trên trang hai, invalidation theo cursor và cờ tắt Redis trên staging được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
