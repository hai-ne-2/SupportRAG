# Meeting Full — Synthetic Dataset Audit (M8.4a)

> Phần audit bên dưới ghi nhận giai đoạn tạo corpus M8.4a. Bộ đánh giá chính thức v1.0 được chốt sau M8 tại `data/datasets/meeting_full/evaluation/cases_v1_145.jsonl` cùng `manifest_v1_145.json`: 145 câu, gồm 127 answerable và 18 unanswerable; single-fact 40, paraphrased 30, multi-hop 24, temporal 18, distractor 15, unanswerable 18. SHA-256 fixture: `72a33f38f599518c321da27c5b5b26d9fe84dd28dc4c2649556aaddcdefe8d1d`. Qrels: 341 cặp grade 2 và 174 cặp grade 1. Fixture gốc 150 câu vẫn được giữ để tái lập M8; tập 145 được lọc sau lỗi Generation, có thể gây selection bias. Corpus 30 tài liệu/228 chunks và cache embedding không thay đổi.

`meeting_full` là bộ dữ liệu **hoàn toàn giả lập** về cùng nhóm năm người phát triển ứng dụng thương mại điện tử. Đây là dữ liệu cho đánh giá RAG trên tài liệu riêng, độc lập với CSConDa. M8.4a chưa tạo câu hỏi đánh giá hoặc đo chất lượng trả lời.

## Phạm vi và cách đếm

- Transcript: `data/datasets/meeting_full/documents/`, gồm 5 bản sao nguyên byte từ `meeting_demo` và 25 cuộc họp mới từ 24/09 đến 20/11/2026.
- Ground truth: `data/datasets/meeting_full/ground_truth_timeline.md`, nằm ngoài thư mục đầu vào của KB Builder. Tài liệu có 86 dòng sự kiện, mỗi dòng trỏ đến một đoạn nguyên văn trong transcript.
- Số từ = `len(text.split())` trên toàn bộ file Markdown, gồm tiêu đề, tên người nói và kết luận. Không phải số token của E5.
- Số byte chunk = `len(chunk["text"].encode("utf-8"))`. `token_count` lấy trực tiếp từ artifact chunking E5 với cấu hình `chunk_size=256`, `chunk_overlap=32`.

## Danh sách tài liệu

| Ngày | Transcript | Chủ đề chính | Từ | Chunks |
| --- | --- | --- | ---: | ---: |
| 01/09/2026 | `2026-09-01_hop_khoi_dong.md` | Khởi động ứng dụng thương mại điện tử | 1.454 | 10 |
| 05/09/2026 | `2026-09-05_chot_co_so_du_lieu.md` | Chọn cơ sở dữ liệu và chia việc triển khai | 1.470 | 11 |
| 12/09/2026 | `2026-09-12_phat_hien_connection_pool.md` | Kiểm tra staging và connection pool | 1.392 | 11 |
| 15/09/2026 | `2026-09-15_phe_duyet_pgbouncer.md` | Duyệt giải pháp connection pool | 1.385 | 10 |
| 20/09/2026 | `2026-09-20_danh_gia_sau_trien_khai.md` | PgBouncer và truy vấn sản phẩm | 1.491 | 11 |
| 24/09/2026 | `2026-09-24_phan_tich_truy_van.md` | Phân tích danh sách sản phẩm | 1.038 | 7 |
| 28/09/2026 | `2026-09-28_ket_qua_chi_muc.md` | Chỉ mục và tìm kiếm | 1.085 | 7 |
| 01/10/2026 | `2026-10-01_don_hang_lap.md` | Request đặt đơn lặp | 1.042 | 7 |
| 04/10/2026 | `2026-10-04_duyet_idempotency.md` | Contract idempotency | 1.058 | 7 |
| 07/10/2026 | `2026-10-07_kiem_tra_ton_kho.md` | Tồn kho và lỗi giao diện | 1.062 | 7 |
| 10/10/2026 | `2026-10-10_gioi_han_dang_nhap.md` | Đề xuất giới hạn đăng nhập | 1.055 | 7 |
| 13/10/2026 | `2026-10-13_duyet_rate_limit.md` | Phê duyệt rate limiting | 1.031 | 7 |
| 16/10/2026 | `2026-10-16_khoi_phuc_du_lieu.md` | Phục hồi dữ liệu và migration | 1.007 | 7 |
| 19/10/2026 | `2026-10-19_phan_trang_san_pham.md` | Thiết kế phân trang catalog | 1.024 | 7 |
| 22/10/2026 | `2026-10-22_duyet_phan_trang.md` | Chốt phân trang catalog | 1.006 | 7 |
| 25/10/2026 | `2026-10-25_loi_cursor.md` | Hồi quy khi đổi bộ lọc | 1.024 | 7 |
| 28/10/2026 | `2026-10-28_log_va_bi_mat.md` | Log và bí mật staging | 1.040 | 7 |
| 31/10/2026 | `2026-10-31_phan_quyen_quan_tri.md` | Đề xuất quản trị | 1.028 | 7 |
| 03/11/2026 | `2026-11-03_hoan_admin.md` | Hoãn vai trò quản trị | 1.008 | 7 |
| 05/11/2026 | `2026-11-05_phong_vi_khuyen_mai.md` | Giữ phạm vi thanh toán giả lập | 1.053 | 7 |
| 07/11/2026 | `2026-11-07_timeout_dat_don.md` | Timeout và retry đặt đơn | 1.002 | 7 |
| 09/11/2026 | `2026-11-09_redis_thu_lai.md` | Xem lại Redis bằng số liệu mới | 1.046 | 7 |
| 11/11/2026 | `2026-11-11_redis_sai_gia.md` | Giá cũ trong cache thử | 1.069 | 7 |
| 13/11/2026 | `2026-11-13_redis_gioi_han.md` | Redis staging có cờ tắt | 1.037 | 7 |
| 15/11/2026 | `2026-11-15_redis_an_san_pham.md` | Sản phẩm ẩn còn trong cache | 1.041 | 7 |
| 16/11/2026 | `2026-11-16_tat_redis.md` | Quay về PostgreSQL | 1.022 | 7 |
| 17/11/2026 | `2026-11-17_hieu_nang_sau_rollback.md` | Hiệu năng sau rollback | 1.024 | 7 |
| 18/11/2026 | `2026-11-18_checklist_demo.md` | Điều kiện trình diễn | 1.023 | 7 |
| 19/11/2026 | `2026-11-19_loi_sau_dong_bang.md` | Lỗi đặt đơn sau đóng băng | 1.028 | 7 |
| 20/11/2026 | `2026-11-20_san_sang_demo.md` | Quyết định demo nội bộ | 1.019 | 7 |

## Thống kê thực đo

| Chỉ số | Giá trị |
| --- | ---: |
| Documents | 30 |
| Tổng từ | 33.064 |
| Từ/document: min / max / mean | 1.002 / 1.491 / 1.102,13 |
| Chunks và corpus records | 228 / 228 |
| Chunks/document | 25 tài liệu có 7; 2 có 10; 3 có 11 |
| Tokens/chunk: min / max / mean | 89 / 256 / 204,39 |
| UTF-8 bytes/chunk: min / max / mean | 332 / 1.351 / 1.009,18 |
| Chunks trên 1.400 byte | 0 |
| Embedding matrix | 228 × 384, float32 |
| Embedding cache | 373.450 byte, gồm `embeddings.npy`, `doc_ids.json`, `metadata.json` |
| Duplicate source SHA-256 groups / exact chunk text groups | 0 / 0 |

KB được lưu tại `data/runtime/knowledge_bases/meeting_full/`, cache tại `data/runtime/cache/knowledge_bases/meeting_full/` và đều bị Git ignore. `load_knowledge_base("meeting_full")` đã validation thành công; toàn bộ 30 document IDs và 228 chunk/corpus IDs duy nhất. Ground truth không xuất hiện trong manifest hoặc corpus. Tái build cùng input vào thư mục tạm cho ra ba JSONL artifact giống hệt từng byte.

Đo trên CPU tại môi trường local này: build KB vào thư mục tạm **6,091 s**; lần encode E5 đầu tiên **10,323 s**, nạp model **7,313 s**, tổng workflow **18,077 s**. Lần chạy lại báo cache hit, **0 s inference**, tổng **0,431 s** (bao gồm kiểm chứng checkpoint). Thời gian là một lần đo, không phải p50/p95; build time được đo ở lần tái build vào temporary directory sau khi KB chính đã tạo.

## Kiểm tra nội dung và giới hạn

- Năm transcript gốc trong `meeting_full` khớp byte với `meeting_demo`; SHA-256 của meeting_demo và CSConDa trước/sau không đổi.
- Tất cả 30 file có ngày, năm vai trò, phần thảo luận, kết luận và nhãn synthetic. Không có transcript trùng byte hoặc đoạn hội thoại dài trùng nguyên văn giữa các file.
- Ground truth có 86 dòng trỏ đúng file và chứa đoạn bằng chứng nguyên văn. Chuỗi quyết định chính: PostgreSQL đề xuất rồi duyệt; PgBouncer đề xuất, duyệt và triển khai; localStorage bị thay bởi cookie; Redis bị từ chối, thử lại có điều kiện, bật giới hạn rồi tắt khi phát hiện sản phẩm ẩn còn xuất hiện. Các mốc chi tiết nằm trong ground truth.
- Đây là biên bản **synthetic**, không phải dữ liệu sản phẩm thật hoặc bằng chứng hiệu năng thực tế. Hai mươi lăm transcript mới được xây từ dàn ý có cấu trúc, nên nhịp đối thoại và độ dài khá đều; cần biên tập thủ công thêm nếu muốn dùng để kiểm tra khả năng chịu biến thể văn phong. Đối chiếu evidence là kiểm tra chuỗi nguyên văn và rà soát mốc chính, chưa phải chấm ngữ nghĩa độc lập cho mọi phát biểu.
- Tại thời điểm M8.4a chưa có câu hỏi đánh giá, qrels, kết quả Retrieval hoặc Answer Quality trên `meeting_full`; các phần này được bổ sung ở những bước M8 sau.
