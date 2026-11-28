# Bản đồ repository SupportRAG

SupportRAG là ứng dụng hỏi đáp tài liệu tổng quát. `meeting_full` là Knowledge Base mẫu và bộ benchmark synthetic M8; không phải giới hạn nghiệp vụ của ứng dụng. Xem [CODEBASE_GUIDE.md](CODEBASE_GUIDE.md) để hiểu trách nhiệm từng module và luồng xử lý.

```text
support-rag/
├── support_rag/
│   ├── api/                 # FastAPI, HTTP schemas
│   ├── core/                # Config, kiểu dữ liệu, IO dùng chung
│   ├── ingestion/           # Loader, chunking, KB builder/reader
│   ├── retrieval/           # BM25, E5, RRF, Cross-Encoder, cache
│   ├── generation/          # Grounding, citation, Groq client
│   ├── services/            # Search/answer, quản lý KB và model
│   ├── storage/             # PostgreSQL metadata và transactions
│   └── evaluation/
│       ├── retrieval/       # Metrics và benchmark meeting_full
│       └── answer/          # Runner M8, cohort và manual review
├── frontend/                # Streamlit; chỉ gọi FastAPI qua HTTP
├── scripts/
│   ├── prepare_demo.py
│   ├── build_knowledge_base.py
│   ├── encode_knowledge_base.py
│   ├── search_knowledge_base.py
│   └── experiments/        # M8 và fixture M7; không chạy khi API startup
├── alembic/                 # PostgreSQL migration
├── tests/                   # Unit/integration tests và fixture synthetic M7
├── docs/                    # Hướng dẫn, protocol, báo cáo M8
├── requirements/            # Backend, frontend, evaluation, dev
├── Dockerfile.backend        # Image FastAPI/Alembic; production package
├── Dockerfile.frontend       # Image Streamlit; chỉ có frontend/
├── compose.yaml              # PostgreSQL + seed KB mẫu + Backend + Frontend
├── docker/seed_runtime.py     # Kiểm chứng và sao chép meeting_full vào Docker volume
└── data/
    ├── datasets/meeting_full/
    │   ├── documents/       # 30 transcript synthetic; đầu vào KB
    │   ├── evaluation/      # 145 case v1.0, manifest và fixture M8 gốc; không đưa vào KB
    │   └── ground_truth_timeline.md
    ├── runtime/             # Uploads, KB artifacts, model, embedding cache (local)
    └── experiments/results/ # Run M8, attempts, 290 judgments (local)
```

## Quy tắc dữ liệu và Git

- `.gitignore` chỉ cho phép 30 transcript, `ground_truth_timeline.md`, fixture v1.0 cùng manifest, fixture M8 gốc và `tests/fixtures/` vào version control. Builder chỉ nhận `documents/`, không nhận ground truth hay evaluation cases.
- `data/runtime/`, `data/experiments/results/`, `.env`, `.venv`, secrets, checkpoints, uploads và caches chỉ giữ local. Không sửa kết quả M8 để phù hợp cấu trúc mới.
- API gọi Services; Services dùng Ingestion, Retrieval, Generation, Storage và Core. Evaluation dùng lại production modules nhưng không nằm trên đường phục vụ HTTP. Production không import Evaluation hoặc scripts.
- Code CSConDa/M2–M5 đã được chuyển vào backup/archive độc lập ngoài repository. Hai module `evaluation/retrieval/inputs.py` và `metrics.py` còn lại vì M8 sử dụng trực tiếp; thuật toán và công thức không đổi.

## Lưu trữ local và Docker

```text
Local:  PostgreSQL local ── metadata KB local
        data/runtime/ ────── uploads, KB artifacts, embedding cache local
                        └── models/ ───────────┐ bind chỉ đọc
Docker: postgres_data ───── metadata KB Docker  │
        runtime_data ─────── uploads, KB artifacts, embedding cache Docker
        Backend ──────────── runtime_data (ghi) + models/ (chỉ đọc)
        seed_runtime ─────── đọc bản meeting_full local đã kiểm chứng,
                             sao chép vào runtime_data trước khi Backend chạy
```

Hai môi trường không chia sẻ mutable runtime. `meeting_full` trong Docker là bản copy có kiểm chứng; KB managed local không được nhập tự động. `docker compose down` giữ cả hai volumes; không dùng `down -v` nếu cần giữ dữ liệu Docker.

Báo cáo có thể công khai: [Retrieval M8](meeting_full_retrieval_benchmark.md), [Generation M8](meeting_full_quality_evaluation.md), [protocol](meeting_full_evaluation_protocol.md). Raw artifacts cần được lưu riêng để kiểm chứng chi tiết. CLI M8 hiện nằm trong `scripts/experiments/`. Việc khôi phục code legacy dùng `RESTORE.md` trong backup cleanup ngoài repository; không đưa archive này lên GitHub.
