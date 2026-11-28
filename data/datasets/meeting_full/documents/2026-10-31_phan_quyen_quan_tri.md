# Cuộc họp 18 — Đề xuất giao diện quản trị

**Ngày họp:** 31/10/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Nhóm chuẩn bị demo luồng người mua; Huy đề nghị tách quyền chỉnh sửa sản phẩm nhưng chưa có yêu cầu vận hành thực tế. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Em đã so bản build mới với đường đang chạy. Về quyền quản trị sản phẩm, em thấy: endpoint cập nhật giá hiện chỉ được gọi bằng tài khoản giả của nhóm phát triển. Em đề nghị đề xuất vai trò admin riêng trước khi cho người ngoài thử thao tác chỉnh sửa. Phần chưa đo được cứ để mở, đừng xem một bản nháp là lời hứa cho buổi demo.

Lan: Thêm vai trò vào bản demo có thể mở thêm màn hình và ca bảo mật chưa lên kế hoạch. Đừng đổi cả dữ liệu và giao diện trong một lượt, vì khi sai chúng ta sẽ không biết điểm bắt đầu.

An: Về kiểm thử, em sẽ thử người mua gọi endpoint cập nhật giá và xác nhận bị từ chối. Nếu hai thao tác đến sát nhau, em sẽ đối chiếu trạng thái cuối chứ không chỉ nhìn mã HTTP.

Nam: Em cần biết cách cấp tài khoản admin giả mà không lưu mật khẩu trong repo. Em sẽ không đưa bí mật hoặc dữ liệu tài khoản vào file cấu hình mẫu và log thử.

Minh: Mình chốt phần quyền quản trị sản phẩm như sau: Nhóm ghi nhận vai trò admin là đề xuất, chưa phê duyệt phát triển giao diện quản trị. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Nếu An chưa xác nhận đường lỗi, bảng tiến độ vẫn để trạng thái đang kiểm tra.

An: Phần này liên quan trực tiếp tới việc người dùng nhìn thấy gì. Về kiểm thử phân quyền hiện tại, em thấy: đường cập nhật giá còn dùng token thử nghiệm nên bộ test người mua chưa đủ. Em đề nghị khóa endpoint chỉnh sửa ở staging demo cho tài khoản thường trong lúc chờ quyết định. Em sẽ tách việc phải làm ngay khỏi phần nghiên cứu, tránh kéo một giả thiết vào bản chính.

Lan: Khóa UI không thay thế kiểm tra quyền ở server. Đường đi của người dùng không dừng ở một request: họ có thể quay lại giỏ hoặc đổi bộ lọc ngay.

An: Về kiểm thử, em sẽ thử đổi role trong token giả và dùng cookie phiên cũ. Sau đó em thử lại với cùng fixture để tránh nhầm hiệu quả của code với thay đổi dữ liệu.

Nam: Em ghi log lỗi quyền ở mức mã, không ghi token hay dữ liệu tài khoản. Một healthcheck xanh chỉ báo container sống; An vẫn cần thử luồng người dùng.

Minh: Mình chốt phần kiểm thử phân quyền hiện tại như sau: Nhóm yêu cầu chặn thao tác sửa giá của tài khoản thường ngay tại backend, An kiểm tra lại. An nhận việc và cập nhật bằng chứng trước buổi sau. Phần chưa có dữ liệu cứ ở trạng thái mở; đừng gộp nó vào quyết định đã chốt.

Lan: Em mang theo kết quả của lần thử gần nhất. Về phạm vi giao diện demo, em thấy: luồng mua hàng vẫn còn vài chi tiết accessibility và trạng thái lỗi cần hoàn thiện. Em đề nghị ưu tiên màn hình xem sản phẩm, giỏ và đơn thay vì dựng dashboard quản trị mới. Nếu lần thử chỉ cải thiện một trường hợp, em sẽ ghi đúng phạm vi đó trong báo cáo.

Huy: Nếu nhận thêm màn hình admin, tiến độ kiểm thử trên điện thoại sẽ bị chia nhỏ. Em muốn xem response thực tế để không hứa với người dùng một trạng thái backend chưa có.

An: Về kiểm thử, em sẽ kiểm tra focus sau khi lỗi đặt đơn và thông điệp khi phiên hết hạn. Em sẽ ghi cả kết quả không đạt, vì một ca lỗi thường cho biết trạng thái đề xuất chưa đúng.

Nam: Em không thêm route tĩnh admin vào image khi chưa có chủ trương. Khi cần quay lại, log và snapshot phải cho thấy trạng thái trước lúc đổi cờ.

Minh: Mình chốt phần phạm vi giao diện demo như sau: Nhóm giữ frontend ở phạm vi người mua; Lan hoàn thiện accessibility trước cuộc họp sau. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Lần họp sau cần mang kết quả đo, không chỉ kể rằng bản thử nhìn có vẻ ổn.

## Kết luận

- **quyền quản trị sản phẩm:** Nhóm ghi nhận vai trò admin là đề xuất, chưa phê duyệt phát triển giao diện quản trị. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **kiểm thử phân quyền hiện tại:** Nhóm yêu cầu chặn thao tác sửa giá của tài khoản thường ngay tại backend, An kiểm tra lại. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **phạm vi giao diện demo:** Nhóm giữ frontend ở phạm vi người mua; Lan hoàn thiện accessibility trước cuộc họp sau. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của quyền quản trị sản phẩm, kiểm thử phân quyền hiện tại và phạm vi giao diện demo được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
