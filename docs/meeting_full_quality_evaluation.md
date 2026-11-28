# M8.5 — Đánh giá chất lượng câu trả lời trên `meeting_full`

> Báo cáo lịch sử tại thời điểm kết thúc M8. Cohort `quality_145_v1` nay là fixture đánh giá chính thức v1.0 tại `data/datasets/meeting_full/evaluation/cases_v1_145.jsonl` (SHA-256 `72a33f38f599518c321da27c5b5b26d9fe84dd28dc4c2649556aaddcdefe8d1d`). Phần “Trạng thái kết thúc M8” không mô tả các tính năng đã bổ sung sau đó; xem README cho phiên bản triển khai hiện tại. Số liệu và rubric M8 được giữ nguyên.

## Phạm vi và nguồn số liệu

- Run Generation: `full_v3_groq20b`; model: `openai/gpt-oss-20b` trên Groq.
- Cohort đóng băng: `quality_145_v1`, gồm 145 câu hỏi và 290 response hoàn tất, mỗi câu có cả Hybrid RRF và Hybrid RRF + Cross-Encoder Reranker. Hai phương pháp dùng Top-K = 5.
- Benchmark gốc có 150 câu × 2 phương pháp = 300 cặp; **295/300** cặp Generation thành công (**98,33%**). Cohort loại toàn bộ hai response của năm câu có một method gặp lỗi Generation. Danh sách loại chi tiết nằm trong manifest cohort local. **290/290 là độ đầy đủ của cohort đã lọc, không phải tỷ lệ thành công của benchmark gốc.**
- Nguồn tính điểm: 290 judgment `approved` trong `data/experiments/results/meeting_full_answer_full/full_v3_groq20b/judgments/`, đối chiếu với `cohorts/quality_145_v1/manifest.json`. SHA-256 fixture: `6e98f2919f09477897059e5801e49f20ca91a261f2f9e487db9275deaa55f2b6`; SHA-256 manifest run gốc: `cab1eeccb15d636352b393dc557dfb453ab960a191ff961e60b814c963d4f38e`.
- **Phương pháp chấm: ChatGPT hỗ trợ đề xuất, người dùng xem và phê duyệt. Đây không phải đánh giá độc lập của nhiều người chấm.** Không có điểm nào được tự suy ra từ trạng thái `completed` hoặc từ Citation ID Validity.

`summary.json` của run vẫn báo `answer_correctness=null` vì CLI tổng hợp trên **150 câu gốc**, trong đó năm câu bị loại chưa được chấm. Bảng Correctness dưới đây chỉ dùng 145 câu của cohort và 127 câu answerable có điểm cho mỗi method.

## Cách tính và mẫu số

- **Answer Correctness:** tổng điểm 0/1/2 chia cho `2 × số response answerable có điểm`. Cohort có 127 câu answerable cho mỗi method; 18 câu unanswerable không nhận điểm Correctness. Từ chối sai ở câu answerable nhận 0.
- **Faithfulness:** tổng số atomic claims được prompt context thực tế hỗ trợ chia cho tổng số claims được chấm. **Citation Support:** tổng số claims được chunk đã dẫn hỗ trợ chia cho tổng số claims cần dẫn nguồn. Đây là tỷ lệ gộp theo claim; response từ chối thuần có hai metric `N/A`, không được tự cho điểm 1. Mẫu số claims khác nhau giữa hai method.
- **Correct Refusal Rate:** số từ chối đúng / 18 câu unanswerable. **Wrong Refusal Rate:** số từ chối sai / 127 câu answerable. Hai tỷ lệ được tính riêng cho từng method.

## Kết quả tổng thể

| Phương pháp | Correctness (điểm/tối đa) | Trung bình /2 | Đúng đủ / đúng một phần / 0 | Faithfulness | Citation Support | Correct Refusal | Wrong Refusal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hybrid RRF | 148/254 (58,27%) | 1,165 | 41 / 66 / 20 | 216/262 claims (82,44%; 120 responses) | 202/262 claims (77,10%; 120 responses) | 18/18 (100%) | 7/127 (5,51%) |
| Hybrid + Reranker | 161/254 (63,39%) | 1,268 | 50 / 61 / 16 | 231/270 claims (85,56%; 121 responses) | 224/270 claims (82,96%; 121 responses) | 18/18 (100%) | 6/127 (4,72%) |

Trên cùng 127 câu answerable, Reranker tăng **13 điểm Correctness**, tương ứng **+5,12 điểm phần trăm** khi chuẩn hóa theo điểm tối đa. Xét từng cặp câu hỏi, Reranker có điểm cao hơn ở 22 câu, Hybrid cao hơn ở 12 câu và 93 câu bằng nhau. Faithfulness tăng 3,11 điểm phần trăm và Citation Support tăng 5,86 điểm phần trăm theo tỷ lệ claims gộp; cần lưu ý hai method có số claims khác nhau.

## Độ trễ đã ghi trong run Generation

Đọc `timings_ms` của đúng 145 cặp query chung trong cohort cho mỗi method; cả 290 result đều có thời gian hữu hạn. p50/p95 được tính bằng nội suy tuyến tính trên dãy đã sắp xếp (vị trí `(n - 1) × p`). Đơn vị là **ms**.

| Phương pháp | Retrieval p50 / p95 | Generation p50 / p95 | Service total p50 / p95 |
| --- | ---: | ---: | ---: |
| Hybrid RRF | 21,84 / 32,51 | 975,87 / 1.515,04 | 1.001,62 / 1.538,41 |
| Hybrid + Reranker | 832,66 / 1.308,74 | 989,96 / 1.709,78 | 1.812,89 / 2.703,01 |

Reranker tăng median Retrieval khoảng **808,37 ms** theo hiệu số từng cặp query và tăng median Service total khoảng **805,17 ms**; 139/145 cặp có Service total chậm hơn Hybrid. Generation p50 gần nhau, vì cả hai method dùng cùng model Groq. Trong cohort này, chất lượng tổng thể tăng nhưng chi phí Cross-Encoder trên CPU đáng kể; Multi-hop không tăng Correctness và vẫn có các ca regression. Chưa có căn cứ chọn Reranker làm mặc định cho mọi request chỉ từ điểm trung bình.

`Retrieval` đo từ lời gọi search trong service; `Generation` gồm lời gọi Groq; `Service total` đo trong `AnswerService.answer()` và gồm Retrieval, tạo prompt, Generation và parse. Phép đo **không gồm** khởi động/load model, HTTP FastAPI, ánh xạ citation sau khi `AnswerService.answer()` trả về, hoặc ghi artifact evaluation. Các request được thu thập qua nhiều phiên CLI với trạng thái warm khác nhau; đây là latency quan sát của evaluation, không phải benchmark latency chatbot ngoài thực tế. [Benchmark Retrieval độc lập](meeting_full_retrieval_benchmark.md) nay có cả bảng v1.0 trên 127 câu answerable (tính lại từ rankings M8) và bảng lịch sử M8.4c.1 trên 130 câu; phép đo khác với run Generation, nên không so p50/p95 của hai báo cáo như cùng một thí nghiệm.

## Correctness theo category

Mọi response answerable trong cohort đều có điểm. Cột 0/1/2 là số response nhận từng mức điểm; phần trăm là tổng điểm chia cho `2 × n`.

| Category | n mỗi method | Hybrid 0/1/2 | Hybrid điểm/tối đa | Reranker 0/1/2 | Reranker điểm/tối đa |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single-fact | 40 | 4 / 22 / 14 | 50/80 (62,50%) | 1 / 21 / 18 | 57/80 (71,25%) |
| Paraphrased | 30 | 3 / 17 / 10 | 37/60 (61,67%) | 5 / 12 / 13 | 38/60 (63,33%) |
| Multi-hop | 24 | 3 / 17 / 4 | 25/48 (52,08%) | 2 / 19 / 3 | 25/48 (52,08%) |
| Temporal | 18 | 6 / 9 / 3 | 15/36 (41,67%) | 5 / 8 / 5 | 18/36 (50,00%) |
| Distractor | 15 | 4 / 1 / 10 | 21/30 (70,00%) | 3 / 1 / 11 | 23/30 (76,67%) |
| Unanswerable | 18 | N/A | N/A | N/A | N/A |

Điểm Correctness của nhóm Multi-hop **bằng nhau** giữa hai method trên cohort này. Nhóm Temporal có điểm thấp nhất ở cả hai method; số câu chỉ là 18 nên không suy rộng thành kết luận cho mọi câu hỏi thời gian.

## Ví dụ lỗi và thay đổi thứ hạng chất lượng

Các ví dụ dưới đây tóm tắt **điểm và ghi chú đã được phê duyệt**, không phải một lượt chấm lại:

| Query | Hybrid | Reranker | Ghi nhận trong phiếu chấm |
| --- | ---: | ---: | --- |
| `mf-030` | 0 | 2 | Hybrid gắn quyết định ngày 25/10 vào câu hỏi hỏi về 22/10; citation không hỗ trợ nội dung. Reranker nêu đúng trạng thái còn chờ An kiểm thử kết hợp vào 22/10. |
| `mf-037` | 0 | 2 | Hybrid từ chối sai dù prompt có kết luận rằng vai trò admin mới là đề xuất; Reranker trả lời đúng trạng thái chưa phê duyệt giao diện quản trị. Đây là ví dụ lỗi Generation/từ chối trên context đã có bằng chứng. |
| `mf-079` | 2 | 0 | Reranker trộn quyết định tắt Redis ngày 16/11 vào câu hỏi giới hạn đến 09/11; Hybrid giữ đúng trình tự thời gian. Đây là một regression của Reranker. |
| `mf-073` | 0 | 1 | Hybrid nói sai rằng Redis được bật ngày 28/09; Reranker cải thiện một phần nhưng vẫn mô tả sai trạng thái ngày 24/09. |
| `mf-127` | 0 | 2 | Hybrid từ chối sai; phiếu chấm xác nhận PoC Redis trả giá cũ sau cập nhật là thông tin có trong tài liệu. |

## Giới hạn khi diễn giải

1. Cohort được lọc **sau khi quan sát lỗi Generation**, có thể gây selection bias; cần công bố riêng tỷ lệ thành công gốc 295/300 và năm câu bị loại.
2. Dataset và câu hỏi đều synthetic, xoay quanh cùng dự án cuộc họp; chưa chứng minh khả năng tổng quát hóa sang tài liệu doanh nghiệp thật.
3. Điểm ngữ nghĩa là **AI-assisted manual review được người dùng phê duyệt**, không có hai người chấm độc lập hoặc đo inter-rater agreement. Một số ghi chú còn nêu điểm cần phân xử theo phạm vi `required_facts`.
4. Faithfulness và Citation Support là tỷ lệ gộp theo claim với mẫu số 262 và 270 khác nhau; chênh lệch không phải so sánh từng claim giống hệt giữa hai method. Citation ID hợp lệ cũng không tự chứng minh Citation Support.
5. Đây là kết quả trên 145 câu chung của hai method với cấu hình đã cố định. Không có kiểm định ý nghĩa thống kê hoặc phép đo production traffic trong báo cáo này; không dùng kết quả để tuyên bố Reranker luôn tốt hơn.

## Trạng thái kết thúc M8

Trong phạm vi M8 đã triển khai, pipeline PDF/TXT/MD → Knowledge Base → BM25/E5/RRF/Reranker → API search/answer có citation; bộ `meeting_full` synthetic và Retrieval/Generation evaluation đều đã có artifact và báo cáo. M8 được khép lại với năm lỗi Generation còn trong run gốc và giới hạn đánh giá nêu trên. Sau M8, startup API mặc định đã chuyển sang KB `meeting_full` và không cần artifact CSConDa; thay đổi này không ảnh hưởng metrics M8. Upload tài liệu qua API, OCR PDF scan, frontend, Docker và PostgreSQL/pgvector chưa được triển khai; repository chưa định nghĩa mục tiêu M9 chính thức.
