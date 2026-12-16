# API CONTRACT & DATA SPECIFICATION
# Dự án: QuizForge-AI (AI Tutor)

> **Mục tiêu:** Bản hợp đồng giao tiếp giữa các module (M1), được **đối chiếu trực tiếp với mã nguồn gốc của [QuestGen-AI-Agent](https://github.com/cRED-f/QuestGen-AI-Agent)** (`backend/app.py`, `backend/generation.py`, `backend/customization.py`, `backend/exam_context.py`).  
> **Trạng thái:** Chốt duyệt bởi SV1, SV2, SV3 (Đã bổ sung thang nhận thức Bloom và mức độ khó).

---

## 1. Luồng Tương Tác Hệ Thống (Workflow - M1.1)

```text
[Người dùng / SV3 Frontend]
      │
      ├─ 1. Chọn / Tạo Môn học (Course)
      │     POST /api/courses hoặc GET /api/courses
      │
      ├─ 2. Tải tài liệu học tập (.pdf, .docx, .txt)
      │     POST /api/courses/{course_id}/documents
      │     └── SV1 (RAG): Bóc tách text -> Chunking -> Vector Index
      │
      ├─ 3. Tạo đề kiểm tra trải đều trên tài liệu
      │     POST /api/courses/{course_id}/exams
      │     └── Blueprint 6 mức Bloom, số câu co giãn 10–50, dễ → khó
      │     └── SV1: Lấy mẫu toàn bộ chunk (không cần similarity query)
      │     └── SV2: Prompt LLM theo từng câu trong blueprint -> Validate Schema
      │     └── Câu qua quality gate được lưu thẳng "accepted"
      │
      ├─ 4. Học sinh làm đề tuyến tính
      │     POST /api/diagnostics/{session_id}/answers
      │     UI hiển thị 4 lựa chọn; sau mỗi câu trả về đáp án, giải thích,
      │     nhãn Bloom, độ khó và nguồn trích dẫn
      │
      └─ 5. Xem kết quả theo 6 mức nhận thức
            GET /api/diagnostics/{session_id} + GET /api/courses/{course_id}/profile
            └── cognitive: 6 tầng Bloom, cognitive_level, chủ đề yếu, gợi ý

Luồng kho câu hỏi nội bộ (giữ để tương thích, UI học sinh không dùng):

      POST /api/courses/{course_id}/questions/generate  -> câu "draft"
      PATCH /api/questions/{question_id}/review         -> "accepted" | "rejected"
```

---

## 2. Đối Chiếu Endpoint Thực Tế Giữa QuestGen Và MVP Target (M1.4)

| Nghiệp vụ | Endpoint gốc QuestGen (`backend/app.py`) | Endpoint mục tiêu MVP QuizForge-AI | Ghi chú & Chiến lược chuyển tiếp |
|---|---|---|---|
| **Health Check** | `GET /api/health` (L295, L359) | `GET /api/health` | Giữ nguyên 100% |
| **Danh sách Môn học** | `GET /api/courses` (L364) | `GET /api/courses` | Giữ nguyên |
| **Tạo Môn học** | `POST /api/courses` (L370) | `POST /api/courses` | Body: `{"name": str, "description": str}` |
| **Tải lên Tài liệu** | `POST /api/courses/{course_id}/documents` (L563) | `POST /api/courses/{course_id}/documents` | Multipart form `file`. Giữ nguyên logic trích xuất PDF/DOCX/TXT của SV1 |
| **Tìm kiếm Đoạn trích** | `GET /api/courses/{course_id}/search?q=...` (L693) | `GET /api/courses/{course_id}/search` | Phục vụ kiểm thử RAG của SV1 |
| **Sinh Câu hỏi** | `POST /api/threads/{thread_id}/generations` (L1988)<br>*(Kèm Blueprint Bloom & Job queue)* | **Cách 1 (MVP Wrapper):**<br>`POST /api/courses/{course_id}/questions/generate`<br><br>**Cách 2 (Gốc):**<br>Qua Thread API | SV2 cung cấp hàm adapter bọc luồng sinh câu hỏi trả về ngay danh sách câu hỏi chuẩn hóa |
| **Duyệt Câu hỏi (Review)** | `PUT /api/threads/{thread_id}/generations/{job_id}/questions/{question_id}/review` (L2125) | `PATCH /api/questions/{question_id}/review` | Body chuẩn: `{"status": "accepted" \| "rejected"}` |

---

## 3. Thang Nhận Thức Bloom & Độ Khó (Bloom's Taxonomy Integration)

Kế thừa trực tiếp định nghĩa Bloom từ QuestGen (`backend/exam_context.py` và `backend/generation.py`):
```python
BLOOM = ('remember', 'understand', 'apply', 'analyze', 'evaluate', 'create')
```

| Cấp độ Bloom (`bloom_level`) | Thuật ngữ sư phạm | Đặc trưng câu hỏi | Độ khó khuyến nghị (`difficulty`) |
|---|---|---|---|
| `remember` | **Nhận biết / Ghi nhớ** | Nhắc lại định nghĩa, công thức, ngày tháng, tên khái niệm | `easy` |
| `understand` | **Thông hiểu** | Giải thích ý nghĩa, phân biệt khái niệm, tóm tắt ý chính | `easy` / `medium` |
| `apply` | **Vận dụng** | Áp dụng công thức, thuật toán để giải bài toán cụ thể | `medium` |
| `analyze` | **Phân tích** | So sánh độ phức tạp, phân tích cấu trúc, tìm lỗi sai | `medium` / `hard` |
| `evaluate` | **Đánh giá** | Phán đoán giải pháp tối ưu nhất, đánh giá trade-off | `hard` |
| `create` | **Sáng tạo** | Đề xuất giải pháp mới, thiết kế thuật toán kết hợp | `hard` |

---

## 4. Ánh Xạ Schema Câu Hỏi Trắc Nghiệm (Schema Mapping - M1.2)

### 4.1. Cấu trúc câu hỏi mục tiêu (Target Schema MVP)
```json
{
  "id": "q_abc12345",
  "course_id": "course_cntt_01",
  "type": "mcq",
  "difficulty": "medium",
  "bloom_level": "understand",
  "question": "Thuật toán tìm kiếm nhị phân có độ phức tạp thời gian trong trường hợp xấu nhất là gì?",
  "options": [
    {"id": "A", "text": "O(1)"},
    {"id": "B", "text": "O(n)"},
    {"id": "C", "text": "O(log n)"},
    {"id": "D", "text": "O(n^2)"}
  ],
  "correct_option_id": "C",
  "explanation": "Tìm kiếm nhị phân chia đôi không gian tìm kiếm ở mỗi bước nên độ phức tạp là O(log n).",
  "evidence_quote": "Thuật toán tìm kiếm nhị phân trên mảng đã sắp xếp có thời gian thực thi là O(log n).",
  "distractor_rationales": [
    {"option_id": "A", "rationale": "O(1) là độ phức tạp của truy cập mảng theo chỉ số, không phải tìm kiếm nhị phân."},
    {"option_id": "B", "rationale": "O(n) là tìm kiếm tuần tự, duyệt lần lượt từng phần tử."},
    {"option_id": "D", "rationale": "O(n^2) thường gặp ở thuật toán sắp xếp bậc hai, không phải tìm kiếm nhị phân."}
  ],
  "source_refs": [
    {
      "doc_id": "doc_xyz789",
      "file_name": "Giao_trinh_CTDL_GT.pdf",
      "page": 42,
      "snippet": "Thuật toán tìm kiếm nhị phân trên mảng đã sắp xếp có thời gian thực thi là O(log n)."
    }
  ],
  "status": "draft"
}
```

### 4.2. Bảng quy tắc chuyển đổi (Adapter Rules):
| Trường Target (QuizForge) | Trường Gốc (QuestGen) | Quy tắc chuyển đổi (Adapter Logic) |
|---|---|---|
| `id` | `assessment_questions.id` | Giữ nguyên mã ID chuỗi |
| `type` | `kind` | Mặc định `"mcq"` cho câu hỏi trắc nghiệm |
| `difficulty` | `difficulty` | `"easy"`, `"medium"`, `"hard"` (ánh xạ từ `moderate` $\rightarrow$ `medium`, `complex` $\rightarrow$ `hard`) |
| `bloom_level` | `bloom_level` | Trích xuất từ Blueprint/Plan: `remember`, `understand`, `apply`, `analyze`, `evaluate`, `create` |
| `question` | `stem` | Ánh xạ trực tiếp từ `stem` |
| `options` (`list[OptionItem]`) | `options` (`list[str]`) | Chuyển đổi: `[{"id": "A", "text": opt[0]}, {"id": "B", "text": opt[1]}, ...]` |
| `correct_option_id` | `correct_option_id` (prompt M3.P) / `correct_index` / `correct_answer` (QuestGen) | Chuẩn hóa về `"A"`, `"B"`, `"C"`, `"D"`. Nếu có nhiều trường cùng lúc, adapter yêu cầu chúng khớp nhau; lệch nhau sẽ báo lỗi thay vì đoán. |
| `distractor_rationales` | `distractor_rationales` | Mỗi phần tử gồm `option_id` (A-D) và `rationale`. Khi có, phải phủ đúng 3 đáp án sai, không trùng và không trỏ vào đáp án đúng. Khi shuffle, khóa được remap cùng `correct_option_id`. |
| `explanation` | `explanation` | Ánh xạ trực tiếp |
| `evidence_quote` | `evidence_quote` | Trích nguyên văn (tùy chọn) từ nguồn đã dẫn; quality gate kiểm tra chuỗi này nằm trong `ContextSource.content` trước khi nhận câu hỏi. |
| `source_refs` | `source_ids` | Tra cứu `source_ids` qua bảng `document_units` để lấy `doc_id`, `file_name`, `page`, `snippet`. Nếu chưa có page thì để `null` |
| `status` | `review.decision` | Ánh xạ: `pending` $\rightarrow$ `draft`; `approved` $\rightarrow$ `accepted`; `rejected` $\rightarrow$ `rejected` |

---

## 5. Đặc Tả Mã Lỗi và Xử Lý Ngoại Lệ (Error Handling - M1.3)

| Mã lỗi (`error.code`) | HTTP Status trong QuestGen | Trường hợp xảy ra | Cách ứng xử của Frontend (SV3) |
|---|---|---|---|
| `UNSUPPORTED_FILE_TYPE` | 422 | `documents.validate_payload` bắt lỗi đuôi file không thuộc PDF/DOCX/TXT | Hiển thị thông báo: "Chỉ hỗ trợ file .pdf, .docx, .txt" |
| `EMPTY_DOCUMENT` | 422 | File 0 byte hoặc không bóc tách được ký tự nào | Hiển thị thông báo: "Tài liệu rỗng hoặc không thể đọc nội dung" |
| `FILE_TOO_LARGE` | 413 / 422 | File vượt quá giới hạn `MAX_FILE_SIZE_BYTES` (20MB, `backend/documents.py`) | Thông báo file vượt quá dung lượng |
| `COURSE_NOT_FOUND` | 404 | `fetch_or_404(conn, "courses", course_id)` | Điều hướng người dùng về trang chọn môn học |
| `MODEL_NOT_CONFIGURED` | 500 | `require_model(settings)` hoặc thiếu API Key nhà cung cấp | Thông báo: "Chưa cấu hình API Key cho AI Model" |
| `MODEL_TIMEOUT` | 504 / 500 | Quá thời gian gọi LLM | Hiển thị nút "Thử lại (Retry)" |
| `SCHEMA_VALIDATION_ERROR` | 422 / 502 | LLM sinh JSON sai định dạng, thiếu 4 đáp án hoặc đáp án đúng không khớp | Tự động thử sinh lại (regenerate) hoặc thông báo lỗi |
| `DUPLICATE_DOCUMENT` | 409 | Cùng một file (SHA-256) đã được tải lên đúng môn học đó | Hiển thị tài liệu đã tồn tại, không tải lại |
| `DOCUMENT_NOT_FOUND` | 404 | `doc_id` không thuộc môn học (hoặc đã bị xóa) | Tải lại danh sách tài liệu |
| `NO_CONTEXT` | 422 | Retrieval không trả về đoạn nào đủ gần để sinh câu hỏi, hoặc môn chưa có tài liệu khi tạo đề | Gợi ý tải thêm tài liệu hoặc đổi chủ đề |
| `EXAM_GENERATION_FAILED` | 502 | Quality gate chỉ giữ được dưới 10 câu hợp lệ sau khi sinh đề | Thử tạo đề lại (câu đã sinh vẫn được lưu); kiểm tra tài liệu và cấu hình model |
| `QUESTION_NOT_FOUND` | 404 | `question_id` không có trong ngân hàng câu hỏi | Quay lại danh sách câu hỏi |
| `DUPLICATE_QUESTION` | 409 | Câu hỏi trùng ID hoặc trùng stem trong cùng môn | Bỏ qua và sinh batch mới |
| `QUESTION_NOT_EDITABLE` | 409 | Cố sửa câu đã `accepted`/`rejected` | Chỉ sửa câu `draft`; dùng endpoint review để đổi trạng thái |
| `VALIDATION_ERROR` | 422 | Body sai kiểu/thiếu trường (FastAPI/Pydantic) | Hiển thị lỗi từng trường |
| `SERVICE_UNAVAILABLE` | 503 | Chưa cấu hình embedding provider / ChromaDB | Kiểm tra biến môi trường và khởi động lại backend |
| `DIAGNOSTIC_NOT_READY` | 422 | Kho câu hỏi của môn có dưới 4 câu dùng được (đã loại `rejected`) | Sinh thêm câu hỏi từ tài liệu rồi thử lại |
| `DIAGNOSTIC_NOT_FOUND` | 404 | `session_id` không tồn tại hoặc đã hết hạn TTL | Bắt đầu bài kiểm tra mới |
| `DIAGNOSTIC_COMPLETED` | 409 | Gửi đáp án cho phiên đã có kết quả | Hiển thị kết quả, không gửi lại |
| `DIAGNOSTIC_QUESTION_MISMATCH` | 409 | `question_id` không phải câu đang được phục vụ | Tải lại phiên bằng `GET /api/diagnostics/{session_id}` |
| `CONVERSATION_NOT_FOUND` | 404 | `conversation_id` không tồn tại hoặc không thuộc đúng cặp học phần/người học | Chọn hội thoại khác hoặc tạo hội thoại mới |
| `CONVERSATION_SCOPE_MISMATCH` | 422 | Hội thoại đã gắn với tài liệu khác phạm vi đang gửi | Tạo hội thoại mới cho phạm vi đó |
| `ASSISTANT_MESSAGE_TOO_LONG` | 422 | Tin nhắn vượt `QUIZFORGE_ASSISTANT_MAX_MESSAGE_CHARS` | Rút ngắn tin nhắn rồi gửi lại |
| `ASSISTANT_DISABLED` | 503 | `QUIZFORGE_ASSISTANT_ENABLED=false` | Ẩn tab trợ lý hoặc bật lại biến môi trường |
| `INPUT_TOO_LARGE` | 422 | Context + lịch sử vượt giới hạn token của model | Tạo hội thoại mới hoặc hỏi ngắn hơn |
| `RATE_LIMITED` | 429 | Vượt rate limit in-process cho endpoint tốn LLM/embedding; có `Retry-After` | Chờ `details.retry_after_seconds` rồi thử lại |
| `INTERNAL_ERROR` | 500 | Lỗi ngoài dự kiến ở backend (đã ghi log server) | Hiển thị thông báo chung kèm `request_id` (nếu có) để đối chiếu log |

Mã lỗi chỉ sinh ở phía client (`frontend/src/lib/api.ts`, HTTP status `0`):

| Mã lỗi (`error.code`) | Trường hợp xảy ra | Cách xử lý của UI |
|---|---|---|
| `REQUEST_TIMEOUT` | Không có phản hồi trong timeout của từng loại request (60s mặc định, 5 phút upload, 10 phút sinh đề, 3 phút chat) | Hiển thị hint kiểm tra LLM/embedding; cho phép thử lại, không tự retry mù |
| `REQUEST_ABORTED` | Người dùng đổi tab/học phần hoặc hủy request (AbortController) | Bỏ qua lỗi, không hiện banner |
| `NETWORK_ERROR` | Không kết nối được backend FastAPI | Hint kiểm tra backend cổng 8000 và CORS |

---

## 6. Quy Chuẩn Đóng Gói Phản Hồi (Response Wrapper)

### Thành công:
```json
{
  "success": true,
  "data": { ... },
  "message": "Thành công"
}
```

### Thất bại:
```json
{
  "success": false,
  "error": {
    "code": "EMPTY_DOCUMENT",
    "message": "File tải lên không có nội dung chữ để trích xuất.",
    "details": {"request_id": "3f2c9a1b7d4e4c8fa9e2b1c0d5f6a7b8"}
  }
}
```

- Mọi response HTTP có header `X-Request-ID`; client có thể gửi `X-Request-ID`
  an toàn (8–128 ký tự `[A-Za-z0-9._-]`) để giữ mạch log, giá trị không hợp lệ
  sẽ được thay bằng UUID mới.
- `error.details.request_id` được thêm vào mọi lỗi để UI hiển thị kèm hint.
- Log backend là JSON có `timestamp`, `request_id`, `method`, `path`, `status`,
  `duration_ms`; query, body, nội dung tài liệu/chat và API key không được log
  hoặc được che bằng `[REDACTED]`.

---

## 7. Endpoint Đã Triển Khai Trong `backend/app.py`

`backend/app.py` là lớp tích hợp mỏng, gọi đúng các module đã có. Mọi endpoint
dùng response wrapper ở mục 6. Chạy local:

```bash
uvicorn backend.app:app --reload --port 8000
```

| Method | Path | Request | Ghi chú |
|---|---|---|---|
| `GET` | `/api/health` | — | Trả `status`, `prompt_version`, `question_count`, `storage` (`memory` hoặc `sqlite:<path>`) |
| `GET` | `/api/courses` | — | Danh sách môn học |
| `POST` | `/api/courses` | `{"name": str, "description": str}` | Trả 201 kèm `id` |
| `POST` | `/api/courses/{course_id}/documents` | multipart `file` | Parse → chunk → embed → upsert; chặn trùng SHA-256 trong cùng môn (409) |
| `GET` | `/api/courses/{course_id}/documents` | — | Danh sách tài liệu đã lập chỉ mục |
| `DELETE` | `/api/courses/{course_id}/documents/{doc_id}` | — | Xóa vector trong Chroma + bản ghi catalog + nguồn concept + câu hỏi trích dẫn tài liệu; trả `vectors_deleted`, `questions_deleted` |
| `GET` | `/api/courses/{course_id}/search` | `?q=...&top_k=5&keyword_weight=0.25&neighbor_window=0` | Trả `matches` (citation) và `chunks` (đầy đủ); `keyword_weight` trộn điểm vector với trùng khớp từ khóa (bỏ trống = mặc định server, `0` = tắt) |
| `GET` | `/api/courses/{course_id}/concepts` | — | Khái niệm đã trích xuất, sắp theo `importance` giảm dần |
| `POST` | `/api/courses/{course_id}/concepts/extract` | — | Trích xuất lại từ toàn bộ chunk; cần vector store có `get_chunks`, nếu không trả 503 |
| `PATCH` | `/api/concepts/{concept_id}` | `{"name": str?, "aliases": [str]?}` | Đổi tên/alias; 404 `CONCEPT_NOT_FOUND`, 409 `CONCEPT_CONFLICT` nếu trùng tên trong môn |
| `POST` | `/api/courses/{course_id}/questions/generate` | xem bên dưới | Retrieval → prompt → quality gate → gắn `concept_ids` → lưu `draft` |
| `GET` | `/api/courses/{course_id}/questions` | `?status=draft\|accepted\|rejected` | Lọc theo trạng thái duyệt |
| `GET` | `/api/questions/{question_id}` | — | Một câu hỏi |
| `PATCH` | `/api/questions/{question_id}` | `{"question"?, "options"?: [str], "correct_option_id"?, "explanation"?, "difficulty"?, "bloom_level"?, "evidence_quote"?}` | Sửa câu `draft` rồi validate lại; 409 `QUESTION_NOT_EDITABLE` nếu đã duyệt |
| `PATCH` | `/api/questions/{question_id}/review` | `{"status": "accepted"\|"rejected"}` | Câu `accepted` bắt buộc có `source_refs` |
| `POST` | `/api/courses/{course_id}/diagnostics` | `{"learner_id": str, "question_count": 8}` | Tạo bài kiểm tra thích ứng, trả câu hỏi đầu tiên (201) |
| `POST` | `/api/courses/{course_id}/exams` | `{"learner_id": str?, "question_count": 10-50?, "language": "vi"\|"en"?}` | Luồng học sinh: đề khảo sát đầu tiên đủ 6 mức Bloom, các đề sau chỉ sinh trong mức đã mở khóa; mở phiên tuyến tính dễ → khó (201) |
| `GET` | `/api/diagnostics/{session_id}` | — | Xem lại phiên đang làm (không phát lại feedback) |
| `POST` | `/api/diagnostics/{session_id}/answers` | `{"question_id": str, "selected_option_id": "A"\|null}` | Chấm câu hiện tại, trả feedback + câu kế tiếp hoặc kết quả |
| `GET` | `/api/courses/{course_id}/profile` | `?learner_id=...` | Hồ sơ mastery theo chủ đề và gợi ý hành động |

### 7.1. Sinh câu hỏi

```json
{
  "count": 3,
  "bloom_level": "understand",
  "difficulty": "medium",
  "concept": "tìm kiếm nhị phân",
  "query": "tìm kiếm nhị phân",
  "concept_ids": ["concept_binary_search"],
  "language": "vi"
}
```

- `count` bị chặn ở `MAX_QUESTIONS_PER_REQUEST` (10) của prompt; muốn nhiều hơn
  phải gọi nhiều batch.
- `query` mặc định là `concept`, sau đó là tên môn học và danh sách khái niệm.
- `concept_ids` phải thuộc môn học; ID lạ trả `422 UNKNOWN_CONCEPT`. Nếu bỏ
  trống, server tự chọn tối đa 8 khái niệm quan trọng nhất và truy vấn tài liệu
  theo từng khái niệm.
- Sau quality gate, bộ gắn nhãn deterministic gán `concept_ids` cho từng câu
  (tối đa 2 khái niệm/câu) và bảo đảm khái niệm được yêu cầu có mặt khi tài liệu
  đủ tín hiệu.
- `existing_stems` của môn được truyền vào quality gate, nên chạy lại cùng một
  prompt không tạo câu trùng.
- Response `data`:

```json
{
  "questions": [ { "...": "TargetMCQuestion" } ],
  "rejected": [ {"index": 1, "reason": "duplicate question stem"} ],
  "refusal_reason": "",
  "generation": {
    "provider": "ollama",
    "model": "qwen2.5",
    "prompt_version": "mcq-v1.5",
    "source_count": 5
  }
}
```

### 7.2. Quản lý khái niệm

Upload tài liệu tự động trích xuất khái niệm (best-effort, không làm hỏng upload
nếu trích xuất thất bại). Khái niệm có ID ổn định theo `course_id` + tên đã
chuẩn hóa, nên upload lại cùng tài liệu không sinh ID mới.

```json
{
  "concept_id": "concept_2f8c1a9b7d4e",
  "course_id": "course_...",
  "name": "Tìm kiếm nhị phân",
  "aliases": [],
  "importance": 0.83,
  "source_doc_ids": ["doc_..."]
}
```

- `POST /concepts/extract` trả `{"concepts": [...], "extracted": 3}` và thay thế
  danh sách hiện tại bằng kết quả mới.
- `PATCH /api/concepts/{concept_id}` chỉ đổi `name`/`aliases`; `concept_id`
  không đổi để câu hỏi cũ vẫn giữ liên kết.
- Xóa tài liệu sẽ gỡ `doc_id` khỏi `source_doc_ids`; concept nào chỉ còn nguồn từ
  tài liệu đã xóa thì bị xóa theo.

### 7.2.1. Xóa tài liệu khỏi môn học

```http
DELETE /api/courses/{course_id}/documents/{doc_id}
```

- Xóa toàn bộ chunk của tài liệu trong ChromaDB trước, sau đó xóa bản ghi
  catalog, dọn concept liên quan và xóa mọi câu hỏi (draft/accepted) có
  `source_refs[].doc_id` trỏ tới tài liệu, nên tài liệu đã xóa không thể xuất
  hiện lại trong kết quả tìm kiếm/trích dẫn hay bị tái sử dụng khi sinh đề.
- Trả `200` với
  `{...DocumentRecord, "vectors_deleted": bool, "questions_deleted": int}`.
  Nếu vector store chưa cấu hình được, backend vẫn xóa metadata và trả
  `vectors_deleted: false` kèm cảnh báo trong log.
- `404 DOCUMENT_NOT_FOUND` khi `doc_id` không thuộc môn; `404 COURSE_NOT_FOUND`
  khi môn không tồn tại.
- Sau khi xóa, upload lại đúng file đó được chấp nhận (SHA-256 đã được giải
  phóng).

### 7.2.2. Sửa câu hỏi nháp

```http
PATCH /api/questions/{question_id}
```

```json
{
  "question": "Điều kiện bắt buộc của tìm kiếm nhị phân là gì?",
  "options": ["Mảng đã sắp xếp", "Mảng rỗng", "Mảng chỉ có số dương", "Mảng có 2 phần tử"],
  "correct_option_id": "A",
  "explanation": "Chỉ mảng đã sắp xếp mới cho phép loại nửa khoảng tìm kiếm.",
  "difficulty": "medium",
  "bloom_level": "understand"
}
```

- Chỉ câu `draft` được sửa; câu đã duyệt trả `409 QUESTION_NOT_EDITABLE`.
  Không thể đổi `id`, `course_id`, `status` qua endpoint này.
- `options` là 4 chuỗi theo thứ tự A-D (gửi kèm `correct_option_id` nếu đổi đáp
  án). Câu hỏi được validate lại toàn bộ: 4 phương án khác nhau, đáp án đúng tồn
  tại, `distractor_rationales` không còn khớp sẽ bị bỏ (trường optional).
- Trùng stem với câu khác trong môn trả `409 DUPLICATE_QUESTION`.

### 7.3. Trạng thái lưu trữ

Mặc định backend dùng **SQLite** (`backend/storage.py`), nên môn học, tài liệu,
câu hỏi, khái niệm và hồ sơ năng lực sống qua lần restart:

- `QUIZFORGE_DB_PATH` chọn file database; bỏ trống dùng
  `backend/data/quizforge.db`, đặt `memory`/`:memory:` để chạy tạm không ghi đĩa.
- Một connection dùng chung (`SqliteDatabase`), bật WAL; payload của model lưu ở
  cột JSON, các cột `course_id`, `status`, `stem_key`, `sha256` chỉ để index và
  ép ràng buộc duy nhất.
- `create_app(services=...)` vẫn nhận repository thay thế; test truyền
  `AppServices` in-memory. `AppServices.from_environment()` là nơi chọn backend.
- Phiên làm bài (`diagnostic session`) được lưu trong bảng
  `diagnostic_sessions` cùng transaction ngắn sau mỗi câu trả lời, nên restart
  backend không làm mất bài đang làm. Session có TTL (mặc định 7 ngày, đổi qua
  `QUIZFORGE_SESSION_TTL_DAYS`) và được dọn khi khởi động; nộp lặp câu cuối
  trả `409 DIAGNOSTIC_COMPLETED`. Hồ sơ mastery vẫn được persist ngay sau mỗi
  câu trả lời.
- Schema có bảng `schema_version`; khi mở DB cũ chưa đúng version, backend tạo
  bản sao `<db>.bak-<UTC timestamp>` trước khi áp dụng thay đổi chỉ-thêm.

### 7.4. Kiểm tra đầu vào thích ứng và hồ sơ năng lực

Dịch vụ nằm ở `backend/learning.py` và hỗ trợ hai chiến lược dùng chung một
endpoint trả lời:

- `adaptive` — bài kiểm tra đầu vào ngắn, giữ để tương thích API cũ.
- `linear` — đề trải đều trên tài liệu, dễ → khó, do `POST /exams` mở (mục 7.5).

Phần dưới mô tả chiến lược `adaptive`; chiến lược `linear` chỉ khác cách chọn
thứ tự câu, còn feedback, chấm điểm và hồ sơ năng lực dùng chung.

Bài kiểm tra thích ứng **không** phải danh sách câu hỏi dễ → khó cố định:

1. Câu đầu tiên ở mức `medium`.
2. Mỗi câu trả lời cập nhật một ước lượng năng lực `ability` (0..1) bằng cập
   nhật logistic một tham số.
3. Câu kế tiếp ưu tiên chủ đề **ít được hỏi nhất** trong phiên, sau đó chọn độ
   khó gần `ability` nhất.
4. Phiên dừng sau `question_count` câu (mặc định 8, tối thiểu 4, tối đa 12)
   hoặc khi kho hết câu chưa phục vụ.

Chủ đề (`topic`) lấy từ `concept_ids[0]` của câu hỏi nếu có. Câu hỏi chưa có
`concept_ids` được nhóm theo Bloom level (Nhận biết/Thông hiểu/...), nên hồ sơ
vẫn có ý nghĩa với pipeline sinh câu hỏi hiện tại.

#### Bắt đầu phiên

```http
POST /api/courses/{course_id}/diagnostics
```

```json
{"learner_id": "learner_a1b2", "question_count": 8}
```

`learner_id` mặc định là `"local-learner"`; frontend tạo một id ẩn danh lưu
trong `localStorage`. Nếu kho có dưới 4 câu dùng được, trả 422
`DIAGNOSTIC_NOT_READY` kèm `details = {"available": n, "required": 4}`.

Response `data` rút gọn:

```json
{
  "session_id": "diag_1a2b3c4d5e6f7788",
  "course_id": "course_...",
  "learner_id": "learner_a1b2",
  "status": "in_progress",
  "question": {
    "id": "q_...",
    "course_id": "course_...",
    "type": "mcq",
    "difficulty": "medium",
    "bloom_level": "understand",
    "question": "Câu hỏi ...",
    "options": [{"id": "A", "text": "..."}, "..."],
    "concept_ids": ["concept_binary_search"]
  },
  "feedback": null,
  "progress": {"answered": 0, "total_planned": 8, "min_questions": 4},
  "result": null
}
```

**Quan trọng:** `question` KHÔNG chứa `correct_option_id`, `explanation` hay
`distractor_rationales`. Đáp án chỉ xuất hiện trong `feedback` sau khi trả lời,
nếu không bài kiểm tra sẽ mất giá trị đo lường.

#### Trả lời một câu

```http
POST /api/diagnostics/{session_id}/answers
```

```json
{"question_id": "q_...", "selected_option_id": "B"}
```

- `selected_option_id: null` nghĩa là người học chọn "Tôi không biết"; câu đó
  tính là sai và `feedback.selected_option_id` là `null`.
- Chỉ chấp nhận đúng câu đang được phục vụ. Sai `question_id` trả 409
  `DIAGNOSTIC_QUESTION_MISMATCH`.
- Phiên đã hoàn thành trả 409 `DIAGNOSTIC_COMPLETED`.

Response có cùng cấu trúc `DiagnosticSession`, thêm `feedback` và (nếu còn câu)
`question` kế tiếp:

```json
{
  "status": "in_progress",
  "feedback": {
    "question_id": "q_...",
    "is_correct": false,
    "selected_option_id": "B",
    "correct_option_id": "A",
    "correct_option_text": "Nội dung đầy đủ của đáp án đúng",
    "selected_option_text": "Nội dung phương án người học đã chọn",
    "explanation": "...",
    "evidence_quote": "...",
    "difficulty": "medium",
    "bloom_level": "understand",
    "topic_id": "concept:binary_search",
    "topic_name": "Binary search"
  },
  "question": {"...": "câu kế tiếp, đã đổi độ khó nếu cần"},
  "progress": {"answered": 1, "total_planned": 8, "min_questions": 4},
  "result": null
}
```

- `feedback.correct_option_text` luôn kèm nội dung đáp án đúng, kể cả khi
  `question = null` ở câu cuối; `selected_option_text` là `null` nếu người học
  chọn "Tôi không biết".

Khi câu cuối được trả lời, `question = null` và `result` xuất hiện:

```json
{
  "status": "completed",
  "question": null,
  "feedback": {"...": "feedback của câu cuối"},
  "progress": {"answered": 8, "total_planned": 8, "min_questions": 4},
  "result": {
    "session_id": "diag_...",
    "course_id": "course_...",
    "learner_id": "learner_a1b2",
    "status": "completed",
    "ability": 0.61,
    "confidence": 1.0,
    "answered": 8,
    "correct": 5,
    "level": "proficient",
    "topics": [
      {
        "topic_id": "concept:binary_search",
        "name": "Binary search",
        "mastery": 0.64,
        "attempts": 3,
        "correct": 2,
        "level": "foundational",
        "last_practiced_at": "2026-12-04T08:00:00Z"
      }
    ],
    "cognitive": [
      {
        "bloom_level": "remember",
        "name": "Nhận biết",
        "attempts": 2,
        "correct": 2,
        "mastery": 1.0,
        "level": "advanced"
      },
      {"...": "đủ 6 tầng; tầng chưa có câu hỏi có attempts = 0 và level = unknown"}
    ],
    "cognitive_level": "apply",
    "bloom_gate": {
      "unlocked_level": "analyze",
      "next_level": "evaluate",
      "threshold": 0.6,
      "min_attempts": 3,
      "current_attempts": 0,
      "current_correct": 0,
      "current_mastery": 0.0,
      "newly_unlocked": ["analyze"],
      "message": "Đã mở khóa Phân tích. Đề tiếp theo sẽ có câu ở mức này."
    },
    "weakest_topic": {"...": "TopicMastery yếu nhất"},
    "recommendation": {
      "action": "practice_topic",
      "title": "Ôn lại chủ đề Binary search",
      "reason": "Đúng 2/3 câu ở chủ đề này...",
      "topic_id": "concept:binary_search",
      "topic_name": "Binary search",
      "question_ids": ["q_...", "q_..."]
    },
    "completed_at": "2026-12-04T08:00:00Z"
  }
}
```

#### Công thức cập nhật

- `mastery_mới = 0.7 * mastery_cũ + 0.3 * điểm_câu` với `điểm_câu` là 1/0 và
  mastery khởi tạo 0.5.
- `ability_mới = clamp(ability + 0.25 * (observed - expected), 0.05, 0.95)`,
  trong đó `expected = 1 / (1 + exp(-4 * (ability - difficulty_center)))`.
- `confidence` là điểm phủ, không phải độ tin cậy tâm trắc chuẩn:
  `0.6 * tiến_độ_phiên + 0.4 * tỷ_lệ_chủ_đề_đã_hỏi`.

Đây là MVP có thể giải thích và kiểm thử; khi có dữ liệu thật có thể thay bằng
Elo/IRT mà không đổi response contract.

#### Mở khóa thang Bloom

- **Ba mức nền tảng luôn mở**: Nhận biết, Thông hiểu, Vận dụng.
- **Bài đầu tiên** (`sessions == 0`) là bài khảo sát và vẫn mở đủ 6 mức để
  xếp hạng ban đầu.
- Sau khi hoàn thành bài đầu tiên, mỗi đề mới chỉ sinh câu tới
  `bloom_gate.unlocked_level`. Các mức trên bị khóa.
- Mức kế tiếp mở khi học sinh đạt **≥60%** cộng dồn ở mức đang mở, với tối
  thiểu **3 câu** đã trả lời ở mức đó. Điều kiện được xét tuần tự từ thấp lên,
  nên không thể nhảy cóc; một bài có thể mở nhiều mức nếu dữ liệu đã đủ.
- **Mức đã mở không bị khóa lại** khi làm sai ở đề sau; học sinh chỉ nhận gợi
  ý ôn tập.
- `bloom_gate.current_*` mô tả tiến độ ở mức đang mở (dùng để mở mức kế tiếp),
  `newly_unlocked` chỉ khác rỗng trong kết quả của đề vừa mở khóa.

#### Hồ sơ năng lực

```http
GET /api/courses/{course_id}/profile?learner_id=learner_a1b2
```

Trả `LearnerProfile`:

```json
{
  "course_id": "course_...",
  "learner_id": "learner_a1b2",
  "assessed": true,
  "overall_mastery": 0.67,
  "level": "proficient",
  "confidence": 0.72,
  "sessions": 2,
  "answered": 12,
  "topics": [{"...": "TopicMastery"}],
  "cognitive": [{"...": "CognitiveMastery, luôn đủ 6 tầng"}],
  "cognitive_level": "analyze",
  "bloom_gate": {
    "unlocked_level": "analyze",
    "next_level": "evaluate",
    "threshold": 0.6,
    "min_attempts": 3,
    "current_attempts": 2,
    "current_correct": 1,
    "current_mastery": 0.5,
    "newly_unlocked": [],
    "message": "Mức Đánh giá đang khóa. Làm tối thiểu 3 câu ở mức Phân tích và đạt ≥60% để mở khóa."
  },
  "weakest_topic": {"...": "TopicMastery"},
  "recommendation": {"action": "practice_topic", "...": "..."},
  "updated_at": "2026-12-04T08:00:00Z"
}
```

Khi chưa có phiên nào, `assessed = false`, `level = "unknown"`,
`overall_mastery = 0.0`, và `recommendation.action = "start_diagnostic"`.

Các `action` có thể có: `start_diagnostic`, `practice_topic`, `review`,
`advance`. `question_ids` là danh sách câu gợi ý (tối đa 5) để frontend mở
phiên luyện tập ngay, tránh bắt người học tự chọn lại.

### 7.5. Đề kiểm tra trải đều trên tài liệu & thang nhận thức

Đây là luồng học sinh dùng trong UI 3 tab (Không gian học → Bài kiểm tra →
Kết quả học tập). Endpoint gộp ba việc: lấy mẫu đều các đoạn tài liệu, sinh đề
theo blueprint các mức Bloom đã mở khóa (bài đầu tiên mở đủ 6 mức để khảo sát),
và mở luôn phiên làm bài tuyến tính.

```http
POST /api/courses/{course_id}/exams
```

```json
{"learner_id": "learner_a1b2", "question_count": 36, "language": "vi"}
```

- `learner_id` mặc định `"local-learner"`.
- `question_count` bỏ trống để số câu co giãn theo tài liệu; nếu gửi, giá trị
  được kẹp trong khoảng **10–50**.
- `language` là `"vi"` hoặc `"en"`.
- Môn chưa có tài liệu hoặc chưa có chunk trả `422 NO_CONTEXT`.

Quy tắc blueprint (`backend/exam_plan.py`):

1. `GET /profile` cho biết `bloom_gate`. Nếu `sessions == 0`, đây là bài khảo
   sát đầu tiên: `access.placement = true` và blueprint mở đủ 6 mức. Các bài
   sau chỉ dùng các mức từ Nhận biết tới `bloom_gate.unlocked_level`.
2. Lấy mẫu đều toàn bộ chunk của môn (không dùng similarity query), tối đa 50.
3. Số câu mặc định = `clamp(số_chunk, 10, 50)` — đề dài theo tài liệu, không
   còn mặc định 6–8 câu trung bình.
4. Mỗi mức đang mở có ít nhất 1 câu khi số câu đủ lớn. Đề có mức bị khóa chia
   đều cho các mức đang mở và dồn phần dư vào mức cao nhất đang mở (mức cần
   chinh phục để mở khóa tiếp). Đề đã mở đủ 6 mức giữ phân bổ ưu tiên nền tảng
   (ví dụ 10 câu: `2/2/2/2/1/1`).
5. Độ khó đi kèm Bloom: `remember`/`understand` → `easy`, `apply`/`analyze` →
   `medium`, `evaluate`/`create` → `hard`.
6. Đề được sắp xếp theo Bloom tăng dần, nên phiên làm bài đi từ dễ đến khó.
7. Mỗi chunk được gán cho ít nhất một câu khi tài liệu ngắn hơn số câu; khi tài
   liệu dài hơn, chunk được lấy mẫu trải đều từ đầu đến cuối.
8. LLM được gọi theo batch tối đa 10 câu/lần. Câu qua quality gate được lưu
   thẳng với `status = "accepted"` để học sinh không phải duyệt thủ công;
   `PATCH /api/questions/{id}/review` vẫn tồn tại cho kho câu hỏi/quản trị.
9. Trước khi gọi LLM, backend tái sử dụng câu `accepted` khớp đúng cặp
   (chunk nguồn, mức Bloom) trong kế hoạch; các slot đã có câu từ kho không
   được gửi đi sinh lại. Nếu mọi slot đều được tái sử dụng, backend không khởi
   tạo LLM client.
10. Các request upload trong cùng học phần và các request tạo đề trong cùng học
    phần được tuần tự hóa bằng khóa theo tài nguyên. Đây là khóa in-process,
    phù hợp khi backend chạy một worker; nhiều worker sẽ cần khóa phân tán.

Response `data` (201):

```json
{
  "session": {"...": "DiagnosticSession, strategy = linear"},
  "blueprint": [
    {"bloom_level": "remember", "difficulty": "easy", "count": 6},
    {"bloom_level": "understand", "difficulty": "easy", "count": 6},
    {"bloom_level": "apply", "difficulty": "medium", "count": 6},
    {"bloom_level": "analyze", "difficulty": "medium", "count": 6},
    {"bloom_level": "evaluate", "difficulty": "hard", "count": 6},
    {"bloom_level": "create", "difficulty": "hard", "count": 6}
  ],
  "access": {
    "placement": true,
    "max_bloom_level": "create",
    "gate": {
      "unlocked_level": "apply",
      "next_level": "analyze",
      "threshold": 0.6,
      "min_attempts": 3,
      "current_attempts": 0,
      "current_correct": 0,
      "current_mastery": 0.0,
      "newly_unlocked": [],
      "message": "Mức Phân tích đang khóa. Làm tối thiểu 3 câu ở mức Vận dụng và đạt ≥60% để mở khóa."
    }
  },
  "coverage": {
    "documents": 2,
    "chunks_total": 120,
    "chunks_sampled": 50,
    "chunks_planned": 36,
    "chunks_used": 36,
    "questions_planned": 36,
    "questions_generated": 34,
    "questions_reused": 2,
    "questions_fallback": 0,
    "questions_total": 36,
    "rejected": 2,
    "failed_batches": 0,
    "retried_slots": 0,
    "recovered_slots": 0
  },
  "generation": {
    "provider": "openai",
    "model": "deepseek-v4.1-flash",
    "prompt_version": "mcq-v1.5"
  }
}
```

- `questions_generated` có thể nhỏ hơn `questions_planned` khi quality gate loại
  câu trùng/thiếu bằng chứng; đề vẫn hợp lệ. `questions_reused` là số câu lấy từ
  kho của môn để bù chỗ trống; `questions_fallback` là số câu chỉ dùng cho đề
  hiện tại (có thể trùng stem với kho) để không đoạn tài liệu nào bị bỏ sót;
  `questions_total = questions_generated + questions_reused + questions_fallback`.
  Dưới 10 câu hợp lệ trả `502 EXAM_GENERATION_FAILED` kèm `details` để chẩn đoán;
  các câu đã sinh trước lỗi vẫn được lưu vào kho để lần tạo đề sau tái sử dụng.
- Mỗi câu do LLM trả về mang `plan_index` (1-based) ứng với mục blueprint; quality
  gate dùng field này để gán đúng Bloom/độ khó/nguồn, nên khi model bỏ sót hoặc
  đảo thứ tự câu thì các câu còn lại không bị lệch tầng. Câu trùng
  `plan_index`, `plan_index` ngoài phạm vi hoặc câu vượt quá số slot bị loại;
  nếu model không trả `plan_index`, backend khớp theo `source_ids` duy nhất rồi
  mới theo thứ tự.
- `chunks_total` là tổng số đoạn của môn trước khi lấy mẫu. Đề chỉ lấy tối đa 50
  đoạn (`chunks_sampled = min(chunks_total, 50)`) và mỗi câu vẫn phải trích đúng
  nguồn được giao, nên `chunks_used` có thể nhỏ hơn `chunks_total` với tài liệu
  dài. UI phải hiển thị `chunks_used/chunks_total`, không phải
  `chunks_used/chunks_sampled`, để không báo sai "phủ toàn bộ".
- Mỗi câu được giao một `source_id` cụ thể trong prompt và quality gate bắt buộc
  câu đó trích đúng nguồn (bằng chứng phải nằm trong chính nguồn được giao), nên
  `chunks_used` phản ánh số đoạn thực sự có câu hỏi. Sau lượt sinh chính, hệ
  thống tái sử dụng câu đã có trong kho cho tầng/đoạn còn thiếu, rồi bù tối đa
  20 lượt theo batch ≤10 câu qua hai vòng. Cuối cùng, nếu vẫn còn đoạn chưa có
  câu, hệ thống sinh câu bù phủ (không lưu vào kho) để ưu tiên phủ đủ tài liệu;
  đoạn chỉ còn thiếu câu sẽ được hỏi ở mức ghi nhớ để tránh lặp lại một mức khó
  vừa thất bại. `retried_slots` và `recovered_slots` cho biết số lượt bù và số
  câu thu được thêm.
- `access.placement = true` ở bài khảo sát đầu tiên; khi đó blueprint có thể
  chứa đủ 6 mức dù `gate` mới mở tới Vận dụng. Từ bài thứ hai,
  `access.max_bloom_level = access.gate.unlocked_level` và mọi batch sinh câu,
  câu tái sử dụng từ kho lẫn câu bù phủ đều bị giới hạn trong các mức đã mở.
- Phiên trả về đã ở trạng thái `in_progress`, câu đầu tiên là tầng thấp nhất.
  Trả lời bằng đúng `POST /api/diagnostics/{session_id}/answers`; thứ tự câu
  được giữ nguyên, không nhảy độ khó như chiến lược `adaptive`.
- Kết quả cuối có `cognitive`: **luôn đủ 6 tầng** (tầng không có câu hỏi có
  `attempts = 0`, `level = "unknown"`) và `cognitive_level` là tầng cao nhất đạt
  tỷ lệ đúng ≥ 60% với **tối thiểu 2 câu**; nếu không tầng nào đủ điều kiện, trả
  `null` (UI hiển thị "Chưa đủ dữ liệu") thay vì gán một tầng may mắn.
- Kết quả cuối cũng trả `bloom_gate` sau khi đã cộng dồn bài vừa làm. Nếu bài
  này mở thêm mức, `newly_unlocked` liệt kê các mức đó để UI hiện thông báo; hồ
  sơ `GET /profile` giữ `newly_unlocked = []` và chỉ còn tiến độ hướng tới mức
  kế tiếp. Mức đã mở được lưu vào profile SQLite nên không mất khi restart.
- Hồ sơ `GET /profile` cộng dồn cả `cognitive` và `cognitive_level` qua các đề,
  nên tab Kết quả học tập không cần lưu lịch sử riêng ở trình duyệt.
- Phiên làm bài nằm trong SQLite (`diagnostic_sessions`) nên restart giữa bài
  vẫn làm tiếp được; câu hỏi và hồ sơ cũng còn nguyên.

### 7.6. Trợ lý học tập theo tài liệu (Document Tutor)

Tab **Trợ lý học tập** hỏi đáp trên đúng tài liệu của học phần. Hội thoại lưu
trong SQLite (`assistant_conversations`, `assistant_messages`) nên tải lại được
sau restart; `schema_version` của DB tăng lên `2` và bản cũ được sao lưu thành
`<db>.bak-<UTC timestamp>` trước khi áp dụng schema mới.

```http
POST /api/courses/{course_id}/assistant/chat
```

```json
{
  "learner_id": "learner_a1b2",
  "document_id": "doc_...",
  "conversation_id": null,
  "message": "Giải thích khái niệm ...",
  "mode": "qa"
}
```

- `document_id` bỏ trống/`null` = phạm vi toàn học phần; có giá trị = chỉ dùng
  chunk của tài liệu đó. Tài liệu phải thuộc đúng `course_id`, nếu không trả
  `404 DOCUMENT_NOT_FOUND` hoặc `422 DOCUMENT_NOT_IN_COURSE`.
- `conversation_id = null` tạo hội thoại mới và gắn cố định phạm vi tài liệu lúc
  tạo. Gửi `document_id` khác phạm vi đã gắn trả
  `422 CONVERSATION_SCOPE_MISMATCH`; UI phải tạo hội thoại mới để đổi phạm vi.
- `mode`: `qa` (mặc định), `explain`, `summary`. `summary` lấy mẫu đều các đoạn
  trong phạm vi thay vì similarity query.
- `message` tối đa 10.000 ký tự ở lớp Pydantic; giới hạn thực tế do
  `QUIZFORGE_ASSISTANT_MAX_MESSAGE_CHARS` (mặc định 2.000) và trả
  `422 ASSISTANT_MESSAGE_TOO_LONG` kèm `details.max_chars`.

Response `data` (200):

```json
{
  "conversation_id": "conv_...",
  "message_id": "msg_...",
  "answer": "Khái niệm ... [S1].",
  "citations": [
    {
      "source_id": "S1",
      "doc_id": "doc_...",
      "file_name": "bai-giang.pdf",
      "page": 12,
      "chunk_index": 34,
      "chunk_id": "doc_...:34",
      "snippet": "Đoạn trích ..."
    }
  ],
  "suggested_questions": ["Tóm tắt ngắn hơn", "Cho một ví dụ thực tế"],
  "mode": "qa",
  "refused": false,
  "prompt_version": "tutor-v1",
  "created_at": "2026-12-16T10:00:00Z"
}
```

Quy tắc grounding và trích dẫn:

1. Backend retrieval theo `course_id` + `doc_id`, đóng gói context có giới hạn
   token/chunk, rồi mới gọi LLM. Prompt `tutor-v1` coi tài liệu, câu hỏi, lịch sử
   và hồ sơ là dữ liệu không đáng tin, và dặn bỏ qua mọi chỉ dẫn nằm trong đó.
2. Nếu retrieval rỗng, backend trả `200` với `refused: true`, `answer` là câu từ
   chối cố định và `citations: []`; **không** khởi tạo/gọi LLM (không cần cấu
   hình API key cho trường hợp này).
3. `citations` do backend map từ `ContextSource`, không lấy từ văn bản model.
   Nhãn `[S9]` không tồn tại bị xóa khỏi câu trả lời; nếu model không trích nguồn
   nào, backend trả toàn bộ source đã đưa vào context để UI vẫn hiển thị nguồn.
4. Hội thoại chỉ thuộc đúng cặp (`course_id`, `learner_id`); người học khác nhận
   `404 CONVERSATION_NOT_FOUND`.
5. Lịch sử gửi vào prompt bị giới hạn `QUIZFORGE_ASSISTANT_HISTORY_MESSAGES`
   (mặc định 6 tin gần nhất). Hai request đồng thời trên cùng hội thoại được
   tuần tự hóa bằng khóa in-process theo `conversation_id`.
6. Rate limit dùng chung bộ đếm in-process với `/exams` và
   `/questions/generate`; khóa theo `learner_id` khi có.

Các route hội thoại:

| Method | Path | Ghi chú |
|---|---|---|
| `GET` | `/api/courses/{course_id}/assistant/conversations?learner_id=...&limit=20` | Danh sách mới nhất trước |
| `GET` | `/api/courses/{course_id}/assistant/conversations/{conversation_id}?learner_id=...` | Chi tiết + toàn bộ tin nhắn |
| `DELETE` | `/api/courses/{course_id}/assistant/conversations/{conversation_id}?learner_id=...` | Xóa hội thoại và tin nhắn |

Biến môi trường của trợ lý:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `QUIZFORGE_ASSISTANT_ENABLED` | `true` | `false` trả `503 ASSISTANT_DISABLED` |
| `QUIZFORGE_ASSISTANT_MAX_MESSAGE_CHARS` | `2000` | Giới hạn ký tự mỗi tin nhắn |
| `QUIZFORGE_ASSISTANT_MAX_CONTEXT_TOKENS` | `4000` | Ngân sách token cho context |
| `QUIZFORGE_ASSISTANT_TOP_K` | `5` | Số chunk retrieval cho `qa`/`explain` |
| `QUIZFORGE_ASSISTANT_HISTORY_MESSAGES` | `6` | Số tin lịch sử đưa vào prompt |
| `QUIZFORGE_ASSISTANT_SUMMARY_TOP_K` | `10` | Số chunk lấy mẫu cho `summary` |
| `QUIZFORGE_ASSISTANT_MAX_CHUNKS` | `8` | Số chunk tối đa trong context |
