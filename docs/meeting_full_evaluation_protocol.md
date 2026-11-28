# Protocol đánh giá Meeting Full (M8.4b)

> Trạng thái: protocol M8 lịch sử bên dưới dùng fixture gốc 150 câu. Phiên bản v1.0 chính thức dùng `evaluation/cases_v1_145.jsonl` và `evaluation/manifest_v1_145.json`: 145 câu (127 answerable, 18 unanswerable), lọc từ cohort `quality_145_v1`. Công thức và rubric không đổi; các mẫu số 130/150 trong mô tả M8 bên dưới được hiểu là lịch sử, khi áp dụng v1.0 thay bằng 127/145. Run gốc `full_v3_groq20b` thành công 295/300; 290 response của cohort đã được ChatGPT hỗ trợ chấm và người dùng phê duyệt. Tập đã lọc có nguy cơ selection bias. Xem [Retrieval benchmark](meeting_full_retrieval_benchmark.md) và [Answer Quality Evaluation M8.5](meeting_full_quality_evaluation.md).

> Các mục nhắc Gemini bên dưới ghi lại protocol và pilot lịch sử của M8. Script pilot và Gemini client đã được archive; ứng dụng hiện tại chỉ dùng Groq. Không chạy các lệnh Gemini lịch sử từ repository đã cleanup.

## Phạm vi và đơn vị đánh giá

Corpus cố định là 228 chunks của Knowledge Base `meeting_full`, được tạo từ 30 transcript trong `data/datasets/meeting_full/documents/`. Các fixture trong `data/datasets/meeting_full/evaluation/` nằm ngoài `documents/`; không được đưa câu hỏi, nhãn hay timeline vào KB. Mỗi dòng là một query có ID riêng. Giữ nguyên preprocessing, E5, BM25, RRF, Cross-Encoder và prompt trong lần đánh giá đầu tiên. Không chỉnh câu hỏi/nhãn theo kết quả retriever.

Fixture sau rà nhãn M8.4c.1 được đóng băng theo SHA-256 `6e98f2919f09477897059e5801e49f20ca91a261f2f9e487db9275deaa55f2b6`: 150 query (130 có đáp án, 20 cần từ chối), 353 cặp query–chunk grade 2 và 180 cặp grade 1. Nhãn grade 0 là ngầm định cho các cặp còn lại. Kết quả benchmark cần ghi hash này cùng hash KB và phiên bản code. Fixture M8.4b trước rà nhãn có SHA-256 `8cd57f8aa88b5e437dde5f4532fe0ccfe985d51a0073e2a85d432fb715a16a5a`, 350 cặp grade 2 và 183 cặp grade 1.

### Lịch sử rà nhãn M8.4c.1

Ba nhãn dưới đây được sửa từ Grade 1 sang Grade 2 bằng cách đọc câu hỏi, đáp án và transcript, trước khi chạy Retrieval. Các quote và evidence groups trong fixture được cập nhật tương ứng. Grade 2 ở đây có nghĩa chunk tự trả lời được lựa chọn được hỏi; không đòi toàn bộ câu tham chiếu xuất hiện nguyên văn.

| Query | Chunk ID | Trước → sau | Bằng chứng nguyên văn | Lý do |
| --- | --- | --- | --- | --- |
| `mf-126` | `kb-meeting_full-chunk-528318a3d1c4de1c0919a6b1b65e47d09773d567b5e44b45bcdcb37f96860832` | 1 → 2 | “Nhóm giao An tiêu chí dữ liệu mới cho proof of concept; chưa phê duyệt bật cache.” | Câu hỏi hỏi PoC có đồng nghĩa bật cache trên staging không; kết luận này trả lời trực tiếp là không. |
| `mf-129` | `kb-meeting_full-chunk-c473f67f0e2a0159816e73558350a19dc916216b9b04430581cb40bf79541737` | 1 → 2 | “cờ tắt được áp dụng trên staging và request danh sách mới đi tới PostgreSQL qua đường cũ.” | Trạng thái tắt đã được áp dụng, trả lời trực tiếp lựa chọn tắt hay giữ rollout. |
| `mf-130` | `kb-meeting_full-chunk-c8b490c17e52a5098529cb600426e048befc4ccdd3513998cc76a4e421684f4f` | 1 → 2 | “PostgreSQL, PgBouncer và API chạy trên staging, Redis vẫn tắt theo quyết định 16/11.” | Báo cáo trạng thái ngày 20/11 trả lời trực tiếp Redis có bật cho demo nội bộ không. |

| Category | Quy tắc phân biệt |
| --- | --- |
| `single_fact` | Một sự kiện trong một cuộc họp đủ trả lời; hỏi trực tiếp một quyết định, phân công hoặc trạng thái. |
| `paraphrased` | Một sự kiện đủ trả lời, nhưng câu hỏi diễn đạt khác từ khóa/tiêu đề trong transcript; không chỉ thay vài từ của một câu khác. |
| `multi_hop` | Cần kết hợp tối thiểu hai sự kiện ở **hai tài liệu khác nhau**; mỗi nhóm bằng chứng là một ý bắt buộc. |
| `temporal` | Cần xác định thứ tự hoặc trạng thái tại các mốc thời gian khác nhau, thường từ hai tài liệu. |
| `distractor` | Cần phân biệt trạng thái/đối tượng gần nhau; nhãn trực tiếp là sự kiện trả lời, nhãn mức 1 có thể là sự kiện dễ gây nhầm. |
| `unanswerable` | Transcript không nêu dữ kiện được hỏi; đáp án chuẩn là từ chối. Một quyết định phủ định có bằng chứng vẫn là **answerable**. |

`required_facts` và `reference_answer` chỉ dùng **sau** Retrieval/Generation. `evidence_groups` gồm các nhóm bắt buộc; mỗi nhóm có thể có nhiều `alternative_chunk_ids`, trong đó tìm được một ID là đủ cho nhóm đó. `relevance` là map `chunk_id → grade`: 0 ngầm định cho chunk không có trong map, 1 = bằng chứng hỗ trợ một phần/đúng chủ đề nhưng chưa trực tiếp trả lời, 2 = bằng chứng trực tiếp cho đáp án hoặc một ý bắt buộc. `relevant_chunk_ids` là các key có grade > 0. Qrels này được gán từ toàn bộ corpus, không suy ra từ output của retriever. Quote nguyên văn, source path và ID chunk được lưu trong từng case để kiểm toán. Với câu unanswerable, các trường đáp án và evidence rỗng; người rà nhãn tìm trên cả 30 transcript/228 chunks và ghi lý do vắng thông tin.

`reference_answer` là câu trả lời theo đúng nội dung được hỏi; `required_facts` không buộc mô hình nêu ngày hoặc người phụ trách nếu câu hỏi không yêu cầu. `accepted_equivalents` chỉ là ví dụ cách viết khác, không phải danh sách đầy đủ; người chấm vẫn xét tương đương ngữ nghĩa. Các động từ như “được giao”, “phê duyệt”, “đã triển khai” phải giữ đúng trạng thái ghi trong transcript.

`source_paths` liệt kê tài liệu chứa bằng chứng grade 2; quote grade 1 của distractor vẫn có `source_path` riêng trong `evidence_quotes`. `direct_qrels()` xuất tập ID grade 2 để dùng với `recall_at_k()` và `reciprocal_rank_at_k()` hiện có. Hàm `ndcg_at_k()` lịch sử là nhị phân; **không dùng nó** cho nDCG graded của bộ này. Việc tính nDCG graded thuộc runner đánh giá sau M8.4b.

## Retrieval metrics

Chỉ tính trên 130 câu **answerable** có ít nhất một chunk grade 2; 20 câu unanswerable không nằm trong mẫu số. Ranking thiếu hoặc lỗi vẫn ở mẫu số với điểm 0. Không dùng qrels để truy xuất hay xếp hạng.

- `Recall@k`, k = 1, 3, 5: với mỗi query, số chunk grade 2 nằm trong Top-k / tổng số chunk grade 2 của query; lấy trung bình qua 130 query. Báo thêm `Hit@k` nếu cần tỷ lệ query tìm được ≥1 chunk trực tiếp, tránh gọi hit rate là recall.
- `MRR@5`: nghịch đảo vị trí của **chunk grade 2 đầu tiên** trong Top-5, hoặc 0 nếu không có; lấy trung bình qua 130 query. Giá trị này đo lần chạm bằng chứng, chưa chứng minh đủ bằng chứng multi-hop.
- `nDCG@5`: gain `2^grade - 1`, discount `1/log2(rank+1)`, chia cho DCG lý tưởng với cùng qrels, rồi lấy trung bình qua 130 query. Grade 1 có đóng góp nhỏ hơn grade 2.
- `Evidence Coverage@k`: với query nhiều nhóm, số nhóm có ít nhất một `alternative_chunk_id` trong Top-k / tổng nhóm. Báo thêm `Full Evidence@k` là tỷ lệ query có **mọi** nhóm; báo riêng 25 câu multi-hop. Một hit trực tiếp không tự động tính multi-hop là trả lời được.

Phải kiểm tra ID không tồn tại, ID lặp trong ranking và quan hệ chunk–source trước khi tính. Top-k vượt số chunk thực tế chỉ dùng số chunk sẵn có. Retrieval với các query từ chối được phân tích định tính riêng; không gán Recall=1 vì không có qrel.

## Answer metrics và lỗi

Chạy cùng 150 query, báo riêng các category và tổng thể. Oracle Context dùng tài liệu có bằng chứng đã chọn **chỉ cho phép đo Generation**; Retrieved Context dùng Top-k từ pipeline cố định, không đưa reference/qrels vào prompt. Lưu thứ tự chunks retrieved, chunks thực sự vào prompt, chunks bị cắt/bỏ, answer, citations và timings.

- **Answer Correctness**: người chấm so đáp án với `required_facts` và reference: 0 = sai/thiếu ý chính; 1 = đúng một phần; 2 = đủ ý và đúng điều kiện thời gian. Báo điểm trung bình `/2` trên 130 câu answerable, lỗi/từ chối sai nhận 0. Không chấm bằng exact match.
- **Faithfulness**: người chấm từng khẳng định thực tế trong answer dựa trên **prompt context thực tế**. Tỷ lệ khẳng định được hỗ trợ / số khẳng định kiểm tra được. Từ chối đúng hoặc answer không có claim là N/A, không tự cho 1.
- **Citation ID Validity**: code kiểm tra mọi ID citation thuộc chunks thực sự đưa vào prompt, không trùng; answer có nội dung cần ít nhất một citation, từ chối không được viện dẫn nguồn bịa. Điểm 1/0 trên 150 ca, lỗi API = 0.
- **Citation Support**: người chấm kiểm tra từng khẳng định quan trọng có được nội dung chunk được trích dẫn hỗ trợ không; báo số claim được trích dẫn đúng / số claim cần dẫn nguồn. ID hợp lệ không đủ chứng minh support.
- **Refusal Accuracy**: `unanswerable` là nhãn dương; báo TP/FP/FN/TN, precision/recall/F1 và tỷ lệ từ chối sai trên 130 câu trả lời được. Lỗi API được báo là không hoàn tất, không tính là từ chối đúng.
- **Latency**: p50/p95 của retrieval và end-to-end, tính trên request hoàn tất, báo số lỗi/timeout và warm/cold riêng. Không gộp thời gian load model vào warm request. Khi dùng Gemini, đo generation riêng và ghi token usage nếu có.

Chấm thủ công tối thiểu hai người cho correctness, faithfulness, citation support và các ca unanswerable khó; ghi bất đồng và quyết định giải quyết. LLM-as-a-Judge có thể hỗ trợ nhưng không phải ground truth. Không gửi CSConDa ra dịch vụ ngoài. Dữ liệu `meeting_full` là synthetic; việc gọi Gemini cần opt-in hiện có và ngân sách riêng, không thực hiện ở M8.4b.

**Phân loại lỗi theo thứ tự:** (1) Retrieval: nhóm bằng chứng không có trong Top-k; (2) Context Construction: có trong Top-k nhưng thiếu/cắt khỏi prompt; (3) Generation: prompt đủ mà answer sai/thiếu/từ chối sai; (4) Citation: ID sai hoặc nguồn không hỗ trợ claim. Ghi lỗi API/timeout riêng. Với câu unanswerable, kiểm tra từ chối và việc không bịa số liệu. Không suy diễn khả năng tổng quát hóa từ dữ liệu tự viết cùng một nhóm chủ đề.

## M8.4c.2a — Answer Evaluation Runner offline

`scripts/experiments/run_meeting_answers.py` mặc định chỉ validation/dry-run. `--fake` dùng Retrieval local và Fake LLM để thử luồng; kết quả này **không phải** điểm chất lượng Gemini. Hai method `hybrid` và `reranker` dùng cùng 150 câu, Top-5, prompt `build_prompt()` của KB (8.192 byte UTF-8 toàn user message, 1.400 byte mỗi chunk), model và generation settings. Fake LLM chỉ đọc prompt, không đọc qrels/reference. M8.4c.2a chưa gọi Gemini thật.

Runner gọi `KnowledgeBaseAnswerService.answer()` cho từng `query_id × method`. Kết quả ghi vào `data/experiments/results/meeting_full_answer/{fake,live}/rows/{method}/{query_id}.json`; `manifest.json` cố định fixture/KB hash, model revisions, prompt profile và cấu hình. File query được tạo một lần, fsync rồi link nguyên tử; resume bỏ qua mọi file đã có, kể cả lỗi, nên không vô tình gọi lại API. File hỏng hoặc manifest khác làm run dừng thay vì tự ghi đè. `summary.json` chỉ tổng hợp các file đã có; `review_templates/` lưu phiếu chấm riêng và không ghi đè phiếu đã tồn tại. Kết quả và phiếu đều Git ignored.

Mỗi row lưu question, category, answerable, method, IDs retrieved/prompt/cắt/bỏ, nội dung prompt **thực sự** đã gửi LLM, metadata nguồn, answer, citations, raw generation response để kiểm toán lỗi parsing, token usage, timings và trạng thái lỗi. Qrels/evidence groups chỉ được đọc sau lời gọi service để phân tích lỗi; `reference_answer` không vào prompt. Chunk bị truncate được đánh dấu rủi ro mất bằng chứng, không tự khẳng định phần quote đã mất. Khi service lỗi trước/sau Retrieval, runner ghi `retrieval_error`, `context_error`, `generation_error` hoặc `citation_error` khi xác định được; lỗi không có response ở mẫu số completion nhưng không bị tính là một lần từ chối đúng.

Metrics tự động: completion rate (mọi query-method đã lên kế hoạch), Citation ID Validity (ID thuộc prompt và metadata hợp lệ; lỗi nhận 0), TP/FP/FN/TN và precision/recall/F1 cho cờ từ chối trên **response hoàn tất**, p50/p95 retrieval/generation/total trên response có phép đo. Phiếu chấm thủ công lưu rubric: Correctness 0/1/2 trên 130 câu answerable, Faithfulness là số claim được context trong prompt hỗ trợ / số claim có thể kiểm tra, Citation Support là số claim được **nguồn trích dẫn** hỗ trợ / số claim cần dẫn nguồn. Từ chối sai ở câu answerable nhận Correctness 0; lỗi API được báo riêng, không gán điểm Faithfulness. Không có nhãn người chấm đầy đủ thì ba điểm ngữ nghĩa là `not_evaluated`/`null`; ID hợp lệ không tự tạo điểm ngữ nghĩa.

## M8.4c.2b — Pilot có kiểm soát

Pilot chỉ gồm `mf-001`, `mf-042`, `mf-075`, `mf-096`, `mf-116`, `mf-131`, mỗi câu chạy `hybrid` và `reranker`: tối đa **12 query-method pairs**. CLI chọn đúng ID bằng `--case-ids`; live mode hiện chỉ chấp nhận đúng tập pilot này và `--max-requests 1..12`. `--preflight --live` kiểm tra fixture, checkpoints, embedding cache, manifest, số kết quả/attempt đã có và trạng thái key/opt-in mà **không gọi Gemini**. Phiếu `pilot_review_plan.json` chứa 12 mục với điểm ngữ nghĩa để trống. Sau mỗi response, `review_templates/{method}/{query_id}.json` chứa prompt thực tế, answer, citation và rubric để người chấm ghi kết quả; reference chỉ nằm trong artifact hậu nghiệm, không đi vào prompt.

Trước khi gọi service, runner ghi một attempt marker bất biến cho cặp query-method. Nếu tiến trình dừng trước khi lưu response, lần chạy sau báo attempt không rõ kết quả và **không tự gọi lại**; cần điều tra thủ công. Các response lỗi đã lưu cũng không tự retry. Với 12 cặp cố định, giới hạn cộng dồn không thể vượt 12 attempts do resume. Gemini client trong evaluation dùng một attempt, temperature 0, tối đa 512 output tokens, timeout lấy từ `SUPPORTRAG_GEMINI_TIMEOUT_SECONDS` và cố định trong manifest. Cần `GEMINI_API_KEY` và `SUPPORTRAG_ALLOW_KB_TO_GEMINI=1`; không in key. Không dùng CSConDa hoặc Test split.

Pilot chỉ kiểm tra vận hành và tạo dữ liệu để chấm thủ công. Correctness, Faithfulness, Citation Support và refusal behavior giữ `not_evaluated` đến khi người chấm xem đủ answer cùng **prompt context thực tế**. Sáu câu không đại diện cho toàn bộ 150 câu; không dùng pilot để kết luận method nào tốt hơn.

### Retry có kiểm soát sau pilot

`--retry-unavailable-from` chỉ cho phép một run live mới chấm lại ba cặp `hybrid/mf-096`, `reranker/mf-096`, `reranker/mf-131` nếu **toàn bộ** manifest, results và attempt markers của run pilot gốc còn nguyên, và đúng ba rows đó có `generation_error/LLMUnavailable`. Manifest run mới ghi lý do, đường dẫn tương đối, SHA-256 manifest và SHA-256 của 12 rows gốc. `--output-dir` phải trỏ đến thư mục mới; `--max-requests` không vượt 3. Một attempt marker vẫn được ghi trước mỗi request; kết quả lỗi đã lưu không tự retry khi resume. `hybrid/mf-131` là lỗi citation nên không nằm trong lần retry service này. Không gộp kết quả retry vào summary pilot gốc hoặc chấm lại tám response đã hoàn tất.

## M8.4c.2c — Full Generation và chấm thủ công

`scripts/experiments/run_meeting_full_generation.py` dùng run ID riêng trong `data/experiments/results/meeting_full_answer_full/`. Có 15 batch cố định theo thứ tự fixture, mỗi batch 10 câu × hai method = 20 cặp. `preflight` chỉ đọc fixture, checkpoints, embedding cache và attempt journal. `run-batch --batch-id N` cần opt-in Gemini; CLI giới hạn tối đa 20 HTTP attempts trong một lượt, tổng attempts của run, tốc độ request/phút và requests/24 giờ theo các tham số đã khóa trong manifest. Với run mới, người chạy **phải cung cấp `--requests-per-day`** sau khi kiểm tra quota thực tế; mặc định 2 request/phút chỉ là mức thận trọng, không phải quota được xác minh. CLI không kiểm soát token/minute riêng; chọn RPM đủ thấp so với mức token thực tế và quota project. Không xoay API key. Gemini SDK và client đều dùng một attempt; retry được quản lý ở evaluation runner.

Mỗi cặp có marker `attempts/{method}/{query_id}/{number}.json` được ghi trước lời gọi và row bất biến ở `attempt_results/` sau lời gọi. Marker thiếu result làm resume dừng để điều tra, không tự gọi lại. Response `completed`, `citation_error`, `retrieval_error` hoặc `context_error` không retry. `--retry-errors` chỉ xét `generation_error` tạm thời (HTTP 429/500/502/503/504/408, timeout hoặc lỗi kết nối), tối đa ba attempts/cặp và chỉ ở lần chạy lại batch; backoff 429 là 60, 120 giây, các lỗi tạm thời khác là 5, 10 giây. Batch dừng sau một 429 hoặc hai lỗi HTTP 5xx liên tiếp. Mọi retry tính vào cap HTTP attempts. Mã HTTP được lưu khi SDK cung cấp, không lưu response body, key hay nội dung log bí mật.
Mỗi run có file lock để tránh hai CLI cùng tăng số attempts và vượt quota trong một tiến trình khác. Lock được giải phóng khi CLI dừng; attempt marker không có result vẫn phải được xử lý thủ công.

`export-review --batch-id N` tạo một `index.md`, 10 Markdown files theo case và `scores.json` có cùng ground truth, retrieved chunks, actual prompt context, cited evidence, status, timings và fields để chấm. Tên thư mục chứa hash của bản export; re-export sau retry tạo phiên bản mới, không ghi đè bản cũ. Chỉ chỉnh các trường `scores` trong JSON rồi dùng `import-scores --scores-file ...`; importer đối chiếu toàn bộ ground truth, result và manifest với run hiện tại, kiểm tra giá trị và lưu nhãn `approved` bất biến theo **attempt**. Nhãn cũ vẫn còn khi response lỗi được retry; summary chỉ đọc nhãn của attempt mới nhất. Nhãn chưa chấm phải giữ `not_evaluated`. Nếu result đã đổi do retry, cần xuất lại phiếu. Không có LLM-as-a-Judge.

`summary` tổng hợp execution success, Citation ID Validity, refusal metrics và latency bằng code; tách sáu category. Điểm Correctness, Faithfulness và Citation Support chỉ dùng nhãn đã được duyệt; báo số ca/claim đã chấm và mẫu số. Correctness full coverage chỉ xuất khi mọi ca đã được duyệt, với lỗi answerable nhận 0. Faithfulness đo claim được **prompt context** hỗ trợ; Citation Support đo claim được **chunk đã dẫn nguồn** hỗ trợ. Một ID citation hợp lệ không tự động được tính là Citation Support. Hai người chấm độc lập và adjudication vẫn là bước quy trình trước khi công bố điểm ngữ nghĩa chính thức.

### Recovery policy v2 cho `full_v1`

`manifest.json` gốc giữ nguyên timeout 15 giây và cap 360 attempts. Policy bất biến `recovery_policies/recovery_v2.json` tham chiếu SHA-256 manifest, ghi timeout 30 giây, cap nội bộ 750 attempts, tối đa ba attempts/cặp và cùng RPM/RPD. Mỗi attempt mới ghi `policy_id`, SHA-256 policy, cấu hình generation và giới hạn thực thi hiệu lực trong marker; result ghi policy và timeout. Attempt cũ được hiểu theo manifest v1, không sửa lại. Cap nội bộ không phải quota của Gemini.

CLI `resume --policy-id recovery_v2` đi qua các batch trong một lượt, mặc định chỉ chạy cặp chưa thử; `--retry-errors` chỉ dùng sau khi đã thử đủ 300 cặp và chỉ retry lỗi tạm thời. Completed và lỗi validation không tự retry. Hai lỗi dịch vụ/timeout liên tiếp hoặc HTTP 429 sẽ dừng lượt; orphan marker làm resume dừng để điều tra. Summary phân tách kết quả và latency theo policy; không diễn giải latency tổng gộp 15/30 giây như một cấu hình đồng nhất. Điểm chấm thủ công vẫn gắn với attempt cụ thể và không được tự tạo từ kết quả mới.

### Retry thủ công cho lỗi validation của `full_v3_groq20b`

Sau khi đọc `raw_generation` và đối chiếu với `prompt_chunk_ids`, người vận hành có thể chọn rõ từng cặp `InvalidLLMResponse` bằng `resume --manual-validation-pairs METHOD/QUERY_ID ...`. Chế độ này không tự kích hoạt, không nhận HTTP 400, không gọi lại cặp completed, không sửa JSON/citation và vẫn giữ giới hạn ba attempts/cặp. Marker và result của attempt mới ghi `retry_reason=manual_validation_retry`; mọi attempt cũ giữ nguyên. Nếu model tiếp tục trả output sai validation, cặp đó vẫn thất bại và không được tính là completed.

Một HTTP 400 đã lưu có thể được chẩn đoán bằng đúng một attempt chọn rõ qua `resume --manual-http-400-pair METHOD/QUERY_ID --max-requests 1`. Attempt mới ghi `retry_reason=manual_http_400_diagnostic`. Groq adapter chỉ giữ HTTP status, `Retry-After` và nhãn loại lỗi thuộc danh sách cố định; nếu thông báo provider bắt đầu bằng mẫu lỗi schema đã biết, adapter ghi `provider_error_hint=schema_mismatch`. Không ghi nguyên văn thông báo lỗi hoặc response body vì chúng có thể chứa nội dung prompt. HTTP 400 không tham gia retry tự động và không được coi là lỗi tạm thời khi chưa có bằng chứng.

### Cohort chấm chất lượng sau thu thập — `full_v3_groq20b`

Run gốc có 150 câu × hai method = 300 cặp; 295 cặp completed (98,33%). Cohort `quality_145_v1` loại cả hai method của năm câu có một lỗi Generation. Tập còn lại có đúng 145 câu chung cho Hybrid và Reranker, tương ứng 290 response completed. Phân bố sau lọc: single-fact 40, paraphrased 30, multi-hop 24, temporal 18, distractor 15, unanswerable 18. Danh sách loại cụ thể nằm trong manifest cohort ở archive local.

Đây là phép lọc **sau khi quan sát lỗi vận hành**. Nó có thể gây selection bias; 290/290 chỉ là độ đầy đủ trong cohort, không phải tỷ lệ Generation thành công của benchmark gốc. Báo cáo chất lượng Answer Correctness, Faithfulness và Citation Support nêu mẫu số 145 câu/290 response và công bố riêng 295/300 của run gốc. Điểm ngữ nghĩa đã được chấm với ChatGPT hỗ trợ và người dùng phê duyệt; không có điểm nào được suy ra từ trạng thái `completed`.

`scripts/experiments/export_meeting_quality_cohort.py` xuất manifest bất biến tại `data/experiments/results/meeting_full_answer_full/full_v3_groq20b/cohorts/quality_145_v1/`: hash fixture, manifest gốc và từng result được chọn, danh sách ID, lý do loại và phân bố category. Phiếu cohort được xuất theo đúng thứ tự 145 câu, 15 batch; batch cuối có 5 câu. CLI `export-review` và `import-scores` dùng `--cohort-id quality_145_v1` cho các batch theo cohort. Năm case bị loại không nằm trong phiếu cohort; phiếu batch gốc và mọi attempt/result vẫn được giữ nguyên. Chỉ các file điểm đã duyệt được import; `scores.json` gốc vẫn là bản trắng.
