# Cuộc họp 1 — Khởi động ứng dụng thương mại điện tử

**Ngày họp:** 01/09/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Hôm nay mình muốn chốt phạm vi của bản thử nghiệm trước khi mọi người đi quá sâu vào công nghệ. Luồng cần trình diễn là xem sản phẩm, thêm vào giỏ, đăng nhập và đặt đơn. Thanh toán sẽ được giả lập bằng trạng thái đơn hàng; chúng ta chưa nối cổng thanh toán. Nếu có việc phát sinh, hãy ghi thành vấn đề riêng thay vì âm thầm đưa vào bản đầu.

Lan: Em đã phác thảo trang danh sách sản phẩm. Người dùng sẽ lọc theo danh mục và mức giá, nhưng em chưa muốn làm bộ lọc nhiều tầng khi API chưa rõ. Ở màn hình điện thoại, ô tìm kiếm và nút giỏ hàng chiếm khá nhiều chỗ. Em sẽ đưa hai phương án bố cục để cả nhóm xem trước, không xem bản phác thảo hôm nay là giao diện cuối.

Huy: Với dữ liệu sản phẩm, đơn hàng và người dùng, em đề xuất PostgreSQL. Các quan hệ giữa đơn và dòng sản phẩm sẽ dễ kiểm soát hơn khi có khóa ngoại và giao dịch. Em chưa nói PostgreSQL chắc chắn tốt hơn mọi lựa chọn; em muốn so với MySQL ở những thao tác nhóm thực sự cần, đặc biệt là cập nhật tồn kho đồng thời lúc đặt đơn.

Nam: Nếu chọn PostgreSQL thì em có thể dựng container local khá nhanh. Nhưng một file Docker Compose cho máy phát triển không chứng minh được hành vi trên môi trường staging. Mình cần biết giới hạn kết nối và cách ứng dụng đóng kết nối khi request lỗi. Em muốn Huy ghi rõ số tiến trình backend dự kiến, còn em sẽ đo tài nguyên của máy staging trước khi đề xuất cấu hình.

An: Em nghe thấy một đề xuất, chưa nghe thấy quyết định. Cho phần kiểm thử, em cần đánh dấu rõ trạng thái này, vì nếu em viết kế hoạch dựa trên PostgreSQL rồi ngày mai nhóm đổi ý thì các ca setup sẽ phải làm lại. Em cũng muốn một bộ dữ liệu sản phẩm giả, không dùng thông tin khách hàng hay đơn hàng thật trong môi trường demo.

Minh: Đúng. Hôm nay **chưa chọn cơ sở dữ liệu**. Huy chuẩn bị một bảng so sánh PostgreSQL và MySQL, kèm thử nghiệm nhỏ về tạo đơn và rollback, để buổi sau chúng ta quyết định. Nam chuẩn bị môi trường container có thể thay biến kết nối mà không khóa cứng vào một nhà cung cấp. An ghi lại tiêu chí nghiệm thu, Lan tiếp tục thiết kế với dữ liệu giả.

Huy: Em cần thống nhất một chuyện khác: đăng nhập ở bản đầu sẽ ra sao? Em có thể làm email và mật khẩu trước, rồi để luồng xác minh email cho bản sau. Nếu ngay lập tức thêm đăng nhập qua mạng xã hội, thời gian tích hợp và kiểm thử sẽ tăng. Em chưa muốn khóa giải pháp token cho frontend vì mình còn phải xem yêu cầu bảo mật.

Lan: Em đồng ý với email và mật khẩu cho bản trình diễn. Về giao diện, lỗi đăng nhập phải dễ hiểu: email sai định dạng, mật khẩu thiếu và tài khoản chưa tồn tại là ba tình huống khác nhau. Em có thể mô phỏng các trạng thái này bằng dữ liệu giả trước khi endpoint hoạt động. Khi API ổn định, em sẽ nối màn hình mà không phải đổi toàn bộ bố cục.

An: Em sẽ có ca đăng nhập sai nhiều lần, ca phiên hết hạn và ca người dùng mở hai tab. Nhóm đừng trả về thông báo làm lộ rằng một email cụ thể đã đăng ký hay chưa nếu không cần thiết. Hôm nay em chỉ ghi nhận hướng làm email và mật khẩu; cơ chế lưu phiên và cách xử lý xác minh email vẫn cần một quyết định kỹ thuật riêng.

Nam: Về Docker, em sẽ chuẩn bị một môi trường chạy backend, frontend và một dịch vụ dữ liệu thay thế được. File cấu hình mẫu chỉ chứa giá trị giả. Mật khẩu và khóa ký token sẽ lấy từ biến môi trường cục bộ, không có trong repository. Em cũng muốn container có healthcheck đơn giản, để khi một dịch vụ chưa sẵn sàng thì nhóm biết lỗi ở đâu thay vì đoán.

Minh: Mình cần nhìn tiến độ hàng ngày bằng những đầu việc có thể kiểm chứng. Huy đừng ghi “nghiên cứu database” chung chung; hãy ghi kết quả so sánh và một script thử giao dịch. Lan đưa ảnh chụp hai bố cục. Nam đưa lệnh chạy môi trường local. An đưa danh sách tình huống kiểm thử ưu tiên. Buổi sau mỗi người trình bày thứ có thể mở ra xem.

An: Sản phẩm thiếu ảnh, giá bằng không do lỗi dữ liệu, và danh mục rỗng đều cần trạng thái riêng. Em sẽ không biến mọi tình huống thành lỗi chặn phát hành; trước mắt mình phân loại lỗi làm hỏng đặt đơn với vấn đề trình bày. Riêng tổng tiền đơn hàng cần được backend tính lại, không tin số tiền mà trình duyệt gửi lên.

Huy: Em sẽ đặt kiểm tra giá và tồn kho ở backend. Nếu hai người mua món cuối cùng gần cùng lúc, giao dịch phải đảm bảo chỉ một đơn được xác nhận. Đây cũng là ca em muốn dùng để so sánh database, thay vì chỉ chạy câu truy vấn đọc đơn giản. Em sẽ gửi đầu vào và tiêu chí đo cho An để cùng nhìn kết quả.

Minh: Lịch trình dự kiến là chốt database ở cuộc họp ngày 05/09, sau đó Huy mới tạo schema chính thức. Trước ngày đó mọi bản vẽ dữ liệu chỉ là nháp. Chúng ta có thể làm song song giao diện và danh sách test, nhưng không cần tranh luận quá lâu về tên từng cột hôm nay. Nếu phát hiện rủi ro mới, nhắn vào nhóm và gắn người chịu trách nhiệm.

Lan: Với trang sản phẩm, em sẽ dùng mã sản phẩm giả nhất quán giữa mock và API. Nếu sau này Huy đổi tên trường, em cần biết trước ít nhất một ngày để sửa màn hình và test. Em đề xuất hai bên chia sẻ một ví dụ JSON cho sản phẩm, giỏ hàng và đơn; ví dụ đó là hợp đồng làm việc, không phải bản ghi khách hàng thật.

Huy: Em nhận làm ba JSON mẫu. Phần sản phẩm có tên, giá, số lượng khả dụng và trạng thái hiển thị. Phần đơn phải có dòng hàng và tổng tiền do server tính. Em sẽ chưa thêm mã giảm giá vì luật áp dụng khuyến mãi chưa được xác định; nếu tự nghĩ ra luật, An sẽ phải kiểm thử một thứ chưa được yêu cầu.

An: Em sẽ tạo checklist cho demo: đăng nhập, xem danh sách, đặt một đơn hợp lệ, từ chối đơn vượt tồn kho và phục hồi khi backend trả lỗi. Em cũng muốn ghi thời điểm của từng quyết định vào biên bản. Câu hỏi “đã đề xuất hay đã phê duyệt?” sẽ xuất hiện nhiều, nhất là khi nhóm bắt đầu đổi cấu hình vận hành.

Minh: Mọi người đồng ý giữ cuộc họp sau tập trung vào lựa chọn dữ liệu và kế hoạch triển khai nhé. Các công việc giao diện, Docker và test vẫn tiếp tục, nhưng không ai được ghi PostgreSQL là quyết định của nhóm sau buổi hôm nay. Huy mang kết quả thử nghiệm, Nam mang thông số môi trường, còn Lan và An nêu các điểm ảnh hưởng tới người dùng.

## Kết luận

- PostgreSQL mới là **đề xuất của Huy**, chưa được nhóm phê duyệt. Huy so sánh với MySQL và thử thao tác tạo đơn/rollback trước cuộc họp 05/09.
- Lan chuẩn bị hai bố cục trang sản phẩm và JSON mẫu được Huy cung cấp; Nam chuẩn bị Docker Compose local và kiểm tra staging; An lập checklist kiểm thử bằng dữ liệu giả.
- Phạm vi bản đầu gồm xem sản phẩm, giỏ hàng, email/mật khẩu và đặt đơn với thanh toán giả lập. Cơ chế lưu phiên, database và các tính năng ngoài phạm vi vẫn chưa được chốt.
