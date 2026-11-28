# Quy trình đánh giá SupportRAG

Mục tiêu là đánh giá hai khâu riêng biệt: hệ thống có tìm được đúng bằng chứng hay không (Retrieval) và có sử dụng bằng chứng đó để trả lời chính xác hay không (Generation).

## 1. Thiết lập thực nghiệm

- Corpus cố định: 30 tài liệu, 228 chunks.
- Bộ đánh giá v1.0: 145 câu, gồm 127 answerable và 18 unanswerable.
- Retrieval: so sánh BM25, Dense E5, Hybrid RRF và Hybrid + Cross-Encoder trên cùng corpus và qrels.
- Generation: so sánh Hybrid và Hybrid + Cross-Encoder với cùng Top-K = 5, prompt và mô hình `openai/gpt-oss-20b` qua Groq.

Chỉ đưa tài liệu nguồn vào Knowledge Base. Câu hỏi, đáp án tham chiếu, nhãn relevance và ground truth được lưu riêng; không sử dụng chúng để truy xuất hoặc tạo prompt trong thiết lập Retrieved Context.

## 2. Nhãn đánh giá

Mỗi câu hỏi có ID, category, nhãn answerable, câu trả lời tham chiếu và các thông tin dùng để đối chiếu bằng chứng.

| Grade | Ý nghĩa |
| --- | --- |
| 0 | Không có nhãn liên quan (mặc định). |
| 1 | Liên quan hoặc hỗ trợ một phần nhưng chưa trực tiếp trả lời. |
| 2 | Bằng chứng trực tiếp cho đáp án hoặc một ý bắt buộc. |

`required_facts` là những ý cần có trong câu trả lời. `evidence_groups` mô tả các nhóm bằng chứng cần thiết; một nhóm có thể có nhiều chunk thay thế nhau. Với câu Multi-hop, tìm được một chunk đúng chưa chắc đã đủ để trả lời toàn bộ câu hỏi.

Câu Unanswerable không có bằng chứng trả lời trong corpus. Một câu hỏi có đáp án phủ định nhưng được tài liệu xác nhận vẫn là answerable.

## 3. Retrieval Evaluation

Các metrics được tính trung bình trên 127 câu answerable; mỗi câu có ít nhất một chunk grade 2. Ranking thiếu hoặc lỗi nhận điểm 0. Các câu unanswerable không được đưa vào mẫu số Retrieval.

| Metric | Cách tính và ý nghĩa |
| --- | --- |
| Recall@K | Số chunks grade 2 trong Top-K chia cho tổng số chunks grade 2 của câu hỏi. Đo mức độ thu hồi bằng chứng trực tiếp. |
| MRR@5 | Trung bình nghịch đảo thứ hạng của chunk grade 2 đầu tiên trong Top-5; bằng 0 nếu không tìm thấy. |
| nDCG@5 | DCG chia cho DCG lý tưởng, với gain `2^grade - 1` và discount `1/log2(rank+1)`. Đánh giá cả thứ hạng và mức độ liên quan. |
| Evidence Coverage@5 | Tỷ lệ nhóm bằng chứng có ít nhất một chunk phù hợp trong Top-5. |
| Full Evidence Coverage@5 | Tỷ lệ câu Multi-hop có đủ tất cả nhóm bằng chứng trong Top-5. |

Recall khác Hit Rate: tìm thấy một trong nhiều chunks liên quan không có nghĩa Recall bằng 1. Trước khi tính metrics cần kiểm tra chunk ID hợp lệ, không lặp ID trong ranking và đúng quan hệ chunk–source.

## 4. Answer Quality Evaluation

Hai phương pháp sử dụng cùng bộ câu hỏi, cùng LLM và cùng cách tạo prompt; chỉ thay đổi phương pháp retrieval. Kết quả lưu cả chunks truy xuất, context thực sự được gửi, answer, citations, trạng thái và thời gian xử lý.

| Metric | Cách đánh giá |
| --- | --- |
| Correctness | Chấm 0 nếu sai/thiếu ý chính, 1 nếu đúng một phần, 2 nếu đủ ý và đúng điều kiện. Tổng điểm chia cho `2 × 127` ở mỗi phương pháp. Từ chối sai nhận 0. |
| Faithfulness | Số khẳng định được context thực tế trong prompt hỗ trợ chia cho tổng số khẳng định có thể kiểm tra. |
| Citation Support | Số khẳng định được các chunks đã trích dẫn hỗ trợ chia cho số khẳng định cần dẫn nguồn. |
| Citation ID Validity | Kiểm tra bằng code rằng citation IDs hợp lệ, không trùng và thuộc context thực tế. Không thay thế Citation Support. |
| Correct Refusal Rate | Số từ chối đúng chia cho 18 câu unanswerable. |
| Wrong Refusal Rate | Số từ chối sai chia cho 127 câu answerable. |
| Latency | p50/p95 của Retrieval, Generation và Service total trên các response có phép đo. |

Faithfulness và Citation Support được tổng hợp theo từng khẳng định (atomic claim), không phải trung bình đơn giản theo câu trả lời. Một lời từ chối thuần không có claim được đánh dấu N/A, không tự nhận điểm tối đa. Chấm ngữ nghĩa có ChatGPT hỗ trợ và được người thực hiện đồ án phê duyệt; không phải đánh giá của hai người chấm độc lập.

## 5. Phân tích lỗi

| Nhóm lỗi | Dấu hiệu |
| --- | --- |
| Retrieval | Top-K thiếu nhóm bằng chứng bắt buộc. |
| Context Construction | Bằng chứng đã tìm được nhưng bị cắt hoặc bỏ khỏi prompt. |
| Generation | Prompt đủ bằng chứng nhưng LLM trả lời sai, thiếu ý hoặc từ chối sai. |
| Citation | Citation ID không hợp lệ hoặc nội dung nguồn không hỗ trợ khẳng định. |
| API / Timeout | Request không hoàn tất; thống kê riêng, không xem là từ chối đúng. |

## 6. Nguồn gốc kết quả và khả năng tái lập

Bộ v1.0 là tập 145 câu có response hợp lệ ở cả hai phương pháp, được chọn sau lần Generation ban đầu (295/300 lượt thành công trên 150 câu). Đây là so sánh trên tập đã lọc, có thể có selection bias, không phải tỷ lệ thành công trên một tập kiểm thử độc lập. Qrels và rubric được giữ nguyên. Retrieval được tính lại từ rankings đã lưu, không chạy inference mới.

Fixture chính thức: [cases_v1_145.jsonl](../data/datasets/meeting_full/evaluation/cases_v1_145.jsonl); checksum và provenance nằm trong [manifest](../data/datasets/meeting_full/evaluation/manifest_v1_145.json). Fixture gốc `cases.jsonl` và artifacts thực nghiệm được giữ để truy vết. Các raw rankings, responses và 290 judgments đã duyệt được lưu local; việc kiểm chứng độc lập kết quả công bố còn hạn chế do chúng không được đưa lên GitHub.

Xem [kết quả Retrieval](meeting_full_retrieval_benchmark.md) và [kết quả Answer Quality](meeting_full_quality_evaluation.md).
