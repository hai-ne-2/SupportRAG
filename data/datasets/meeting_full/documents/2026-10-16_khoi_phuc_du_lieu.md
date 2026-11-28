# Cuộc họp 13 — Thử phục hồi và migration

**Ngày họp:** 16/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Rate limiting đã bật ở staging; nhóm chuyển sang khả năng phục hồi dữ liệu khi migration hoặc container lỗi. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Nam: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về bản sao lưu PostgreSQL, em thấy: bản backup tạo được nhưng lần trước chưa thử phục hồi vào một database trống. Em đề nghị diễn tập restore bằng dữ liệu giả và ghi thời gian, số bảng, các kiểm tra đơn hàng. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Lan: File backup tồn tại không chứng minh khôi phục được toàn bộ quan hệ đơn và dòng hàng. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ so số đơn, tổng tiền và tồn kho trước sau restore trên môi trường riêng. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Huy: Backup và log phải nằm ngoài image ứng dụng và có quyền đọc giới hạn. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần bản sao lưu PostgreSQL như sau: Nhóm phê duyệt diễn tập restore trên môi trường riêng, chưa thay dữ liệu staging chính. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

Huy: Em mang theo kết quả của lần thử gần nhất. Về migration schema đơn hàng, em thấy: idempotency key thêm bảng phụ nên migration cần chạy theo thứ tự với schema đơn cũ. Em đề nghị ghi kiểm tra phiên bản schema trước khi backend mới nhận request. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Lan: Nếu rollout hai bước lệch nhau, một worker có thể ghi dữ liệu không đúng version. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ thử nâng cấp và quay lại trên bản sao có đơn giả đã tạo. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Nam: Em giữ image backend cũ để quay lại, không xóa migration lịch sử. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần migration schema đơn hàng như sau: Nhóm giao Huy công bố thứ tự migration và bản kiểm tra tương thích trước lần rollout sau. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

An: Em muốn bắt đầu từ điều đã quan sát. Về đối chiếu sau phục hồi, em thấy: bộ test hiện chỉ nhìn endpoint trả thành công chứ chưa so nội dung dòng hàng sau restore. Em đề nghị kiểm tra khóa ngoại, tổng tiền và request đặt lại với cùng idempotency key. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Lan: Đơn trùng sau phục hồi có thể bị bỏ qua nếu chỉ đếm số request 200. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ chạy lại ca hai tab và ca rollback trên database vừa restore. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: Em giữ log diễn tập tách khỏi log staging để không tạo báo động giả. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần đối chiếu sau phục hồi như sau: Nhóm yêu cầu An ký xác nhận phục hồi ở mức dữ liệu trước khi ghi diễn tập là đạt. An nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

## Kết luận

- **bản sao lưu PostgreSQL:** Nhóm phê duyệt diễn tập restore trên môi trường riêng, chưa thay dữ liệu staging chính. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **migration schema đơn hàng:** Nhóm giao Huy công bố thứ tự migration và bản kiểm tra tương thích trước lần rollout sau. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **đối chiếu sau phục hồi:** Nhóm yêu cầu An ký xác nhận phục hồi ở mức dữ liệu trước khi ghi diễn tập là đạt. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của bản sao lưu PostgreSQL, migration schema đơn hàng và đối chiếu sau phục hồi được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
