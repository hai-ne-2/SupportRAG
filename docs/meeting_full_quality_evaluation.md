# Đánh giá chất lượng câu trả lời

## 1. Thiết lập

Thực nghiệm kiểm tra liệu Cross-Encoder Reranking có cải thiện chất lượng câu trả lời so với Hybrid RRF hay không, đồng thời đo chi phí thời gian tăng thêm.

| Thành phần | Thiết lập |
| --- | --- |
| Dataset | `meeting_full` v1.0, 145 câu (127 answerable, 18 unanswerable) |
| Phương pháp | Hybrid RRF và Hybrid + Cross-Encoder |
| LLM | `openai/gpt-oss-20b` qua Groq |
| Context | Top-5 chunks, cùng cấu hình prompt |
| Số câu trả lời được chấm | 290 (145 cho mỗi phương pháp) |
| Phương pháp chấm | ChatGPT hỗ trợ, người thực hiện đồ án xem và phê duyệt |

## 2. Kết quả tổng thể

| Metric | Hybrid | Hybrid + Reranker |
| --- | ---: | ---: |
| Correctness | 148/254 (58,27%) | **161/254 (63,39%)** |
| Faithfulness | 216/262 (82,44%) | **231/270 (85,56%)** |
| Citation Support | 202/262 (77,10%) | **224/270 (82,96%)** |
| Correct Refusal | 18/18 (100%) | 18/18 (100%) |
| Wrong Refusal | 7/127 (5,51%) | **6/127 (4,72%)** |

Correctness là tỷ lệ điểm trên điểm tối đa (0/1/2 mỗi câu answerable), không phải tỷ lệ câu trả lời hoàn toàn đúng. Faithfulness và Citation Support là tỷ lệ tính theo atomic claims, với mẫu số khác nhau giữa hai phương pháp. Xem [quy trình đánh giá](meeting_full_evaluation_protocol.md) để biết rubric.

Reranker cải thiện Correctness trên 22 câu, giảm trên 12 câu và giữ nguyên trên 93 câu answerable. Điều này cho thấy chất lượng trung bình tăng nhưng không phải mọi câu hỏi đều được hưởng lợi.

## 3. Correctness theo nhóm câu hỏi

| Nhóm | Số câu | Hybrid | Hybrid + Reranker |
| --- | ---: | ---: | ---: |
| Single-fact | 40 | 50/80 (62,50%) | 57/80 (71,25%) |
| Paraphrased | 30 | 37/60 (61,67%) | 38/60 (63,33%) |
| Multi-hop | 24 | 25/48 (52,08%) | 25/48 (52,08%) |
| Temporal | 18 | 15/36 (41,67%) | 18/36 (50,00%) |
| Distractor | 15 | 21/30 (70,00%) | 23/30 (76,67%) |

Nhóm Temporal có điểm thấp nhất ở cả hai phương pháp. Reranker không tăng Correctness ở Multi-hop, phù hợp với kết quả truy xuất nhiều nhóm bằng chứng trong [Retrieval benchmark](meeting_full_retrieval_benchmark.md). Nhóm Unanswerable được đánh giá qua Refusal thay vì Correctness.

## 4. Độ trễ

| Giai đoạn (ms) | Hybrid p50 / p95 | Hybrid + Reranker p50 / p95 |
| --- | ---: | ---: |
| Retrieval | 21,84 / 32,51 | 832,66 / 1.308,74 |
| Generation | 975,87 / 1.515,04 | 989,96 / 1.709,78 |
| Service total | 1.001,62 / 1.538,41 | 1.812,89 / 2.703,01 |

Phần lớn chi phí tăng thêm đến từ Cross-Encoder trên CPU. Service total p50 tăng từ khoảng 1,00 giây lên 1,81 giây; Reranker chậm hơn ở 139/145 cặp câu hỏi.

Service total bao gồm Retrieval, tạo prompt, gọi Groq và parse output; không gồm khởi động/load model, HTTP FastAPI, ánh xạ citation sau khi service trả về hoặc ghi artifacts. Các phép đo được thu thập qua nhiều phiên CLI, không phải benchmark production hay latency đo từ trình duyệt.

## 5. Ví dụ phân tích lỗi

| Câu hỏi | Quan sát |
| --- | --- |
| `mf-030` | Hybrid nhầm quyết định ngày 25/10 với trạng thái ngày 22/10 (0 điểm); Reranker trả lời đúng mốc thời gian (2 điểm). |
| `mf-037` | Hybrid từ chối dù prompt có bằng chứng (0 điểm); Reranker trả lời đúng trạng thái chưa phê duyệt giao diện quản trị (2 điểm). |
| `mf-079` | Reranker đưa quyết định tắt Redis ngày 16/11 vào câu hỏi giới hạn đến 09/11 (0 điểm), trong khi Hybrid giữ đúng trình tự (2 điểm). |

Đây là các ví dụ từ phiếu chấm đã phê duyệt, không phải kết quả chạy lại.

## 6. Kết luận và giới hạn

Hybrid RRF được chọn làm mặc định vì đáp ứng tốt hơn yêu cầu cân bằng chất lượng và tốc độ. Cross-Encoder Reranking được cung cấp như tùy chọn, không phải phương pháp luôn tốt hơn.

Kết quả được tổng hợp từ 290 judgments của run `full_v3_groq20b`, trước một số cải tiến xử lý output của ứng dụng hiện tại. Bộ v1.0 được chọn sau khi quan sát lỗi Generation; run ban đầu hoàn tất 295/300 lượt, nên có thể có selection bias. Đây không phải đánh giá độc lập trên một test set mới. Các judgments và raw responses được giữ local, hạn chế khả năng kiểm chứng độc lập. Dữ liệu giả lập, quy trình chấm có AI hỗ trợ và chưa có kiểm định ý nghĩa thống kê cũng giới hạn phạm vi diễn giải.

Nguồn chi tiết: [manifest v1.0](../data/datasets/meeting_full/evaluation/manifest_v1_145.json) và [quy trình đánh giá](meeting_full_evaluation_protocol.md).
