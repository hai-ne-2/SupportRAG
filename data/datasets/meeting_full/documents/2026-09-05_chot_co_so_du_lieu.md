# Cuộc họp 2 — Chọn cơ sở dữ liệu và chia việc triển khai

**Ngày họp:** 05/09/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Buổi trước Huy đề xuất PostgreSQL nhưng nhóm chưa quyết định. Hôm nay chúng ta xem kết quả so sánh trước, rồi mới giao việc dựa trên lựa chọn chính thức. Các đầu việc giao diện, Docker và kiểm thử vẫn đang chạy song song. Nếu thử nghiệm chỉ cho thấy một phương án hoạt động trên máy Huy, mình sẽ chưa coi đó là bằng chứng đủ để triển khai trên staging.

Huy: Em thử luồng tạo đơn gồm kiểm tra tồn kho, ghi đơn và ghi các dòng hàng. Cả PostgreSQL lẫn MySQL đều đáp ứng ca cơ bản. Với PostgreSQL, em thấy thuận tiện khi ràng buộc khóa ngoại và viết giao dịch rollback theo cấu trúc nhóm đang dùng. Em không muốn công bố một kết luận về hiệu năng tổng quát từ bộ thử nhỏ; đề xuất của em chỉ dành cho hệ thống demo này.

An: Em đã chạy lại ca hai người cùng đặt món cuối. Một request thành công, request còn lại nhận thông báo hết hàng; không có đơn dở dang. Em muốn giữ test đó sau khi Huy viết schema thật, vì script thử hôm nay mới dùng bảng tối giản. Em cũng kiểm tra dữ liệu giả không chứa email khách hàng thật. Cần ghi lại phiên bản script để lần sau so đúng đầu vào.

Nam: Môi trường staging có đủ tài nguyên cho bản demo, nhưng số kết nối đồng thời vẫn cần theo dõi. Em đã dựng Docker Compose local cho backend, frontend và PostgreSQL để nhóm thử. Compose không phải quyết định chọn database; em chỉ dựng một cấu hình phục vụ thử nghiệm. Nếu nhóm chốt PostgreSQL, em sẽ bổ sung healthcheck và cách khôi phục bản sao lưu trước khi cho người khác dùng staging.

Lan: Về phía frontend, JSON mẫu của Huy giúp em hoàn thành màn hình danh sách và giỏ hàng cơ bản. Em vẫn phải sửa trạng thái hết hàng sau khi server từ chối đặt đơn, vì số lượng trên trang có thể cũ. Chọn database nào không đổi giao diện này, nhưng ngày Huy đổi schema response thì em cần được báo. Hiện ảnh placeholder đã ổn trên màn hình nhỏ.

Minh: Có ai thấy lý do rõ để không chọn PostgreSQL ở phạm vi hiện tại không? Mình muốn tách quyết định kỹ thuật khỏi những mong muốn xa hơn, như phân tích hành vi khách hàng hoặc tích hợp cổng thanh toán. Không ai cần hứa PostgreSQL là đáp án vĩnh viễn. Chỉ cần lựa chọn có trách nhiệm, có người triển khai và có phép kiểm thử sau khi triển khai.

An: Em đồng ý chọn PostgreSQL nếu biên bản nói rõ căn cứ và giới hạn thử nghiệm. Phần rollback đơn và kiểm soát tồn kho là lý do sát nhu cầu nhất. Em sẽ đánh dấu các test còn thiếu: mất kết nối giữa giao dịch, khởi động lại container và dữ liệu danh mục không nhất quán. Những test đó không chặn lựa chọn hôm nay, nhưng phải có trước khi demo cho nhóm rộng hơn.

Minh: Vậy nhóm **chính thức chọn PostgreSQL** làm cơ sở dữ liệu cho bản thử nghiệm. Quyết định này thay trạng thái “đề xuất, chưa chốt” của ngày 01/09. Huy chịu trách nhiệm thiết kế schema sản phẩm, người dùng và đơn hàng, tạo migration đầu tiên và triển khai kết nối backend. Nam hỗ trợ container và môi trường staging; An xác nhận lại các test giao dịch trên schema thật.

Huy: Em nhận việc. Em sẽ đặt quy ước migration có thể chạy lại trên một database trống, nhưng không tự xóa dữ liệu staging để thử. Những trường như giá và số lượng sẽ có kiểu phù hợp, còn tổng tiền vẫn được tính ở server. Em gửi Lan schema response sau khi An xem xong ca lỗi. Em cũng muốn theo dõi thời gian mở kết nối khi backend tăng số worker.

Nam: Em sẽ thêm biến môi trường cho host, port và thông tin đăng nhập local; file ví dụ chỉ dùng giá trị giả. Em chưa bật autoscaling hay một lớp proxy database, vì chưa có số đo cho nhu cầu đó. Huy cho em biết số worker dự kiến để em thiết lập cảnh báo kết nối trên staging. Việc backup sẽ được thử với dữ liệu giả trước, không dùng bản ghi người dùng thật.

Lan: Cho luồng đăng nhập demo, em đề nghị lưu access token ở localStorage để giữ phiên khi tải lại trang. Em biết đây là lựa chọn tiện cho prototype, không phải mặc định an toàn cho sản phẩm thật. Em sẽ làm màn hình như thể session có thể được thay bằng cách khác, không để phần chọn nơi lưu token rải khắp các component.

Huy: Backend có thể cấp token với thời hạn ngắn. Nếu nhóm chấp nhận localStorage ở bản thử nội bộ, em sẽ ghi nó thành quyết định tạm thời và tạo endpoint đăng xuất ở mức giao diện. Nhưng trước khi mở demo cho người khác, An cần rà lại nguy cơ script độc hại đọc token. Mình chưa có bằng chứng để nói cách này phù hợp cho production.

An: Em muốn biên bản ghi đúng chữ “tạm thời”. Ở buổi tới em sẽ trình bày test XSS trên trang hiển thị tên sản phẩm, vì dữ liệu đó đi từ backend đến giao diện. Nếu có lỗ hổng render, localStorage làm tác động lớn hơn. Em cũng đề xuất test refresh phiên và logout thật, không chỉ xóa trạng thái ở frontend. Phần này là một rủi ro đang mở.

Minh: Đồng ý. Cho **bản demo nội bộ**, nhóm tạm chọn localStorage theo đề xuất của Lan để không chặn tích hợp. Quyết định này phải được xem lại sau kiểm thử bảo mật của An; không được coi là phê duyệt dùng cho production. Huy và Lan giữ phần đọc token tập trung để khi cần thay thế không phải sửa từng màn hình. An báo kết quả trước cuộc họp 12/09.

Lan: Về tiến độ, em đã hoàn thành trang danh sách ở mức dữ liệu giả, còn luồng giỏ hàng cần endpoint trả lỗi có cấu trúc nhất quán. Nếu Huy đưa mã lỗi ổn định, em sẽ hiển thị thông báo cụ thể thay vì “có lỗi xảy ra”. Em chưa triển khai bộ lọc nâng cao; nhóm đang ưu tiên một đường đi từ xem sản phẩm đến đặt đơn thành công.

Nam: Em đặt lịch kiểm tra staging vào ngày 10/09. Docker Compose sẽ dùng cùng biến cấu hình local và staging nhưng bí mật được cấp riêng. Em sẽ chụp số kết nối và RAM khi An chạy test, rồi gửi lại Huy. Những số này giúp ta nhìn nguy cơ vận hành; hôm nay chưa có lý do để thêm PgBouncer hay một công cụ khác vào đường truy cập database.

An: Em sẽ mở rộng bộ ca test bằng hai tình huống: đơn bị rollback khi bước ghi dòng hàng thất bại và người dùng đăng xuất khi một tab khác vẫn mở. Với localStorage, em còn kiểm tra dữ liệu sản phẩm chứa thẻ HTML có bị render như script không. Kết quả test bảo mật sẽ đi vào cuộc họp 12/09 như một đầu vào cho quyết định mới, không bị gộp với báo cáo chức năng.

Minh: Mốc tiếp theo là Huy có schema và migration để Nam đưa lên staging, Lan nối một luồng giỏ hàng, An chạy lại test giao dịch và bảo mật. Mọi người cập nhật vấn đề trong cùng bảng công việc. Nếu tới ngày 12/09 còn lỗi, chúng ta sẽ nói rõ lỗi nào đã xác nhận và đề xuất nào chỉ mới xuất hiện, tránh mô tả công việc như đã hoàn thành.

## Kết luận

- Nhóm **chính thức chọn PostgreSQL** cho bản thử nghiệm; Huy triển khai schema, migration và kết nối backend. Nam hỗ trợ Docker/staging; An chạy lại test giao dịch.
- Nhóm **tạm chọn localStorage cho access token ở demo nội bộ**, chờ An kiểm thử bảo mật trước 12/09. Đây chưa phải quyết định cho production.
- Lan nối giỏ hàng với API và xử lý lỗi hết hàng; Nam đo kết nối/RAM ở staging. Chưa có quyết định dùng PgBouncer.
