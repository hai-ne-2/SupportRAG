# Cuộc họp 24 — Duyệt thử Redis trên staging có cờ tắt

**Ngày họp:** 13/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Bản proof of concept đã sửa invalidation theo danh mục; An chạy lại ca giá đổi và sản phẩm bị ẩn. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Em mang theo kết quả của lần thử gần nhất. Về Redis cho danh sách công khai, em thấy: ba ca đổi giá và ẩn sản phẩm trong bộ dữ liệu giả đã trả dữ liệu mới sau invalidation. Em đề nghị bật cache danh sách công khai trên staging sau feature flag, không cache giỏ hoặc đơn. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Lan: Kết quả mới chưa bao phủ mọi tổ hợp bộ lọc và tình huống sự cố dài. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ kiểm tra cache hit, miss, cập nhật giá và chuyển danh mục trong cùng lượt. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Nam: Em chuẩn bị cờ tắt và đường fallback PostgreSQL không cần migration mới. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần Redis cho danh sách công khai như sau: Nhóm phê duyệt bật Redis giới hạn cho danh sách công khai trên staging, Nam triển khai qua feature flag. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

Nam: Em muốn bắt đầu từ điều đã quan sát. Về đường quay lại Redis, em thấy: môi trường thử đã tắt Redis và API trở lại PostgreSQL nhưng dashboard staging chưa có biểu đồ riêng. Em đề nghị thêm cảnh báo cache miss, bộ nhớ và phương án tắt cờ trong một thao tác. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Lan: Một dịch vụ mới có thể vẫn nhận request dù cờ UI đã tắt nếu cấu hình backend lệch. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ thử tắt container và so số liệu danh sách trước sau khi đổi cờ. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Huy: Không tự động bật lại cờ sau khi restart nếu chưa kiểm tra cấu hình. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần đường quay lại Redis như sau: Nhóm yêu cầu Nam lưu cấu hình bật tắt và kiểm tra fallback trước khi gọi rollout đạt. Nam nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

An: Điểm này xuất hiện khi em xem lại luồng demo. Về phạm vi kiểm thử Redis, em thấy: những ca trước dùng một danh mục và một vài trang có cùng bộ lọc. Em đề nghị mở rộng test sang chuyển danh mục, trang hai và sản phẩm bị ẩn giữa hai request. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Một bộ ca nhỏ đủ để bật thử trên staging nhưng không đủ để tuyên bố an toàn production. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ so danh sách trả về với truy vấn PostgreSQL làm đối chứng. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em gắn mốc build và phiên bản fixture cho mọi kết quả. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần phạm vi kiểm thử Redis như sau: Nhóm xác nhận Redis chỉ là rollout staging có kiểm soát, An tiếp tục giữ các ca mở rộng. An nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

## Kết luận

- **Redis cho danh sách công khai:** Nhóm phê duyệt bật Redis giới hạn cho danh sách công khai trên staging, Nam triển khai qua feature flag. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **đường quay lại Redis:** Nhóm yêu cầu Nam lưu cấu hình bật tắt và kiểm tra fallback trước khi gọi rollout đạt. Người theo dõi: Nam; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **phạm vi kiểm thử Redis:** Nhóm xác nhận Redis chỉ là rollout staging có kiểm soát, An tiếp tục giữ các ca mở rộng. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của Redis cho danh sách công khai, đường quay lại Redis và phạm vi kiểm thử Redis được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
