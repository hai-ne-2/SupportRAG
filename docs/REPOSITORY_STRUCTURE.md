# Cấu trúc repository

Repository được chia thành ba phần: code ứng dụng, code thực nghiệm và các thành phần triển khai. Dữ liệu phát sinh khi sử dụng được lưu riêng, không đưa lên GitHub.

## 1. Cây thư mục

```text
support-rag/
├── support_rag/
│   ├── api/                   # REST API và schemas
│   ├── core/                  # Cấu hình, kiểu dữ liệu và IO dùng chung
│   ├── ingestion/             # Đọc tài liệu, chunking, quản lý KB artifacts
│   ├── retrieval/             # BM25, E5, RRF, Cross-Encoder và cache
│   ├── generation/            # Prompt, Groq, xử lý output và citation
│   ├── services/              # Điều phối nghiệp vụ và pipeline
│   ├── storage/               # PostgreSQL metadata và transactions
│   └── evaluation/
│       ├── retrieval/         # Benchmark và retrieval metrics
│       └── answer/            # Generation runner và đánh giá câu trả lời
├── frontend/                  # Streamlit và HTTP client
├── scripts/
│   ├── prepare_demo.py        # Chuẩn bị model, KB mẫu và cache
│   ├── build_knowledge_base.py # Xây dựng KB từ tài liệu
│   ├── encode_knowledge_base.py # Tạo embeddings
│   ├── search_knowledge_base.py # Thử truy xuất local
│   └── experiments/          # CLI thực nghiệm
├── data/
│   ├── datasets/meeting_full/
│   │   ├── documents/         # 30 tài liệu giả lập
│   │   ├── evaluation/        # Câu hỏi, nhãn và manifest
│   │   └── ground_truth_timeline.md
│   ├── runtime/              # Tài nguyên và dữ liệu chạy (local)
│   └── experiments/results/  # Kết quả thực nghiệm thô (local)
├── tests/                     # Unit tests, integration tests và fixtures
├── docs/                      # Hướng dẫn code và báo cáo thực nghiệm
├── alembic/                   # Database migrations
├── docker/                    # Khởi tạo KB mẫu trong Docker
├── requirements/              # Dependencies theo từng thành phần
├── Dockerfile.backend         # Image FastAPI
├── Dockerfile.frontend        # Image Streamlit
├── compose.yaml               # Cấu hình triển khai Docker Compose
├── .dockerignore              # File loại khỏi Docker build context
├── .gitignore                 # File loại khỏi Git
├── .env.example               # Mẫu biến môi trường
├── alembic.ini                # Cấu hình migration
├── requirements.txt           # Entry point cài dependencies
└── README.md                  # Giới thiệu và hướng dẫn chạy
```

`runtime/` và `experiments/results/` là thư mục local, không có sẵn trong bản clone GitHub.

## 2. Phân chia dữ liệu

| Dữ liệu | Nơi lưu |
| --- | --- |
| Metadata và trạng thái KB, tài liệu | PostgreSQL |
| Tài liệu upload, chunks và embeddings | Filesystem / `runtime_data` volume |
| Model checkpoints E5, Cross-Encoder | Filesystem trên máy host |
| Dataset giả lập và nhãn đánh giá | `data/datasets/meeting_full/` |
| Rankings, responses và phiếu chấm | `data/experiments/results/` (local) |

Khi build KB mẫu, chỉ thư mục `documents/` được dùng làm đầu vào. Câu hỏi, nhãn và ground truth không được đưa vào corpus.

## 3. Local và Docker

| Thành phần | Chạy trực tiếp | Chạy Docker |
| --- | --- | --- |
| Database | PostgreSQL local | Volume `postgres_data` |
| Dữ liệu KB | `data/runtime/` | Volume `runtime_data` |
| Model | Checkpoints trên host | Bind mount chỉ đọc từ host |

Hai môi trường có database và dữ liệu KB độc lập. Khi khởi tạo Docker, `docker/seed_runtime.py` kiểm tra rồi sao chép KB mẫu `meeting_full` và cache vào volume. KB cá nhân tạo ở local không tự động chuyển vào Docker.

`docker compose down` giữ dữ liệu trong named volumes; `docker compose down -v` xóa các volumes của project.

## 4. Quy tắc đưa file lên GitHub

Chỉ công khai source code, cấu hình mẫu, tài liệu, tests và dataset giả lập đã được chọn. API key, `.env`, virtualenv, checkpoints, tài liệu người dùng, cache và kết quả thực nghiệm thô được giữ local.

Xem [hướng dẫn đọc source code](CODEBASE_GUIDE.md) để biết vai trò của từng module.
