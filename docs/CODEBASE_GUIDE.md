# Hướng dẫn đọc source code

SupportRAG có hai luồng xử lý chính: xây dựng Knowledge Base từ tài liệu và trả lời câu hỏi trên Knowledge Base đã xây dựng. Tài liệu này giúp người đọc tìm đúng phần code tương ứng với từng luồng.

## 1. Xây dựng Knowledge Base

```text
Upload tài liệu → Đọc nội dung → Chia chunks → Tạo embeddings → KB sẵn sàng
```

| File (trong `support_rag/`) | Vai trò |
| --- | --- |
| `services/kb_management.py` | Điều phối tạo KB, upload, build và cập nhật trạng thái. |
| `ingestion/document_loader.py` | Đọc PDF có text layer, TXT, Markdown và giữ thông tin nguồn. |
| `ingestion/chunking.py` | Chia văn bản theo cấu trúc, giới hạn token và overlap. |
| `ingestion/knowledge_base.py` | Tạo, đọc và kiểm tra các file dữ liệu của KB. |
| `services/resources.py` | Nạp KB, model và cache; tái sử dụng tài nguyên trong tiến trình. |
| `retrieval/dense.py` | Tạo embedding bằng E5 và tìm kiếm cosine similarity. |
| `retrieval/embedding_cache.py` | Lưu và đọc embedding cùng chunk ID tương ứng. |

Metadata và trạng thái KB được quản lý trong PostgreSQL qua `storage/kb_repository.py`. Nội dung tài liệu, chunks và embeddings nằm trên filesystem.

## 2. Truy xuất và sinh câu trả lời

```text
Câu hỏi → Retrieval → Top-K chunks → Tạo prompt → Groq → Kiểm tra đầu ra
```

`services/answer.py` điều phối toàn bộ luồng trả lời; `services/retrieval.py` thực hiện tìm kiếm theo phương pháp được chọn.

| File (trong `support_rag/`) | Vai trò |
| --- | --- |
| `retrieval/preprocessing.py` | Chuẩn hóa văn bản và tách token cho BM25. |
| `retrieval/bm25.py` | Xếp hạng chunks dựa trên từ khóa. |
| `retrieval/dense.py` | Encode câu hỏi và tìm chunks gần nhất trong không gian vector. |
| `retrieval/fusion.py` | Kết hợp hai ranking bằng Reciprocal Rank Fusion (RRF). |
| `retrieval/reranker.py` | Chấm lại hợp ứng viên BM25 và Dense bằng Cross-Encoder. |
| `generation/grounding.py` | Tạo prompt, giới hạn context, parse output và kiểm tra citation. |
| `generation/groq_client.py` | Gửi request tới Groq và xử lý lỗi từ provider. |

Hybrid RRF là phương pháp mặc định. Khi chọn Reranker, Cross-Encoder chấm candidate union trước khi lấy Top-K cuối cùng. Backend chỉ chấp nhận citation thuộc context thực sự đưa vào prompt; kiểm tra này không bảo đảm nội dung câu trả lời luôn đúng.

## 3. API, giao diện và database

| File | Vai trò |
| --- | --- |
| `support_rag/api/app.py` | Các endpoint FastAPI và xử lý lỗi HTTP. |
| `support_rag/api/schemas.py` | Kiểm tra dữ liệu request/response bằng Pydantic. |
| `support_rag/core/` | Cấu hình, kiểu dữ liệu, đọc/ghi file và hash dùng chung. |
| `support_rag/storage/db.py` | Kết nối, session và transaction PostgreSQL. |
| `support_rag/storage/models.py` | Schema của bảng `knowledge_bases` và `documents`. |
| `frontend/app.py` | Giao diện Streamlit. |
| `frontend/api_client.py` | Gọi Backend qua HTTP. |
| `frontend/state.py` | Quản lý trạng thái chat theo KB trong phiên hiện tại. |
| `alembic/` | Database migrations. |

Frontend không truy cập trực tiếp database, model hoặc filesystem của Backend. Việc gửi context tới Groq yêu cầu bật quyền gửi dữ liệu trong cấu hình.

## 4. Code thực nghiệm

Phần `support_rag/evaluation/` sử dụng lại các module xử lý của ứng dụng để đo chất lượng, không tham gia phục vụ request HTTP.

- `evaluation/retrieval/`: chạy benchmark và tính Recall, MRR, nDCG, Evidence Coverage.
- `evaluation/answer/`: kiểm tra dataset, chạy Generation, quản lý kết quả, xuất phiếu chấm và tổng hợp metrics.
- `scripts/experiments/`: các lệnh chạy thực nghiệm và tính lại kết quả v1.0 từ dữ liệu đã lưu.

Các lệnh chuẩn bị và chạy demo nằm trong `scripts/`. Xem [cấu trúc repository](REPOSITORY_STRUCTURE.md) và [quy trình đánh giá](meeting_full_evaluation_protocol.md) để biết thêm chi tiết.
