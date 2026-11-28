# Meeting Full Retrieval Benchmark — v1.0 và M8.4c.1

## Tập đánh giá chính thức v1.0: 145 câu

Fixture [`cases_v1_145.jsonl`](../data/datasets/meeting_full/evaluation/cases_v1_145.jsonl) có SHA-256 `72a33f38f599518c321da27c5b5b26d9fe84dd28dc4c2649556aaddcdefe8d1d`; [manifest](../data/datasets/meeting_full/evaluation/manifest_v1_145.json) ghi provenance từ cohort `quality_145_v1`. Có 127 câu answerable trong mẫu số Retrieval, 18 câu unanswerable được loại khỏi mẫu số; qrels có 341 cặp grade 2 và 174 cặp grade 1. Corpus vẫn là 30 transcript và 228 chunks. Tập 145 được chọn sau khi quan sát lỗi Generation, nên có nguy cơ selection bias. Đây không phải kích thước fixture gốc M8.

Các số sau được **tính lại từ Top-5 rankings và latency đã lưu** tại `data/experiments/results/meeting_full_retrieval/`, không chạy inference mới. Đã kiểm tra hash fixture gốc và KB manifest, đủ 127 ranking cho mỗi method, query/grade/chunk ID/rank/score/timing hợp lệ. Công thức metric không đổi. Kết quả dẫn xuất local: `data/experiments/results/meeting_full_retrieval_v1_145/metrics.json` cùng `metadata.json` ghi checksum nguồn; tái lập bằng `.venv/bin/python scripts/experiments/reaggregate_meeting_v1.py` khi có artifacts M8 đã lưu.

| Method | Recall@1 | Recall@3 | Recall@5 | MRR@5 | Graded nDCG@5 | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 E1 | 0.1831 | 0.5039 | 0.6325 | 0.5911 | 0.5373 | 0.60 | 0.95 |
| Dense E5 | 0.2205 | 0.4652 | 0.5518 | 0.6483 | 0.5222 | 12.67 | 17.11 |
| Hybrid RRF | 0.2408 | 0.5322 | 0.6339 | 0.6946 | 0.5875 | 14.21 | 18.12 |
| Hybrid + Reranker | 0.2336 | 0.5466 | 0.6896 | 0.6890 | 0.6101 | 1218.80 | 1797.80 |

Trên 24 câu Multi-hop của v1.0, Evidence Coverage@5 / Full Evidence Coverage@5 lần lượt là BM25 0.7917 / 0.6250, Dense 0.7083 / 0.5000, Hybrid 0.8333 / 0.6667 và Reranker 0.7917 / 0.5833. p50/p95 là thời gian search CPU của benchmark lịch sử trên tập con, không phải latency HTTP hoặc Generation.

## Kết quả lịch sử M8.4c.1: 150 câu gốc

## Phạm vi và dữ liệu

Benchmark chạy trên 130 câu có đáp án trong 150 câu synthetic; 20 câu không thể trả lời được loại khỏi mẫu số Retrieval theo [protocol](meeting_full_evaluation_protocol.md). Corpus gồm 30 transcript, 228 chunks. Qrels đã được rà và đóng băng **trước** khi chạy, theo SHA-256 `6e98f2919f09477897059e5801e49f20ca91a261f2f9e487db9275deaa55f2b6`. Có 353 cặp grade 2 và 180 cặp grade 1. Mọi phương pháp dùng cùng câu hỏi, corpus và qrels.

Chạy lại bằng `.venv/bin/python scripts/experiments/run_meeting_retrieval.py --torch-threads 4 --batch-size 8` với `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `HF_DATASETS_OFFLINE=1`. Chi tiết 520 lượt search, timings và metadata được lưu trong `data/experiments/results/meeting_full_retrieval/` (Git ignored).

## Cấu hình và phép đo

- BM25Okapi: `k1=1.5`, `b=0.75`, `epsilon=0.25`, tokenizer `unicode_punctuation_tokenize` (E1).
- Dense: `intfloat/multilingual-e5-small`, revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, query prefix `query: `; corpus embeddings đọc từ cache, không encode lại.
- Hybrid: RRF `k=60`, BM25 và Dense lấy tối đa 10 candidates mỗi bên.
- Reranker: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, revision `1427fd652930e4ba29e8149678df786c240d8825`, chấm tối đa 20 candidates, batch 8, max length 512.
- CPU, PyTorch 4 threads, Python 3.12.3. Search tuần tự sau một lần load service. Thời gian load service 10,16 giây; 520 lượt search hết 167,75 giây; toàn bộ CLI hết 177,96 giây. Latency là `service.search()` trên máy chạy benchmark, bao gồm warm-up ở request đầu; không phải độ trễ chatbot gồm Generation.

Recall@k đếm **mọi** chunk grade 2 tìm được chia cho tổng chunk grade 2 của từng query, rồi lấy trung bình 130 query. MRR@5 dùng chunk grade 2 đầu tiên. nDCG@5 dùng gain `2^grade-1`. Vì mỗi query có nhiều chunk grade 2, Recall@1 thấp hơn tỷ lệ query có ít nhất một hit.

| Method | Recall@1 | Recall@3 | Recall@5 | MRR@5 | nDCG@5 | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 E1 | 0.1808 | 0.4981 | 0.6237 | 0.5851 | 0.5310 | 0.60 | 0.94 |
| Dense E5 | 0.2154 | 0.4545 | 0.5410 | 0.6353 | 0.5120 | 12.69 | 17.05 |
| Hybrid RRF | 0.2353 | 0.5237 | 0.6231 | 0.6824 | 0.5776 | 14.20 | 18.11 |
| Hybrid + Reranker | 0.2282 | 0.5378 | 0.6795 | 0.6795 | 0.6008 | 1226.52 | 1785.97 |

Không có query lỗi hoặc thiếu ranking (130/130 cho mỗi phương pháp). Reranker có Recall@5 cao hơn Hybrid 0,0564 và nDCG@5 cao hơn 0,0232, nhưng MRR@5 thấp hơn 0,0029 và Recall@1 thấp hơn 0,0071. Độ trễ p50 của Reranker lớn hơn đáng kể; đây là đánh đổi cần đo ở API trước khi chọn làm mặc định.

### Theo nhóm câu hỏi

| Method | Single-fact R@5 | Paraphrased R@5 | Multi-hop R@5 | Temporal R@5 | Distractor R@5 | Multi-hop Evidence Coverage@5 | Multi-hop Full Evidence@5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 E1 | 0.8625 | 0.6500 | 0.5400 | 0.2125 | 0.6222 | 0.8000 | 0.6400 |
| Dense E5 | 0.7125 | 0.5000 | 0.4600 | 0.3750 | 0.5222 | 0.7000 | 0.4800 |
| Hybrid RRF | 0.8000 | 0.6333 | 0.5800 | 0.3500 | 0.5667 | 0.8400 | 0.6800 |
| Hybrid + Reranker | 0.8625 | 0.7500 | 0.5700 | 0.3875 | 0.6222 | 0.8000 | 0.6000 |

Evidence Coverage@5 là tỷ lệ trung bình nhóm bằng chứng có ít nhất một chunk thay thế trong Top-5; Full Evidence@5 là tỷ lệ trong 25 câu multi-hop có đủ mọi nhóm. Reranker tăng điểm tổng thể nhưng giảm Full Evidence từ 0,68 xuống 0,60 so với Hybrid.

## Trường hợp đáng chú ý

- `mf-042` hỏi loại thông tin nhạy cảm không được lưu trong bảng mốc triển khai. BM25 Top-5 không có chunk grade 2; Hybrid có một chunk grade 2 ở hạng 3; Reranker đưa hai chunk grade 2 từ cuộc họp 03/11 lên hạng 1–2. Đây là cải thiện có bằng chứng, không chỉ do từ khóa trùng.
- `mf-030` hỏi vì sao phân trang tích hợp vẫn đang chờ ngày 22/10. BM25 có cả hai chunk grade 2 ở hạng 2–3; Hybrid Top-5 không có chunk grade 2 và thiên về tài liệu lỗi cursor ngày 25/10. Reranker khôi phục một chunk grade 2 ở hạng 5. Đây là nhầm lẫn giữa hai mốc cùng chủ đề.
- `mf-075` cần hai nhóm bằng chứng về contract idempotency ngày 01/10 và phê duyệt ngày 04/10. Hybrid Top-5 có cả hai nhóm; Reranker Top-5 giữ bằng chứng ngày 01/10 nhưng bỏ các chunk grade 2 của ngày 04/10. Một hit đúng không đủ để trả lời toàn bộ câu multi-hop.
- `mf-096` hỏi sự khác biệt quyết định cơ sở dữ liệu giữa 01/09 và 05/09. Hybrid Top-5 có bằng chứng trực tiếp của cả hai ngày; Reranker chỉ giữ một chunk grade 2 của ngày 05/09. Temporal và multi-hop bị nhiễu bởi các cuộc họp nhắc lại PostgreSQL sau đó.

Theo Recall@5 từng query, Hybrid tốt hơn BM25 ở 23 câu, kém hơn 18, bằng ở 89. Reranker tốt hơn Hybrid ở 34 câu, kém hơn 18, bằng ở 78. Những số này là trên **Recall@5**, không phải chấm đúng/sai câu trả lời. Không có phép đo Answer Generation hoặc Gemini trong benchmark này.

## Giới hạn

Bộ họp và câu hỏi do cùng nhóm xây dựng, chủ đề lặp theo timeline; điểm số không đại diện cho tài liệu người dùng ngoài thực tế. Mỗi sự kiện có thể xuất hiện trong nhiều chunk chồng lấn, nên Recall@k phụ thuộc granularity của qrels. Rà nhãn M8.4c.1 tập trung vào các trường hợp rủi ro và kiểm tra cấu trúc/quote trên toàn fixture; chưa có hai người chấm độc lập cho toàn bộ 533 cặp có nhãn. Latency đo tuần tự trên CPU của môi trường này, gồm warm-up ban đầu và không bao gồm HTTP, prompt hay Gemini.
