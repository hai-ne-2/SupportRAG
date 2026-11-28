# Cuộc họp 27 — Đo lại hiệu năng không cache

**Ngày họp:** 17/11/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Redis đã tắt ngày 16/11, nhưng chỉ mục, PgBouncer và cursor pagination vẫn đang phục vụ staging. Hôm nay nhóm cần phân biệt số liệu đã thấy, phương án đang thử và việc thực sự được duyệt. Mỗi người nói rõ phần mình sẽ bàn giao; An giữ cùng bộ dữ liệu giả để đối chiếu. Thanh toán vẫn chỉ là trạng thái mô phỏng trong bản demo này.

Huy: Em muốn bắt đầu từ điều đã quan sát. Về truy vấn catalog sau rollback, em thấy: đường PostgreSQL trực tiếp cho danh sách không còn lỗi dữ liệu cũ, nhưng một bộ lọc rộng vẫn chậm hơn trang đầu thông thường. Em đề nghị đo execution plan cho bộ lọc rộng mà không đổi thêm hạ tầng. Em đã ghi lại ví dụ cụ thể để Huy, Lan và An có thể lặp lại mà không phải đoán dữ liệu.

Lan: Không được gộp thời gian SQL và thời gian tải ảnh vào một nhận định chung. Em muốn giữ cách hiển thị cũ cho đến khi có hợp đồng mới và một ca kiểm tra đối chứng.

An: Về kiểm thử, em sẽ dùng cùng danh mục và cursor để so với số liệu trước khi thử Redis. Nếu phép thử chưa tái hiện được, em sẽ ghi chưa xác nhận thay vì đoán nguyên nhân.

Nam: Em tách hàng chờ PgBouncer, thời gian SQL và kích thước response. Nếu dịch vụ thử bị tắt, đường cũ phải vẫn trả kết quả đúng từ dữ liệu giả.

Minh: Mình chốt phần truy vấn catalog sau rollback như sau: Nhóm chấp thuận đo lại truy vấn rộng, chưa phê duyệt tối ưu hoặc cache mới. Huy nhận việc và cập nhật bằng chứng trước buổi sau. Đây là quyết định cho bản demo synthetic, không phải cam kết cho production.

Lan: Điểm này xuất hiện khi em xem lại luồng demo. Về giao diện khi trang sản phẩm chậm, em thấy: trạng thái loading đang giữ danh sách cũ khi request mới chưa xong, gây hiểu nhầm bộ lọc đã áp dụng. Em đề nghị đặt nhãn đang tải và chỉ thay danh sách khi response đúng phiên tìm kiếm. Đây là thay đổi có thể kiểm chứng; em không muốn chỉ đổi nhãn công việc thành hoàn thành.

Huy: Ẩn toàn bộ sản phẩm trong lúc chờ sẽ làm người dùng tưởng không có hàng. Huy nên chỉ rõ endpoint nào chịu tác động; nếu không, phần giao diện rất dễ xử lý nhầm lỗi.

An: Về kiểm thử, em sẽ kiểm tra màn hình nhỏ, trình đọc màn hình và thao tác quay lại. Bản demo dùng dữ liệu giả nhưng lỗi sai giá hoặc sai đơn vẫn là lỗi chức năng đáng chặn.

Nam: Em dùng request ID để phân biệt response cũ với lần tìm mới. Em không đẩy thay đổi lên staging chính nếu cuộc họp mới chỉ đồng ý thử riêng.

Minh: Mình chốt phần giao diện khi trang sản phẩm chậm như sau: Nhóm giao Lan sửa nhãn trạng thái tải, không dùng giao diện để che số liệu SQL. Lan nhận việc và cập nhật bằng chứng trước buổi sau. Chúng ta ghi rõ mốc thời gian để tránh nhầm đề xuất hôm nay với triển khai sau này.

An: Em thấy ghi chú trước còn thiếu một trạng thái. Về bộ test rollback và giá, em thấy: các ca Redis tắt đã đạt nhưng test phân trang và giá đổi chưa chạy cùng lượt. Em đề nghị chạy một vòng hồi quy ghép trên fixture sản phẩm cố định. Em muốn so cùng đầu vào với bản đang chạy để nhóm biết thay đổi tạo khác biệt ở đâu.

Lan: Đánh giá từng ca riêng có thể bỏ sót lỗi khi người dùng đổi danh mục trong lúc giá thay. Phần này còn ảnh hưởng cách giải thích lỗi cho người xem demo, không chỉ là chi tiết kỹ thuật.

An: Về kiểm thử, em sẽ so đúng tập ID và giá qua hai trang sau khi cập nhật. Em cần biết điểm nào là đề xuất và điểm nào đã được duyệt để viết đúng kỳ vọng của test.

Nam: Em không đổi fixture giữa hai lượt kiểm thử. Dashboard sẽ ghi riêng thời gian SQL, kết nối và lỗi ứng dụng, không gộp thành một số.

Minh: Mình chốt phần bộ test rollback và giá như sau: Nhóm yêu cầu An xác nhận vòng hồi quy ghép trước khi tuyên bố luồng catalog sẵn sàng demo. An nhận việc và cập nhật bằng chứng trước buổi sau. Việc có người nhận không đồng nghĩa tính năng đã được bật cho người xem demo.

## Kết luận

- **truy vấn catalog sau rollback:** Nhóm chấp thuận đo lại truy vấn rộng, chưa phê duyệt tối ưu hoặc cache mới. Người theo dõi: Huy; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **giao diện khi trang sản phẩm chậm:** Nhóm giao Lan sửa nhãn trạng thái tải, không dùng giao diện để che số liệu SQL. Người theo dõi: Lan; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- **bộ test rollback và giá:** Nhóm yêu cầu An xác nhận vòng hồi quy ghép trước khi tuyên bố luồng catalog sẵn sàng demo. Người theo dõi: An; kết quả tiếp theo cần đối chiếu với ghi chú kiểm thử của An.
- Các trạng thái của truy vấn catalog sau rollback, giao diện khi trang sản phẩm chậm và bộ test rollback và giá được ghi riêng; chỉ những việc đã có bằng chứng trên staging mới được xem là hoàn thành trong phạm vi demo synthetic.
