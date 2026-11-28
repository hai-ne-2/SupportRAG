# Cuộc họp 16 — Sửa hồi quy khi đổi bộ lọc

**Ngày họp:** 25/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Phân trang đã được chấp thuận nhưng ca tích hợp của An phát hiện cursor cũ còn sống khi người dùng thay danh mục. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

An: Em mang theo kết quả của lần thử gần nhất. Về hồi quy cursor theo danh mục, em thấy: sau khi lọc danh mục mới, request chậm của trang cũ vẫn thêm sản phẩm không thuộc danh mục vào màn hình. Em đề nghị gắn cursor với bộ lọc và hủy tác dụng response cũ ở client. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Lan: Chỉ reset trên UI chưa đủ nếu server chấp nhận cursor của bộ lọc khác. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ kiểm tra đổi liên tục giữa hai danh mục và dùng nút quay lại trình duyệt. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Nam: Em lưu request ID để biết response cũ đã về sau response mới. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần hồi quy cursor theo danh mục như sau: Nhóm tạm hoãn xác nhận phân trang tích hợp cho đến khi lỗi trộn danh mục được sửa. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

Lan: Em muốn bắt đầu từ điều đã quan sát. Về hợp đồng cursor ở frontend, em thấy: trạng thái tải thêm đang nằm riêng nhưng callback cũ vẫn giữ danh mục trước. Em đề nghị dùng khóa trạng thái theo bộ lọc và bỏ response không còn thuộc phiên tìm kiếm. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Huy: Một thay đổi ở client có thể che việc backend nhận cursor sai. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ kiểm tra cả trường hợp request không bị hủy ở mạng chậm. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: Huy bổ sung kiểm tra cursor gắn với filter ở API để ngăn lỗi dù client sai. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần hợp đồng cursor ở frontend như sau: Nhóm giao Lan sửa khóa trạng thái và Huy từ chối cursor không khớp bộ lọc. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

Huy: Điểm này xuất hiện khi em xem lại luồng demo. Về tốc độ truy vấn sau phân trang, em thấy: trang đầu nhẹ hơn nhưng trang cuối chưa được đo trên tập sản phẩm giả lớn. Em đề nghị lưu execution plan cho các vị trí trang và so với truy vấn cũ. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Lan: Tăng tốc trang đầu không đủ nếu trang sau quét rộng. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ giữ cùng fixture và so số dòng trả về trước khi kết luận. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em tách thời gian SQL khỏi thời gian mạng để không nhầm nguyên nhân. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần tốc độ truy vấn sau phân trang như sau: Nhóm tiếp tục theo dõi hiệu năng phân trang, không bật thêm Redis để che hồi quy chức năng. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

## Kết luận

- **hồi quy cursor theo danh mục:** Nhóm tạm hoãn xác nhận phân trang tích hợp cho đến khi lỗi trộn danh mục được sửa. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **hợp đồng cursor ở frontend:** Nhóm giao Lan sửa khóa trạng thái và Huy từ chối cursor không khớp bộ lọc. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **tốc độ truy vấn sau phân trang:** Nhóm tiếp tục theo dõi hiệu năng phân trang, không bật thêm Redis để che hồi quy chức năng. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của hồi quy cursor theo danh mục, hợp đồng cursor ở frontend và tốc độ truy vấn sau phân trang được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
