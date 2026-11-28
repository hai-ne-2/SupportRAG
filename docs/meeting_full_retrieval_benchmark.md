# Kết quả đánh giá Retrieval

## 1. Mục tiêu và cấu hình

Thực nghiệm so sánh bốn phương pháp truy xuất trên cùng 30 tài liệu, 228 chunks và 127 câu answerable thuộc bộ đánh giá v1.0. Mục tiêu là tìm phương pháp cân bằng giữa chất lượng bằng chứng và tốc độ trên CPU.

| Phương pháp | Cấu hình |
| --- | --- |
| BM25 E1 | BM25Okapi: `k1=1.5`, `b=0.75`, `epsilon=0.25`; chuẩn hóa Unicode, dấu câu và tách token. |
| Dense E5 | `intfloat/multilingual-e5-small`, embedding 384 chiều, exact cosine search, sử dụng corpus embedding cache. |
| Hybrid RRF | `k=60`; lấy tối đa 10 ứng viên từ mỗi retriever rồi hợp nhất ranking. |
| Hybrid + Reranker | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`; chấm hợp tối đa 20 ứng viên, batch 8, max length 512. |

Mỗi phương pháp trả Top-5 chunks. Hai model sử dụng checkpoint theo revision cố định: E5 `614241f622f53c4eeff9890bdc4f31cfecc418b3` và Cross-Encoder `1427fd652930e4ba29e8149678df786c240d8825`. Phép đo gốc chạy tuần tự trên CPU, Python 3.12.3 và PyTorch 4 threads.

## 2. Kết quả

| Phương pháp | Recall@1 | Recall@3 | Recall@5 | MRR@5 | nDCG@5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.1831 | 0.5039 | 0.6325 | 0.5911 | 0.5373 |
| Dense E5 | 0.2205 | 0.4652 | 0.5518 | 0.6483 | 0.5222 |
| Hybrid RRF | **0.2408** | 0.5322 | 0.6339 | **0.6946** | 0.5875 |
| Hybrid + Reranker | 0.2336 | **0.5466** | **0.6896** | 0.6890 | **0.6101** |

| Phương pháp | Search p50 (ms) | Search p95 (ms) |
| --- | ---: | ---: |
| BM25 | 0.60 | 0.95 |
| Dense E5 | 12.67 | 17.11 |
| Hybrid RRF | 14.21 | 18.12 |
| Hybrid + Reranker | 1218.80 | 1797.80 |

**Nhận xét:** BM25 có Recall@5 cao hơn Dense, nhưng Dense có MRR@5 cao hơn. Hybrid đạt Recall@1 và MRR@5 cao nhất. Reranker tăng Recall@5 từ 0.6339 lên 0.6896 và nDCG@5 từ 0.5875 lên 0.6101, đổi lại chi phí search trên CPU tăng đáng kể.

Latency trong bảng đo `service.search()`, không gồm HTTP, tạo prompt hay gọi LLM. Phép đo gốc có warm-up ở request đầu và không bao gồm thời gian load service; không so trực tiếp với Retrieval latency trong run Generation vì hai phép đo có điều kiện khác nhau.

## 3. Khả năng truy xuất nhiều nhóm bằng chứng

Kết quả trên 24 câu Multi-hop:

| Phương pháp | Evidence Coverage@5 | Full Evidence Coverage@5 |
| --- | ---: | ---: |
| BM25 | 0.7917 | 0.6250 |
| Dense E5 | 0.7083 | 0.5000 |
| Hybrid RRF | **0.8333** | **0.6667** |
| Hybrid + Reranker | 0.7917 | 0.5833 |

Reranker không cải thiện mọi loại câu hỏi. Với Multi-hop, nó có thể ưu tiên những chunks rất liên quan tới một phần câu hỏi nhưng bỏ sót bằng chứng cần thiết cho phần còn lại. Ví dụ, ở `mf-075`, Hybrid tìm được bằng chứng về đề xuất contract idempotency ngày 01/10 và phê duyệt ngày 04/10, trong khi Reranker chỉ giữ nhóm bằng chứng ngày 01/10 trong Top-5 (quan sát từ run gốc).

## 4. Kết luận và khả năng tái lập

Hybrid được chọn làm mặc định vì có khả năng xếp hạng tốt và chi phí search thấp hơn. Reranker là tùy chọn khi cần ưu tiên chất lượng tổng thể. Việc lựa chọn còn dựa trên [đánh giá câu trả lời](meeting_full_quality_evaluation.md), không chỉ Retrieval metrics.

Bảng v1.0 được tính lại từ Top-5 rankings và timings đã lưu của lần benchmark gốc, chỉ giữ các câu answerable thuộc tập v1.0. Đã kiểm tra đủ ranking, chunk ID, nhãn, thứ hạng và timing của cả bốn phương pháp; không chạy inference mới. Tập v1.0 được chọn sau khi quan sát kết quả Generation nên có nguy cơ selection bias.

Có thể tính lại từ artifacts gốc bằng lệnh sau, tại thư mục repository:

```bash
.venv/bin/python scripts/experiments/reaggregate_meeting_v1.py
```

Lệnh cần dữ liệu thực nghiệm local trong `data/experiments/results/`; bản clone công khai không chứa raw rankings. Kết quả dẫn xuất và checksum nguồn nằm trong `meeting_full_retrieval_v1_145/` dưới thư mục results. Model revisions, qrels và nguồn dữ liệu được giữ trong các manifest và cấu hình dự án.

Các kết quả chỉ phản ánh corpus giả lập hiện tại. Chunks có overlap nên Recall phụ thuộc cách chia văn bản và gán qrels; benchmark chưa chứng minh hiệu năng trên tài liệu doanh nghiệp thật hoặc traffic thực tế.
