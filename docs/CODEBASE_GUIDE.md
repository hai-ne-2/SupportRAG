# Hướng dẫn đọc source SupportRAG

SupportRAG trả lời câu hỏi trên tài liệu PDF có text layer, TXT và Markdown. `meeting_full` là bộ dữ liệu synthetic mẫu và benchmark M8; người dùng có thể tạo Knowledge Base (KB) khác qua API. [Bản đồ thư mục và quy tắc dữ liệu](REPOSITORY_STRUCTURE.md) nằm trong tài liệu riêng.

## Luồng chính

```mermaid
flowchart LR
  F[PDF / TXT / MD] --> L[ingestion/document_loader.py]
  L --> C[ingestion/chunking.py]
  C --> K[ingestion/knowledge_base.py]
  K --> E[services/resources.py + retrieval/embedding_cache.py]
  E --> R[services/retrieval.py]
  Q[Câu hỏi] --> A[api/app.py]
  A --> R
  R --> B[retrieval/: BM25 + E5 + RRF + tùy chọn reranker]
  B --> S[services/answer.py]
  S --> G[generation/grounding.py]
  G --> X[generation/groq_client.py]
  X --> V[Kiểm tra answer và citation]
  V --> A
```

`frontend/app.py` chỉ gọi FastAPI qua `frontend/api_client.py`. `services/kb_management.py` quản lý upload/build; `storage/` lưu metadata và trạng thái vào PostgreSQL, còn file gốc, KB artifacts và embeddings ở filesystem. KB `meeting_full` là prebuilt, chỉ đọc. Groq chỉ nhận context khi bật opt-in riêng. Test tự động không gọi Groq.

## File Python trong package chính

Các đường dẫn trong bảng dưới đây tính từ `support_rag/`. `__init__.py` đánh dấu package, trừ `api/__init__.py` xuất app cho Uvicorn; chúng không load model.

| File | Nhiệm vụ chính | Được dùng bởi |
| --- | --- | --- |
| `api/app.py` | FastAPI, lifespan, routes, chuyển lỗi service thành HTTP status. | Uvicorn, frontend qua HTTP |
| `api/schemas.py` | Pydantic request/response và validation. | `api/app.py` |
| `core/config.py` | Đường dẫn, model metadata và cấu hình từ môi trường. | Services, CLI, Evaluation |
| `core/io.py` | Hash và ghi JSON/JSONL an toàn. | Ingestion, cache, evaluation |
| `core/models.py` | Kiểu dữ liệu document và retrieval hit chung. | Retrieval, Services |
| `ingestion/artifacts.py` | Đọc corpus JSONL và kiểm tra ID/schema. | KB reader, tests |
| `ingestion/document_loader.py` | Đọc PDF/TXT/MD, giữ trang và nguồn. | KB builder, upload |
| `ingestion/chunking.py` | Cắt text theo cấu trúc, token budget và overlap. | KB builder |
| `ingestion/knowledge_base.py` | Tạo/đọc/kiểm tra artifacts, IDs và hashes của KB. | Services, CLI |
| `retrieval/preprocessing.py` | Chuẩn hóa và tokenizer BM25; còn cấu hình E2 lịch sử. | BM25, tests |
| `retrieval/bm25.py` | Xây chỉ mục và xếp hạng BM25. | Services |
| `retrieval/dense.py` | Validate checkpoint E5, encode prefix và tìm kiếm cosine. | Services, CLI |
| `retrieval/embedding_cache.py` | Lưu/đọc vectors gắn với chunk ID và metadata. | Services, CLI |
| `retrieval/fusion.py` | Hợp kết quả BM25/Dense bằng RRF. | Services |
| `retrieval/reranker.py` | Candidate union và Cross-Encoder reranking. | Services |
| `generation/grounding.py` | Giới hạn prompt, parse output, refusal và kiểm tra citation. | Answer Services, Evaluation |
| `generation/groq_client.py` | Gọi Groq, phân loại lỗi, trả usage; không lưu key. | Answer Services, runner M8 |
| `services/resources.py` | Load KB/model/cache local, tái sử dụng trong tiến trình. | API, CLI, Evaluation |
| `services/retrieval.py` | Điều phối bốn cách search và gắn metadata nguồn. | API, Answer Services, CLI |
| `services/answer.py` | Ghép retrieval, prompt, LLM, citation và quyền gửi dữ liệu. | API, runner M8 |
| `services/kb_management.py` | Tạo KB, upload, build, trạng thái và phục hồi lỗi. | API |
| `storage/db.py` | Engine, session/transaction PostgreSQL. | KB Management, Alembic |
| `storage/models.py` | Bảng `knowledge_bases` và `documents`. | Storage, Alembic |
| `storage/kb_repository.py` | Thao tác metadata KB/document và cập nhật trạng thái có điều kiện. | KB Management |
| `evaluation/retrieval/meeting_benchmark.py` | Chạy benchmark Retrieval `meeting_full` offline. | CLI M8 |
| `evaluation/retrieval/meeting_metrics.py` | Recall, MRR, graded nDCG, evidence coverage M8. | Meeting benchmark |
| `evaluation/retrieval/metrics.py` | Metrics ID-based dùng chung; M8 gọi Recall/MRR từ đây. | Meeting metrics, tests |
| `evaluation/retrieval/inputs.py` | Kiểu `Query` và đọc qrels/split cũ; giữ vì `metrics.py` còn phụ thuộc. | Shared metrics, tests |
| `evaluation/answer/meeting_dataset.py` | Validate fixture M8 gốc 150 case hoặc profile v1.0 145 case và nhãn. | Runner M8, kiểm chứng v1.0 |
| `evaluation/answer/meeting_setup.py` | Chuẩn bị input/manifest của run. | Runner M8 |
| `evaluation/answer/meeting_runner.py` | Chạy từng query–method, chụp context và trạng thái. | `full_run.py` |
| `evaluation/answer/full_run.py` | Attempts, resume, quota, summary của run Generation. | CLI M8 |
| `evaluation/answer/recovery_policy.py` | Policy phục hồi có version, không sửa manifest cũ. | `full_run.py` |
| `evaluation/answer/quality_cohort.py` | Chốt cohort 145 câu có đủ hai đáp án. | CLI M8 |
| `evaluation/answer/manual_review.py` | Xuất phiếu, validate và import điểm đã duyệt. | CLI M8 |
| `evaluation/answer/meeting_metrics.py` | Tổng hợp Generation, refusal, latency và điểm thủ công. | CLI M8 |
| `evaluation/answer/cases.py` | Đọc fixture synthetic M7 nhỏ. | M7 runner, tests |
| `evaluation/answer/runner.py` | Chạy Oracle/Retrieved Context với Fake LLM. | CLI M7, tests |
| `evaluation/answer/metrics.py` | Metric tự động cho câu trả lời và refusal. | M7/M8 runners |

Ngoài các file trên còn có `support_rag/__init__.py` và `__init__.py` của từng package. `evaluation/` là đường đo lường offline, không phải dependency của production API.

## Các entry point khác

| Nhóm | File | Vai trò |
| --- | --- | --- |
| Frontend | `frontend/app.py`, `api_client.py`, `state.py` | UI Streamlit, HTTP client, session chat theo KB. |
| Migration | `alembic/env.py`, `alembic/versions/0001_kb_metadata.py` | Áp dụng schema PostgreSQL; không dùng `create_all` thay migration. |
| CLI demo | `scripts/prepare_demo.py`, `build_knowledge_base.py`, `encode_knowledge_base.py`, `search_knowledge_base.py` | Chuẩn bị checkpoint/KB/cache từ bản clone, rồi thử tìm kiếm local. |
| CLI Evaluation | `scripts/experiments/reaggregate_meeting_v1.py` | Tính lại Retrieval metrics v1.0 từ rankings M8 đã lưu, không inference. |
| CLI M8 lịch sử | `scripts/experiments/run_meeting_retrieval.py`, `run_meeting_full_generation.py`, `export_meeting_quality_cohort.py` | Benchmark 150 câu gốc, resume và xuất cohort/review. |
| CLI M7 | `scripts/experiments/run_answer_evaluation.py` | Kiểm thử fixture synthetic bằng Fake LLM. |
| Tests | `tests/test_kb_management_api.py`, `test_kb_postgres_integration.py`, `test_frontend.py`, `test_knowledge_base_retrieval.py`, `test_generation_api.py`, `test_meeting_full_generation.py` | Giữ contract ứng dụng và tính tái lập M8. Các file `test_*.py` khác bảo vệ từng module nhỏ. |

**Nên đọc sâu trước phỏng vấn:** `ingestion/knowledge_base.py`, `retrieval/{bm25,dense,fusion,reranker}.py`, `services/{resources,retrieval,answer,kb_management}.py`, `generation/{grounding,groq_client}.py`, `api/app.py`, `frontend/{app,api_client}.py`. **Biết chức năng:** Core, Storage, cache, schemas, evaluation M8. **Không cần đọc sâu ban đầu:** tests, CLI lịch sử M7, `__init__.py`.

Các báo cáo [dataset](meeting_full_dataset_audit.md), [Retrieval](meeting_full_retrieval_benchmark.md), [Generation](meeting_full_quality_evaluation.md) và [protocol](meeting_full_evaluation_protocol.md) giữ nguyên provenance, mẫu số và giới hạn của M8. Không dùng raw results làm dependency startup.
