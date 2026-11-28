# Bộ dữ liệu đánh giá meeting_full

## 1. Giới thiệu

`meeting_full` là bộ dữ liệu tiếng Việt hoàn toàn giả lập, mô phỏng các cuộc họp của một nhóm năm người phát triển ứng dụng thương mại điện tử. Nội dung bao gồm phân công công việc, lựa chọn công nghệ, sự cố và các quyết định thay đổi theo thời gian.

Việc xây dựng nhiều cuộc họp có chủ đề liên quan giúp kiểm tra khả năng phân biệt thông tin tương tự, xác định đúng mốc thời gian và kết hợp bằng chứng từ nhiều tài liệu.

## 2. Thống kê corpus

| Chỉ số | Giá trị |
| --- | ---: |
| Số tài liệu Markdown | 30 |
| Số từ (tách theo khoảng trắng) | 33.064 |
| Số chunks | 228 |
| Chunk size / overlap | 256 / 32 tokens |
| Tokens mỗi chunk (min / max / trung bình) | 89 / 256 / 204,39 |
| Embedding matrix | 228 × 384, float32 |
| Số nhóm tài liệu hoặc chunk trùng chính xác | 0 |

Các tài liệu có ngày giả lập từ 01/09 đến 20/11/2026. [Ground truth timeline](../data/datasets/meeting_full/ground_truth_timeline.md) ghi 86 sự kiện kèm đoạn bằng chứng trong transcript.

## 3. Bộ câu hỏi v1.0

| Nhóm | Mục tiêu đánh giá | Số câu |
| --- | --- | ---: |
| Single-fact | Tìm một thông tin trực tiếp | 40 |
| Paraphrased | Tìm thông tin được diễn đạt khác từ khóa gốc | 30 |
| Multi-hop | Kết hợp bằng chứng từ ít nhất hai tài liệu | 24 |
| Temporal | Xác định đúng thứ tự hoặc trạng thái theo thời gian | 18 |
| Distractor | Phân biệt các thông tin gần giống nhau | 15 |
| Unanswerable | Từ chối khi corpus không có đáp án | 18 |
| **Tổng** | | **145** |

Trong đó có 127 câu answerable và 18 câu unanswerable. Nhãn truy xuất gồm 341 cặp query–chunk grade 2 và 174 cặp grade 1; các cặp không được gán nhãn có grade 0.

## 4. Cấu trúc và kiểm tra dữ liệu

- [documents/](../data/datasets/meeting_full/documents/): đầu vào duy nhất của KB Builder.
- [cases_v1_145.jsonl](../data/datasets/meeting_full/evaluation/cases_v1_145.jsonl): câu hỏi, đáp án tham chiếu, nhãn và bằng chứng.
- [manifest_v1_145.json](../data/datasets/meeting_full/evaluation/manifest_v1_145.json): nguồn gốc và checksum của bộ đánh giá.

Đã kiểm tra 30 document ID và 228 chunk ID duy nhất, không có tài liệu trùng byte hay chunk trùng văn bản. Ground truth không xuất hiện trong corpus. Tái build cùng đầu vào cho ba file JSONL giống nhau từng byte; embedding cache được giữ nguyên khi chốt bộ v1.0.

## 5. Giới hạn

Đây là dữ liệu tự xây dựng, không phải biên bản doanh nghiệp thật. Văn phong tương đối đồng đều và các chủ đề tập trung vào một dự án. Việc rà nhãn gồm kiểm tra cấu trúc, trích dẫn nguyên văn và các mốc chính, chưa có đánh giá ngữ nghĩa độc lập cho toàn bộ nhãn.

Tập v1.0 được chọn từ các câu có kết quả Generation hợp lệ ở cả hai phương pháp, sau lần chạy ban đầu. Vì vậy có nguy cơ selection bias. Fixture gốc vẫn được giữ để truy vết; xem [quy trình đánh giá](meeting_full_evaluation_protocol.md) để biết phạm vi so sánh.
