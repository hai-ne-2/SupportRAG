# SupportRAG

SupportRAG là hệ thống hỏi đáp trên tài liệu tiếng Việt, được xây dựng dựa trên kỹ thuật Retrieval-Augmented Generation (RAG).

Khi đọc một tài liệu dài, việc tìm kiếm một thông tin cụ thể đôi khi khá mất thời gian. Thay vì phải đọc lại toàn bộ tài liệu, người dùng có thể đặt câu hỏi trực tiếp và nhận được câu trả lời kèm theo nguồn tham khảo.

Thông qua đồ án này, mình muốn tìm hiểu cách xây dựng một hệ thống RAG hoàn chỉnh, từ xử lý tài liệu, truy xuất thông tin, sinh câu trả lời đến đánh giá chất lượng và triển khai ứng dụng.

## Demo



https://github.com/user-attachments/assets/d146aa13-1f07-47e1-9626-d6d1d700d1e5



## 1. Chức năng chính

- Upload tài liệu PDF có lớp văn bản, TXT và Markdown.
- Tạo và quản lý nhiều Knowledge Base độc lập.
- Kết hợp tìm kiếm từ khóa và tìm kiếm ngữ nghĩa.
- Cải thiện kết quả truy xuất bằng Cross-Encoder Reranking.
- Sinh câu trả lời kèm trích dẫn nguồn.
- Từ chối trả lời khi không đủ thông tin.
- Hiển thị các đoạn văn bản được truy xuất và thời gian xử lý.
- Lưu trữ Knowledge Base để sử dụng lại sau khi khởi động hệ thống.
## 2. Kiến trúc hệ thống

```mermaid
flowchart TB
    U["Người dùng / Browser"]

    subgraph Docker["Docker Compose"]
        F["Streamlit Frontend"]
        B["FastAPI Backend"]
        P[("PostgreSQL")]
        S[("Runtime Storage")]

        F <-->|REST API| B
        B <-->|Metadata| P
        B <-->|Đọc / Ghi dữ liệu| S
    end

    U <--> F
    B <-->|Request / Response| G["Groq API"]
    M["Local Model Checkpoints"] -->|Read-only mount| B

    style U fill:#64748b,color:#fff
    style F fill:#2563eb,color:#fff
    style B fill:#059669,color:#fff
    style P fill:#7c3aed,color:#fff
    style S fill:#7c3aed,color:#fff
    style G fill:#ea580c,color:#fff
    style M fill:#64748b,color:#fff
```

| Thành phần | Trách nhiệm |
|---|---|
| Streamlit | Giao diện tương tác với người dùng. |
| FastAPI | Quản lý Knowledge Base, xử lý tài liệu và thực thi RAG Pipeline. |
| PostgreSQL | Lưu metadata của tài liệu và trạng thái Knowledge Base. |
| Runtime Storage | Lưu tài liệu gốc, chunks và embedding cache thông qua Docker Volume. |
| Local Model Checkpoints | Lưu trọng số của E5 và Cross-Encoder trên máy host. |
| Groq API | Sinh câu trả lời dựa trên câu hỏi và context được truy xuất. |

Frontend, Backend và PostgreSQL được triển khai trong ba container độc lập bằng Docker Compose.

Toàn bộ quá trình xử lý tài liệu, tạo embedding, retrieval và reranking được thực hiện trên CPU local. Chỉ quá trình sinh câu trả lời sử dụng Groq API.

## 3. RAG Pipeline

### Document Ingestion

```mermaid
flowchart LR
    A[PDF / TXT / MD] --> B[Document Loader]
    B --> C[Text Chunking]
    C --> D[E5 Embedding]
    C --> E[(KB Artifacts)]
    D --> F[(Embedding Cache)]
```

Tài liệu được đọc và chia thành các đoạn văn bản nhỏ. Mỗi đoạn lưu kèm metadata để xác định tài liệu và vị trí nguồn.

Mô hình multilingual E5-small được sử dụng để tạo embedding 384 chiều. Các embedding được lưu lại nhằm tránh tính toán nhiều lần.

### Retrieval và Generation

```mermaid
flowchart TD
    Q[User Query] --> B[BM25 Retrieval]
    Q --> D[Dense Retrieval - E5]
    B --> H[RRF Fusion]
    D --> H
    H -->|Hybrid| K[Top-K Chunks]
    B --> J[Candidate Union]
    D --> J
    J -->|Hybrid + Reranker| C[Cross-Encoder]
    C --> K
    K --> P[Context Assembly]
    P --> L[Groq LLM]
    L --> V[Grounding and Citation Validation]
    V --> A[Answer with Sources / Refusal]
    V -->|Invalid response| Z[Validation Error]
```

Hệ thống hỗ trợ bốn phương pháp truy xuất:

| Phương pháp | Mô tả |
|---|---|
| BM25 | Tìm kiếm dựa trên từ khóa |
| Dense Retrieval | Tìm kiếm ngữ nghĩa bằng embedding và cosine similarity |
| Hybrid Retrieval | Kết hợp BM25 và Dense bằng Reciprocal Rank Fusion |
| Hybrid + Reranker | Xếp hạng lại toàn bộ hợp ứng viên BM25 và Dense bằng Cross-Encoder trước khi chọn Top-K |

Các đoạn văn bản được lựa chọn sẽ được đưa vào prompt để LLM sinh câu trả lời. Backend kiểm tra định dạng đầu ra và tính hợp lệ của citation trước khi trả kết quả cho người dùng.

## 4. Thực nghiệm và đánh giá

### Dataset

Để đánh giá hệ thống, mình sử dụng bộ dữ liệu giả lập `meeting_full`, mô phỏng các cuộc họp trong quá trình phát triển một dự án phần mềm.

| Thành phần | Số lượng |
|---|---:|
| Tài liệu | 30 |
| Chunks | 228 |
| Câu hỏi đánh giá v1.0 | 145 (127 có đáp án, 18 cần từ chối) |
| Số chiều embedding | 384 |

Bộ câu hỏi được thiết kế để kiểm tra nhiều tình huống truy xuất và suy luận:

| Nhóm câu hỏi | Số lượng |
|---|---:|
| Single-fact — thông tin trực tiếp | 40 |
| Paraphrased — diễn đạt lại | 30 |
| Multi-hop — kết hợp nhiều nguồn | 24 |
| Temporal — thông tin thay đổi theo thời gian | 18 |
| Distractor — thông tin dễ gây nhầm lẫn | 15 |
| Unanswerable — không đủ bằng chứng | 18 |
| **Tổng cộng** | **145** |

Chỉ 30 tài liệu nguồn được đưa vào Knowledge Base; câu hỏi và ground truth dùng riêng cho đánh giá.

Dữ liệu đánh giá: [145 câu hỏi](data/datasets/meeting_full/evaluation/cases_v1_145.jsonl) và [manifest](data/datasets/meeting_full/evaluation/manifest_v1_145.json).

### Retrieval Evaluation

Kết quả được tổng hợp lại từ rankings đã lưu trên 127 câu hỏi có thể trả lời:

| Phương pháp | Recall@1 | Recall@3 | Recall@5 | MRR@5 | nDCG@5 |
|---|---:|---:|---:|---:|---:|
| BM25 | 0.1831 | 0.5039 | 0.6325 | 0.5911 | 0.5373 |
| Dense E5 | 0.2205 | 0.4652 | 0.5518 | 0.6483 | 0.5222 |
| Hybrid RRF | **0.2408** | 0.5322 | 0.6339 | **0.6946** | 0.5875 |
| Hybrid + Reranker | 0.2336 | **0.5466** | **0.6896** | 0.6890 | **0.6101** |

Hybrid RRF đạt Recall@1 và MRR@5 cao nhất. Cross-Encoder Reranking cải thiện Recall@5 và nDCG@5 nhưng không vượt Hybrid ở mọi chỉ số.

### Answer Quality Evaluation

So sánh chất lượng câu trả lời giữa Hybrid Retrieval và Hybrid kết hợp Reranker:

| Metric | Hybrid | Hybrid + Reranker |
|---|---:|---:|
| Correctness | 58.27% | **63.39%** |
| Faithfulness | 82.44% | **85.56%** |
| Citation Support | 77.10% | **82.96%** |
| Retrieval Latency (p50) | **21.84 ms** | 832.66 ms |
| Service total latency (p50) | **1.002 s** | 1.813 s |

Reranker cải thiện chất lượng câu trả lời tổng thể nhưng làm tăng đáng kể thời gian truy xuất. Vì vậy, Hybrid Retrieval được chọn làm phương pháp mặc định, còn Cross-Encoder Reranking là tùy chọn khi người dùng ưu tiên chất lượng hơn tốc độ.

Kết quả trên không cho thấy Reranker cải thiện Correctness đối với nhóm câu hỏi Multi-hop.

**Phạm vi đánh giá:** 145 câu được chọn sau khi quan sát lỗi Generation, chỉ giữ các câu có kết quả hợp lệ ở cả hai phương pháp (290 responses); cách chọn này có thể gây selection bias. Correctness tính trên 127 câu answerable (thang 0–2); Faithfulness và Citation Support tính theo atomic claims, với mẫu số có thể khác nhau giữa hai phương pháp. Việc chấm điểm có ChatGPT hỗ trợ và người thực hiện phê duyệt, không phải đánh giá độc lập. Latency là thời gian service ghi nhận trong thực nghiệm lịch sử, không gồm startup hay HTTP; chưa phản ánh tải production. Kết quả có trước các cải tiến xử lý đầu ra của phiên bản hiện tại.

Chi tiết:

- [Dataset Audit](docs/meeting_full_dataset_audit.md)
- [Evaluation Protocol](docs/meeting_full_evaluation_protocol.md)
- [Retrieval Benchmark](docs/meeting_full_retrieval_benchmark.md)
- [Answer Quality Evaluation](docs/meeting_full_quality_evaluation.md)

## 5. Công nghệ sử dụng

| Thành phần | Công nghệ |
|---|---|
| Programming Language | Python 3.12 |
| Sparse Retrieval | BM25 |
| Embedding Model | multilingual-e5-small |
| Ranking Fusion | Reciprocal Rank Fusion (RRF) |
| Reranking Model | mMARCO mMiniLMv2 |
| Deep Learning | PyTorch, Sentence Transformers |
| LLM | Groq API |
| Backend | FastAPI |
| Database | PostgreSQL, SQLAlchemy |
| Database Migration | Alembic |
| Frontend | Streamlit |
| Deployment | Docker Compose |
| Testing | Pytest |

## 6. Cài đặt và sử dụng

### Yêu cầu

- Python 3.12
- Docker và Docker Compose
- Kết nối Internet để tải model lần đầu
- Groq API key để sinh câu trả lời (không cần cho build KB hoặc retrieval)

### Chuẩn bị môi trường và dữ liệu mẫu

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements/backend.txt
python scripts/prepare_demo.py
python scripts/prepare_demo.py --check-only
```

Script sẽ tải model checkpoints theo revision cố định, kiểm tra tính toàn vẹn, xây dựng Knowledge Base mẫu và tạo embedding cache. Những tài nguyên hợp lệ đã tồn tại sẽ được tái sử dụng.

### Cấu hình biến môi trường

```bash
cp .env.example .env
```

Cấu hình các biến cần thiết trong `.env`:

```env
GROQ_API_KEY=your_api_key
SUPPORTRAG_DOCKER_DB_PASSWORD=your_url_safe_password
SUPPORTRAG_ALLOW_KB_TO_GROQ=1
```

Giữ các cấu hình mặc định trong `.env.example`; nếu cần, đặt `SUPPORTRAG_DOCKER_UID` và `SUPPORTRAG_DOCKER_GID` phù hợp để backend có quyền ghi volume. Chỉ bật quyền gửi các đoạn tài liệu tới Groq khi đã kiểm tra quyền sử dụng tài liệu. Không commit file `.env` lên GitHub.

### Khởi động ứng dụng

```bash
docker compose build backend frontend
docker compose up -d
```

Truy cập:

- Giao diện người dùng: `http://127.0.0.1:8501`
- FastAPI Swagger UI: `http://127.0.0.1:8000/docs`

Người dùng có thể sử dụng Knowledge Base mẫu `meeting_full` hoặc tạo Knowledge Base mới từ tài liệu của mình.

### Dừng ứng dụng

```bash
docker compose down
```

Metadata PostgreSQL nằm trong volume `postgres_data`; uploads, KB artifacts và embedding cache nằm trong volume `runtime_data`. Model checkpoints được mount chỉ đọc từ host. Dữ liệu Docker độc lập với môi trường chạy bằng `.venv`.

Dữ liệu vẫn được lưu trong Docker Volumes. Không sử dụng `down -v` nếu muốn giữ lại các Knowledge Base.

## 7. Cấu trúc thư mục

```text
support-rag/
├── support_rag/
│   ├── api/               # REST API, request/response schemas
│   ├── core/              # Cấu hình và các thành phần dùng chung
│   ├── ingestion/         # Đọc tài liệu, chunking, xây dựng Knowledge Base
│   ├── retrieval/         # BM25, Dense E5, RRF, Cross-Encoder, embedding cache
│   ├── generation/        # Prompt, Groq LLM, xử lý đầu ra và citation
│   ├── services/          # Điều phối các pipeline và nghiệp vụ hệ thống
│   ├── storage/           # Quản lý metadata và lưu trữ dữ liệu
│   └── evaluation/        # Đánh giá Retrieval và Answer Quality
│
├── frontend/              # Giao diện người dùng với Streamlit
├── scripts/               # Các CLI chuẩn bị dữ liệu và chạy thực nghiệm
├── tests/                 # Unit tests và Integration tests
├── docs/                  # Tài liệu kỹ thuật và báo cáo thực nghiệm
├── data/                  # Dataset, checkpoints, cache và runtime artifacts
├── alembic/               # Quản lý database migrations
├── docker/                # Khởi tạo tài nguyên cho Docker
├── requirements/          # Dependencies theo từng thành phần
│
├── Dockerfile.backend     # Build image cho FastAPI Backend
├── Dockerfile.frontend    # Build image cho Streamlit Frontend
├── compose.yaml           # Điều phối các Docker containers
├── .dockerignore          # Loại trừ file khỏi Docker build context
├── .gitignore             # Loại trừ file khỏi Git
├── .env.example           # Mẫu cấu hình biến môi trường
├── requirements.txt      # Dependencies tổng hợp
└── README.md              # Giới thiệu và hướng dẫn sử dụng
```

Xem thêm [Codebase Guide](docs/CODEBASE_GUIDE.md) và [Repository Structure](docs/REPOSITORY_STRUCTURE.md).

## 8. Kiểm thử

Hệ thống đã vượt qua 475 automated tests (0 failed, 0 skipped) trong môi trường phát triển, bao gồm kiểm thử thuật toán truy xuất, xử lý tài liệu, API, database và cơ chế kiểm tra câu trả lời.

Khả năng chuẩn bị tài nguyên và triển khai Docker từ một bản sao repository sạch cũng đã được kiểm chứng.

## 9. Hạn chế

- Chưa hỗ trợ OCR đối với PDF dạng ảnh scan.
- Dense Retrieval sử dụng exact cosine search, chưa sử dụng ANN index.
- Quá trình build Knowledge Base chạy đồng bộ trên CPU.
- Chưa hỗ trợ conversational retrieval hoặc lưu lịch sử chat lâu dài.
- Chưa có xác thực và phân quyền người dùng, chỉ phù hợp cho demo local.
- Prompt hiện còn dùng vai trò trợ lý hỗ trợ khách hàng, chưa được tối ưu riêng cho mọi lĩnh vực.
- Citation hợp lệ không đồng nghĩa với nội dung câu trả lời luôn chính xác.
- Chất lượng hệ thống mới được đánh giá định lượng trên dữ liệu giả lập. Các raw responses và judgments không được công bố nên khả năng kiểm chứng độc lập còn hạn chế.
