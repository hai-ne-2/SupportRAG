# Cuộc họp 4 — Duyệt giải pháp connection pool

**Ngày họp:** 15/09/2026  
**Thành viên tham gia:** Minh (Project Manager), Huy (Backend Developer), Lan (Frontend Developer), Nam (DevOps Engineer), An (QA Engineer).  
**Dữ liệu:** Transcript hoàn toàn giả lập cho SupportRAG; không ghi lại cuộc họp thật.

## Nội dung thảo luận

Minh: Ngày 12/09 chúng ta xác nhận có lỗi connection pool trên staging. Nam mới đề xuất PgBouncer, chưa được duyệt. Hôm nay nhóm xem thử nghiệm của Nam, kết quả sửa session của Huy và xác nhận của An trước khi quyết định. Em cũng muốn biết việc chuyển token khỏi localStorage đang ở trạng thái nào, để một vấn đề bảo mật không bị che bởi cuộc tranh luận về database.

Huy: Em đã tìm thấy một đường trả lỗi không đóng session đúng lúc sau khi ghi đơn thất bại. Em sửa đường đó và giảm mức tối đa của pool ứng dụng theo số worker thực tế. Lỗi giảm, nhưng ở kịch bản tải An đã thống nhất vẫn có request chờ mở kết nối quá lâu. Điều này cho thấy sửa app là cần, song chưa giải quyết hết áp lực kết nối trên môi trường staging.

Nam: Em dựng proof of concept PgBouncer trong một môi trường riêng với bản sao dữ liệu giả. Cùng số worker và cùng kịch bản tải, số request bị từ chối kết nối giảm về không trong ba lượt chạy, còn thời gian chờ kết nối giảm rõ. Em không gộp kết quả này với thời gian truy vấn SQL; truy vấn đọc sản phẩm gần như giữ nguyên. PgBouncer giúp điều tiết kết nối, không tự sửa câu truy vấn kém.

An: Em kiểm tra log và cấu hình cho cả hai nhánh: PostgreSQL trực tiếp sau khi Huy sửa session, và PostgreSQL qua PgBouncer. Ba lượt chạy có cùng tập sản phẩm giả, cùng tải và cùng giới hạn thời gian. Em xác nhận nhánh qua PgBouncer không phát sinh lỗi mở kết nối trong các lượt đó. Tuy nhiên, test này chưa bao phủ việc mất mạng giữa phiên giao dịch hoặc tải cao hơn nhiều lần.

Huy: Em kiểm tra đường tạo đơn có giao dịch, rollback và truy vấn chuẩn bị. Một cấu hình pooling ban đầu làm ca giao dịch thất bại khi dùng lại kết nối; Nam đã chỉnh cấu hình thử nghiệm và em chạy lại toàn bộ ca đặt đơn. Em muốn những thông số đó được lưu cùng hướng dẫn vận hành, không chỉ ghi tên PgBouncer, vì chạy sai chế độ pooling có thể làm lỗi khó phát hiện.

Nam: Em đồng ý. Bản đề xuất cuối dùng cấu hình mà Huy và An vừa xác nhận, có healthcheck riêng và ngưỡng cảnh báo số kết nối. Em sẽ lưu file cấu hình mẫu không chứa bí mật; mật khẩu vẫn lấy từ môi trường cục bộ. Nếu nhóm duyệt, em sẽ triển khai lên staging theo từng bước, giữ cách kết nối trực tiếp để quay lại nhanh khi ca giao dịch lỗi.

Minh: Có ai phản đối việc dùng PgBouncer cho staging của bản demo sau các phép thử này không? Mình chỉ phê duyệt phạm vi đã kiểm chứng. Không diễn giải thử nghiệm nhỏ thành cam kết chịu mọi mức tải hoặc thành quyết định áp dụng cho hệ thống production chưa tồn tại. Cần một người sở hữu cấu hình, một người kiểm tra luồng nghiệp vụ và một điều kiện để quay lại cấu hình cũ.

An: Em đồng ý nếu sau khi triển khai Nam chạy lại ca đặt đơn đồng thời, rollback và khởi động lại container. Em muốn biết điểm nào là “triển khai xong” thay vì chỉ thấy container có trạng thái healthy. Nếu request đặt đơn lỗi hoặc số kết nối vượt ngưỡng, Nam phải quay lại kết nối trực tiếp rồi nhóm phân tích, không cố giữ PgBouncer bằng mọi giá.

Minh: Nhóm **chính thức phê duyệt PgBouncer cho staging**. Quyết định này thay trạng thái “mới đề xuất, chưa duyệt” ngày 12/09. **Nam chịu trách nhiệm triển khai**, ghi cấu hình và phương án quay lại. Huy hỗ trợ kiểm tra giao dịch qua pool, An chạy bộ ca xác nhận. Chúng ta chưa nói đã hoàn thành triển khai hôm nay; ngày 20/09 sẽ xem kết quả sau khi Nam thực hiện.

Nam: Em nhận việc. Em sẽ triển khai khi mọi người không chạy test khác để log dễ đọc, rồi cùng An thử lại. Em đặt cảnh báo số kết nối ứng dụng và số kết nối tới PostgreSQL ở hai vị trí riêng. Nếu chỉ nhìn một phía, ta có thể tưởng mọi thứ ổn trong khi hàng đợi trước PgBouncer tăng. Em sẽ lưu mốc cấu hình để có thể so với đợt thử nghiệm.

Lan: Về frontend, bản mới đã bỏ chỗ đọc token từ localStorage. Giao diện vẫn hiển thị tên người dùng sau khi tải lại trang nhờ endpoint kiểm tra phiên. Em đã sửa đường render tên sản phẩm mà An báo. Một số trạng thái loading khi staging chậm vẫn cần tinh chỉnh, nhưng em không muốn giao diện che hoàn toàn lỗi backend; thông báo lỗi giữ mã tham chiếu để nhóm tra log.

An: Em đã chạy lại payload HTML giả lập trên đường render mới; không còn thực thi script trong ca đã biết. Cookie HttpOnly và Secure xuất hiện đúng trên staging HTTPS, luồng đăng xuất ở hai tab hoạt động trong bộ test hiện có. Em cũng chạy ca CSRF cơ bản cho request đổi giỏ hàng; backend từ chối request thiếu cơ chế bảo vệ đã thống nhất. Điều này xác nhận thay đổi đăng nhập ngày 12/09 ở phạm vi test hiện tại, không chứng minh an toàn tuyệt đối.

Huy: Em đã cập nhật contract lỗi cho Lan: hết hàng, phiên hết hạn và dữ liệu đơn sai có mã riêng. Backend vẫn tính tổng tiền từ sản phẩm trong database. Với token qua cookie, em không đưa token vào JSON response nữa. Em sẽ theo dõi lỗi phiên hết hạn sau khi Nam đổi đường kết nối database, vì request kiểm tra phiên cũng đọc thông tin người dùng.

An: Em sẽ tách báo cáo theo luồng: đặt đơn, đăng nhập và tìm sản phẩm. Với PgBouncer, em ghi thời gian chờ kết nối và số lỗi, không lấy thời gian tải cả trang làm bằng chứng duy nhất. Với frontend, em ghi từng trường hợp chưa đạt và mức ảnh hưởng. Nếu phát hiện truy vấn sản phẩm chậm sau khi thêm nhiều dữ liệu, mình sẽ phân loại riêng với lỗi kết nối đã xử lý.

Nam: Em nhắc lại phạm vi triển khai: staging, dữ liệu giả, có cách quay lại. Em sẽ không đẩy cấu hình production hoặc thay đổi checkpoint nào của các phần RAG trong repository. Ngày 20/09 em mang kết quả đo sau triển khai, bao gồm trường hợp khởi động lại container. Nếu có sự cố ở giữa, em báo ngay để Huy và An cùng xác nhận, không đợi tới cuộc họp sau.

Minh: Vậy kế hoạch đã rõ. Nam triển khai PgBouncer, Huy xác nhận giao dịch và backend, An kiểm thử sau triển khai, Lan chuẩn bị luồng demo và xử lý thông báo lỗi. Đừng dùng chữ “hoàn tất” cho PgBouncer cho đến khi có kết quả từ staging. Hôm nay chỉ chốt phê duyệt và phân công; trạng thái hoạt động thực tế sẽ được ghi trong biên bản ngày 20/09.

## Kết luận

- Thử nghiệm PgBouncer trong môi trường riêng thành công ở kịch bản tải đã thống nhất. Nhóm **phê duyệt dùng PgBouncer trên staging** và **giao Nam triển khai**, có phương án quay lại; kết quả sau triển khai chờ ngày 20/09.
- Huy đã sửa đường không đóng session và giảm pool ứng dụng; An xác nhận lại các ca giao dịch trong phạm vi thử nghiệm.
- Thay đổi từ localStorage sang cookie HttpOnly/Secure/SameSite=Lax đã có trên staging và qua các ca XSS/CSRF cơ bản. Lan tiếp tục hoàn thiện giao diện demo, chưa làm bộ lọc nâng cao.
