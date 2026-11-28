# Cuộc họp 30 — Quyết định trình diễn nội bộ

**Ngày họp:** 20/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Lỗi thông báo sau restart đã được Lan sửa và An chạy lại; nhóm họp lần cuối để quyết định có dùng bản synthetic cho buổi demo nội bộ không. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Điểm này xuất hiện khi em xem lại luồng demo. Về kiểm tra cuối luồng đặt đơn, em thấy: ca restart, retry cùng key, hết hàng và giá đổi đều đạt trên build được Nam chốt. Em đề nghị cho phép demo nội bộ với danh sách hạn chế được ghi rõ. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Bộ ca này không bao phủ thanh toán thật hay lưu lượng production. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ so ngẫu nhiên hai đơn giả với dữ liệu backend sau mỗi lượt trình diễn. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em giữ snapshot cấu hình, Redis tắt và đường quay lại PgBouncer. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần kiểm tra cuối luồng đặt đơn như sau: Nhóm xác nhận các ca QA bắt buộc đã đạt cho demo nội bộ, An lưu biên bản giới hạn. An nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

Nam: Em thấy ghi chú trước còn thiếu một trạng thái. Về trạng thái hạ tầng demo, em thấy: PostgreSQL, PgBouncer và API chạy trên staging, Redis vẫn tắt theo quyết định 16/11. Em đề nghị giữ nguyên image, migration và fixture cho buổi trình diễn. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Lan: Một lần khởi động ổn không chứng minh khả năng phục hồi mọi lỗi. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ chạy smoke test nhanh sau khi các container sẵn sàng. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Huy: Không đưa key, dữ liệu thật hoặc endpoint quản trị chưa duyệt vào tài liệu. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần trạng thái hạ tầng demo như sau: Nhóm giữ Redis tắt và dùng cấu hình staging đã đóng băng cho demo nội bộ. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

Minh: Em muốn nhóm nhìn cùng một ví dụ trước khi chọn cách sửa. Về quyết định go no go, em thấy: các lỗi chặn demo đã đóng với bằng chứng, còn hiệu năng truy vấn rộng là hạn chế đã biết. Em đề nghị cho phép trình diễn nội bộ luồng sản phẩm, giỏ, đăng nhập và đặt đơn giả lập. Nếu kết quả ngược kỳ vọng, mình cần giữ đường quay lại thay vì cố bảo vệ đề xuất ban đầu.

Huy: Chưa triển khai production và không bổ sung thanh toán hay dashboard admin. Một thao tác nhanh trên máy phát triển không nói được trải nghiệm khi staging đang chịu tải thử.

An: Về kiểm thử, em sẽ giữ checklist để người xem có thể báo lỗi theo mã tương quan. Khi kết quả trái nhau giữa hai lượt, em sẽ giữ log và mốc build trước khi kết luận.

Nam: Em chuẩn bị phương án quay lại nếu container hoặc kết nối có vấn đề. Em ghi ai đổi cấu hình và lúc nào để An có thể so đúng phiên bản build.

Minh: Mình chốt phần quyết định go no go như sau: Nhóm cho phép demo nội bộ trên dữ liệu synthetic; không tuyên bố hệ thống sẵn sàng production. Mình nhận việc và cập nhật bằng chứng trước buổi sau. Người nhận việc cần bàn giao kết quả cho An trước khi báo hoàn thành.

## Kết luận

- **kiểm tra cuối luồng đặt đơn:** Nhóm xác nhận các ca QA bắt buộc đã đạt cho demo nội bộ, An lưu biên bản giới hạn. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **trạng thái hạ tầng demo:** Nhóm giữ Redis tắt và dùng cấu hình staging đã đóng băng cho demo nội bộ. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **quyết định go no go:** Nhóm cho phép demo nội bộ trên dữ liệu synthetic; không tuyên bố hệ thống sẵn sàng production. Người theo dõi: Minh; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của kiểm tra cuối luồng đặt đơn, trạng thái hạ tầng demo và quyết định go no go được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
