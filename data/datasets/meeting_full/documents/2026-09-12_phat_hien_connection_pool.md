# Cuộc họp 3 — Kiểm tra staging và vấn đề connection pool

**Ngày họp:** 12/09/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: PostgreSQL đã được chọn ngày 05/09 và Huy đã đưa migration đầu tiên lên staging. Hôm nay mình không chọn lại database từ đầu. Mình muốn xem dữ liệu đo được khi An chạy test, rồi xác định lỗi thuộc ứng dụng hay cấu hình môi trường. Ngoài ra, An có kết quả kiểm thử cách lưu token của bản demo; hai việc này cần quyết định riêng.

Huy: Schema sản phẩm, người dùng và đơn đã chạy trên staging với dữ liệu giả. Test đặt đơn đồng thời vẫn giữ đúng tồn kho, nhưng khi An tăng số request, một số request chờ rất lâu trước khi bắt đầu truy vấn. Em kiểm tra log backend thì thấy nhiều kết nối mới được mở gần cùng lúc. Em chưa kết luận là PostgreSQL không đáp ứng nổi; có thể backend đang mở nhiều kết nối hơn mình dự định.

Nam: Em thấy cảnh báo chạm ngưỡng kết nối của staging trong đợt test ngày 10/09. Cấu hình mỗi worker backend có pool riêng; khi nhân số worker với số kết nối tối đa của một pool, tổng số lớn hơn mức staging cho phép. Có request bị từ chối mở kết nối, và thời gian chờ tăng trước cả khi câu truy vấn chạy. Đây là vấn đề connection pool đã quan sát được, nhưng nguyên nhân cụ thể vẫn cần Huy kiểm tra vòng đời session.

An: Em có log thời điểm bắt đầu và kết thúc của từng ca, nhưng không lưu nội dung đơn thật. Khi giảm số request, lỗi biến mất; khi lặp lại cùng tải, lỗi xuất hiện trở lại. Em đề nghị ghi riêng lỗi “không mở được kết nối” với lỗi “truy vấn chậm”. Nếu gộp hai loại, lần sau thêm proxy hoặc chỉ mục sẽ không biết thứ nào tác động.

Huy: Em sẽ rà lại chỗ đóng session trong đường đặt đơn và kiểm tra có rò rỉ khi rollback không. Đồng thời em giảm số kết nối tối đa của mỗi pool trong cấu hình staging để thử. Em muốn xem số kết nối thực tế sau điều chỉnh trước khi thêm thành phần mới. Bản local không tái hiện vì máy em chỉ chạy một worker, nên các test trên laptop không đủ để đóng vấn đề.

Nam: Em **đề xuất thử PgBouncer** trước PostgreSQL để điều tiết kết nối, nhất là khi nhiều worker mở pool riêng. Em có thể dựng một proof of concept trên môi trường giả lập, so số request lỗi, độ trễ chờ kết nối và tài nguyên. Nhưng em chưa muốn chuyển lưu lượng staging qua PgBouncer ngay hôm nay; cấu hình sai có thể làm luồng giao dịch khó chẩn đoán hơn.

Minh: Nhóm ghi nhận đề xuất của Nam nhưng **chưa phê duyệt PgBouncer**. Nam làm thử nghiệm tách biệt, Huy kiểm tra app pool và session, An giữ kịch bản tải cố định. Chúng ta sẽ xem kết quả ngày 15/09 rồi quyết định. Không ai ghi trong bảng tiến độ rằng PgBouncer đã được triển khai, vì hiện tại đó mới là một lựa chọn đang khảo sát.

Lan: Trong lúc hai bạn kiểm tra backend, em đã nối trang giỏ hàng với API. Khi server trả hết hàng, giao diện cập nhật lại số lượng và giải thích vì sao đơn không được xác nhận. Tuy nhiên, em đang giữ token trong localStorage đúng theo quyết định tạm ngày 05/09. Em muốn nghe An trình bày kiểm thử bảo mật trước khi đóng phần đăng nhập.

An: Em thử dữ liệu tên sản phẩm có ký tự HTML và thấy một đường render cũ trong trang gợi ý chưa escape đúng. Em đã báo Lan sửa đường render đó. Nguy cơ là nếu script chạy trên trình duyệt, token trong localStorage có thể bị đọc. Em không nói mọi hình thức dùng cookie tự động an toàn, nhưng rõ ràng quyết định tạm thời cần được xem lại trước khi mở demo cho người dùng ngoài nhóm.

Huy: Em đề xuất chuyển access token sang cookie HttpOnly, Secure trên HTTPS staging và SameSite=Lax. Backend sẽ quản lý endpoint làm mới phiên và đăng xuất; Lan không phải đọc token từ JavaScript nữa. Tuy nhiên, cookie kéo theo việc An cần kiểm tra CSRF cho các request thay đổi trạng thái. Em sẽ gửi contract mới để Lan sửa lớp gọi API tập trung, không sửa từng màn hình.

Lan: Em đồng ý thay. Phần đăng nhập của em đang gọi qua một module chung, nên chuyển sang gửi cookie sẽ không ảnh hưởng đến bố cục. Em sẽ xóa đoạn đọc localStorage và xử lý lại trạng thái phiên khi tải trang. Đường render tên sản phẩm sai sẽ được sửa và em muốn An kiểm tra lại bằng payload giả lập sau khi build mới lên staging.

Minh: Vậy nhóm **thay quyết định tạm ngày 05/09**: không lưu access token ở localStorage nữa; dùng cookie HttpOnly theo đề xuất của Huy cho bản demo tiếp theo. Huy triển khai backend và cấu hình HTTPS, Lan đổi frontend, An kiểm tra CSRF cùng XSS trước khi coi việc này xong. Ghi rõ đây là thay đổi quyết định, không phải hai phương án cùng đang được triển khai.

An: Em sẽ đánh dấu test bảo mật “đang mở” đến khi bản mới có trên staging. Ngoài CSRF, em kiểm tra logout ở hai tab và cookie hết hạn. Phần giao dịch đơn vẫn đạt ở tải thấp, nhưng lỗi kết nối ở tải cao chưa được giải quyết. Em không muốn ghi “kiểm thử hoàn tất” chỉ vì một màn hình đã chạy được.

Nam: Về Docker, healthcheck database đã giúp em tách lỗi khởi động khỏi lỗi khi tải tăng. Em sẽ thêm chỉ số kết nối hiện tại và số request bị từ chối vào dashboard staging. Em cũng kiểm tra lại giới hạn file log để không đầy đĩa sau nhiều đợt tải. Các con số đo sẽ kèm cấu hình worker và pool, vì chỉ ghi “đã nhanh hơn” thì lần sau không tái lập được.

Huy: Em còn thấy truy vấn danh sách sản phẩm ổn trong bộ dữ liệu giả nhỏ; mình chưa nên suy ra nó sẽ luôn ổn khi catalog tăng. Em sẽ lưu truy vấn và kế hoạch kiểm tra chỉ mục cho giai đoạn sau. Hiện việc khẩn cấp hơn là đóng session đúng và giảm lỗi chờ kết nối. Em muốn Nam đừng thay quá nhiều biến một lúc trong thử nghiệm PgBouncer, để biết điều gì tạo khác biệt.

Lan: Em có thể dùng khoảng thời gian này để hoàn thiện trạng thái loading và trang rỗng. Với người dùng, một request chờ kết nối cũng chỉ trông như trang đang quay; em sẽ cho thông báo sau ngưỡng chờ hợp lý, không hứa rằng việc thêm PgBouncer chắc chắn giải quyết mọi trường hợp chậm. An giúp em kiểm tra ngôn ngữ thông báo lỗi dễ hiểu.

Minh: Trước cuộc họp 15/09, Nam đem kết quả proof of concept PgBouncer, Huy đem kết quả rà session và cấu hình pool, An đem bảng so sánh cùng một kịch bản tải. Lan gửi bản frontend bỏ localStorage để An kiểm tra lại. Quyết định PgBouncer chỉ được đưa ra sau khi xem cả lợi ích lẫn chi phí vận hành; hiện trạng vẫn là PostgreSQL trực tiếp trên staging.

## Kết luận

- Staging đã gặp vấn đề connection pool khi tải tăng. Huy kiểm tra session và kích thước pool; An giữ kịch bản test cố định.
- Nam **đề xuất và thử PgBouncer**, nhưng nhóm **chưa phê duyệt hoặc triển khai chính thức**. Dự kiến xem kết quả ngày 15/09.
- Quyết định tạm dùng localStorage ngày 05/09 bị **thay thế** bằng cookie HttpOnly/Secure/SameSite=Lax cho bản demo tiếp theo. Huy sửa backend, Lan sửa frontend, An kiểm tra XSS/CSRF.
