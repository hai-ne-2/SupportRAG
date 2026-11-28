# Cuộc họp 5 — Đánh giá PgBouncer và truy vấn sản phẩm

**Ngày họp:** 20/09/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Ngày 15/09 nhóm phê duyệt PgBouncer cho staging và giao Nam triển khai. Hôm nay mình xem việc triển khai thực tế đã đạt điều kiện nghiệm thu chưa, rồi bàn về vấn đề mới nếu có. Đừng lấy việc một trang tải chậm làm bằng chứng rằng PgBouncer thất bại; cần tách thời gian chờ kết nối, thời gian truy vấn và thời gian render của frontend.

Nam: Em đã đưa PgBouncer vào đường kết nối trên staging sau khi lưu cấu hình cũ để có thể quay lại. Healthcheck chạy, số kết nối vào PostgreSQL thấp hơn khi nhiều worker backend cùng hoạt động. Trong kịch bản tải An dùng trước đây, em không thấy request nào bị từ chối vì hết kết nối. Em cũng thử khởi động lại container PgBouncer theo quy trình; dịch vụ phục hồi và log có mốc thời gian rõ.

An: Em chạy lại ca đặt đơn đồng thời, rollback khi ghi dòng hàng lỗi và đăng nhập sau khi container phục hồi. Những ca này đạt ở phạm vi bộ dữ liệu giả và mức tải đã định. Em không coi đó là chứng minh hệ thống chịu tải vô hạn. Báo cáo ghi riêng số lỗi mở kết nối là không trong các lượt vừa chạy, còn một số request danh sách sản phẩm vẫn mất nhiều thời gian.

Huy: Em xác nhận session backend đã được đóng ở đường lỗi và luồng giao dịch qua PgBouncer không tạo đơn dở dang trong test. Vấn đề còn lại nằm ở truy vấn danh sách sản phẩm khi tập dữ liệu giả được mở rộng để gần demo hơn. Em thấy thời gian thực thi SQL tăng, dù thời gian chờ lấy kết nối ổn định. Đây là một loại chậm khác với lỗi connection pool ngày 12/09.

Lan: Người dùng nhìn thấy danh sách sản phẩm hiện muộn hơn, đặc biệt khi nhập một từ khóa phổ biến rồi đổi danh mục. Trang giỏ hàng và đăng nhập không có dấu hiệu tương tự trong lần thử của em. Em đã thêm trạng thái loading để người dùng biết request đang xử lý, nhưng loading không giải quyết nguyên nhân. Em muốn có một ngưỡng đo thống nhất trước khi chúng ta tuyên bố giao diện đủ mượt cho demo.

Minh: Vậy có thể ghi PgBouncer đã triển khai trên staging và đạt các ca xác nhận hiện có. Truy vấn sản phẩm chậm là vấn đề mới, không nên mô tả là quyết định cũ bị đảo ngược. Huy có hướng xử lý gì? Mình sẽ nghe đề xuất rồi xem dữ liệu cần thu thêm, giống cách đã làm khi chọn PostgreSQL và phê duyệt PgBouncer.

Huy: Em **đề xuất khảo sát Redis** để cache kết quả danh sách sản phẩm được hỏi nhiều. Nếu cùng một bộ lọc được gửi liên tục, cache có thể giảm lượt đọc database. Nhưng hiện em chưa đo tỷ lệ lặp query và chưa rõ lúc đổi giá hoặc tồn kho phải làm mới cache ra sao. Nếu bật Redis ngay, người dùng có thể thấy giá cũ. Em muốn thử giải thích truy vấn và chỉ mục trước.

An: Em phản đối việc gọi Redis là giải pháp đã chọn khi chưa có quy tắc vô hiệu hóa cache. Test quan trọng là thay giá, ẩn sản phẩm và đặt đơn cuối cùng; nếu danh sách còn dữ liệu cũ, lỗi nghiệp vụ có thể khó nhận ra hơn vài giây chậm. Em sẽ chuẩn bị bộ ca so sánh trước và sau tối ưu, nhưng không viết test theo giả định Redis chắc chắn được đưa vào hệ thống.

Nam: Vận hành một Redis mới cũng cần giám sát, cấu hình bộ nhớ và kế hoạch khi dịch vụ không sẵn sàng. PgBouncer hiện xử lý kết nối, không có chức năng cache sản phẩm; không nên gộp hai vấn đề. Em đề nghị Huy lấy execution plan của truy vấn chậm, kiểm tra chỉ mục và phân trang trước. Nếu sau đó Redis vẫn đáng thử, em có thể dựng môi trường thử riêng mà không thêm nó vào staging chính thức.

Huy: Em đã nhìn sơ truy vấn và thấy phần lọc danh mục kết hợp sắp xếp theo thời gian tạo có thể chưa dùng chỉ mục phù hợp. Em cần số liệu từ execution plan để biết thời gian nằm ở quét bảng, sắp xếp hay lấy nhiều dòng. Em cũng cần kiểm tra frontend có gửi nhiều request khi người dùng gõ nhanh không, vì nhiều request hợp lệ vẫn tạo tải không cần thiết.

Lan: Em thấy mỗi ký tự trong ô tìm kiếm đang phát một request; em có thể thêm debounce và hủy request cũ khi từ khóa đổi. Việc này là cải thiện ở frontend, không thay thế điều tra SQL. Em sẽ đo số request của cùng thao tác trước và sau thay đổi, rồi gửi An kiểm tra để tránh lỗi kết quả cũ hiển thị đè kết quả mới.

Minh: Nhóm thống nhất **chưa phê duyệt Redis**. Đề xuất của Huy được ghi trong danh sách cần đánh giá; chưa giao Nam triển khai và chưa thêm Redis vào môi trường chính. Trước cuộc họp tiếp theo, Huy lấy execution plan và thử chỉ mục hoặc phân trang trên dữ liệu giả, Lan đo tác động của debounce, An giữ cùng kịch bản so sánh. Chỉ sau khi xem kết quả và rủi ro dữ liệu cũ mới quyết định tiếp.

An: Em đã kiểm tra lại phần phiên đăng nhập sau khi thay localStorage bằng cookie. Trong bộ ca hiện có, đăng xuất ở tab thứ hai làm phiên cũ không còn dùng được, còn request đổi giỏ thiếu bảo vệ CSRF bị từ chối. Em chưa tìm thấy hồi quy do PgBouncer ở phần này. Tuy nhiên, em vẫn muốn giữ test đó trong mỗi lần backend đổi cấu hình, vì một cải thiện vận hành không được phá luồng người dùng.

Nam: Em sẽ khóa lại phiên bản cấu hình PgBouncer đã qua kiểm thử, ghi số worker, giới hạn pool và cách quay lại nếu cảnh báo tăng. Em chưa xóa đường kết nối trực tiếp khỏi hướng dẫn sự cố. Dashboard mới phân biệt hàng chờ trước PgBouncer và thời gian SQL, để khi sản phẩm chậm cả nhóm không nhầm thành lỗi hết kết nối. Em sẽ không tạo container Redis khi chưa có quyết định.

Lan: Màn hình sản phẩm hiện có tìm theo tên, lọc danh mục cơ bản và giỏ hàng. Bộ lọc nhiều tầng vẫn chưa thuộc bản demo; em sẽ không lén thêm chỉ để che việc truy vấn chậm. Em đã sửa ảnh placeholder và thông báo hết hàng. Em muốn buổi demo có một tập sản phẩm giả cố định để An tái hiện được hành vi, không đổi dữ liệu giữa lúc hai người đang đo.

Huy: Em sẽ lưu ba thứ cho lần đánh giá sau: câu SQL mẫu, execution plan và số dòng của tập sản phẩm giả. Nếu thêm chỉ mục, em đo lại cả thời gian ghi và đọc, vì một tối ưu chỉ cho trang danh sách cũng có chi phí. Em vẫn để Redis ở mức đề xuất. Nếu có kết quả chứng minh cần cache, em sẽ đưa phương án làm mới dữ liệu cho An phản biện trước khi xin phê duyệt.

Minh: Tóm lại, PgBouncer đã đi từ đề xuất ngày 12/09, phê duyệt ngày 15/09 tới triển khai và kiểm tra trên staging hôm nay. PostgreSQL vẫn là database đã chọn từ ngày 05/09. Redis là ý tưởng mới để khảo sát, chưa có quyết định triển khai. Mọi người cập nhật bảng tiến độ bằng đúng các trạng thái này; điều đó giúp người đọc biên bản sau này không nhầm đề xuất với sản phẩm đã chạy.

## Kết luận

- Nam đã triển khai PgBouncer trên staging; An và Huy xác nhận các ca kết nối, giao dịch và phục hồi hiện có đạt ở mức tải thử. Chưa có tuyên bố về production hoặc tải không giới hạn.
- Truy vấn danh sách sản phẩm chậm trên tập dữ liệu giả mở rộng là vấn đề mới, tách biệt với connection pool.
- Huy **đề xuất khảo sát Redis nhưng nhóm chưa phê duyệt**. Huy đo execution plan/chỉ mục/phân trang, Lan thử debounce, An giữ kịch bản so sánh; Nam chưa triển khai Redis.
