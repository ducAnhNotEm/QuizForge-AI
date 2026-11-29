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
      ├─ 3. Yêu cầu sinh câu hỏi trắc nghiệm (Kèm ma trận Bloom & độ khó)
      │     POST /api/courses/{course_id}/questions/generate  (MVP Target Endpoint)
      │     (Hoặc luồng QuestGen gốc: POST /api/threads -> POST .../generations)
      │     └── SV1: Tìm context liên quan
      │     └── SV2: Prompt LLM theo cấp độ Bloom -> Nhận output -> Validate Schema
      │
      ├─ 4. Hiển thị danh sách câu hỏi DRAFT kèm nguồn trích dẫn & mức độ Bloom
      │     UI hiển thị 4 lựa chọn, đáp án, giải thích, nhãn Bloom, tên file & trang trích dẫn
      │
      └─ 5. Người dùng xem xét và Review
            PATCH /api/questions/{question_id}/review
            └── Trạng thái chuyển thành: "accepted" hoặc "rejected"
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
| `NO_CONTEXT` | 422 | Retrieval không trả về đoạn nào đủ gần để sinh câu hỏi | Gợi ý tải thêm tài liệu hoặc đổi chủ đề |
| `QUESTION_NOT_FOUND` | 404 | `question_id` không có trong ngân hàng câu hỏi | Quay lại danh sách câu hỏi |
| `DUPLICATE_QUESTION` | 409 | Câu hỏi trùng ID hoặc trùng stem trong cùng môn | Bỏ qua và sinh batch mới |
| `SERVICE_UNAVAILABLE` | 503 | Chưa cấu hình embedding provider / ChromaDB | Kiểm tra biến môi trường và khởi động lại backend |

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
    "details": {}
  }
}
```

---

## 7. Endpoint Đã Triển Khai Trong `backend/app.py`

`backend/app.py` là lớp tích hợp mỏng, gọi đúng các module đã có. Mọi endpoint
dùng response wrapper ở mục 6. Chạy local:

```bash
uvicorn backend.app:app --reload --port 8000
```

| Method | Path | Request | Ghi chú |
|---|---|---|---|
| `GET` | `/api/health` | — | Trả `status`, `prompt_version`, `question_count` |
| `GET` | `/api/courses` | — | Danh sách môn học |
| `POST` | `/api/courses` | `{"name": str, "description": str}` | Trả 201 kèm `id` |
| `POST` | `/api/courses/{course_id}/documents` | multipart `file` | Parse → chunk → embed → upsert; chặn trùng SHA-256 trong cùng môn (409) |
| `GET` | `/api/courses/{course_id}/documents` | — | Danh sách tài liệu đã lập chỉ mục |
| `GET` | `/api/courses/{course_id}/search` | `?q=...&top_k=5&neighbor_window=0` | Trả `matches` (citation) và `chunks` (đầy đủ) |
| `POST` | `/api/courses/{course_id}/questions/generate` | xem bên dưới | Retrieval → prompt → quality gate → lưu `draft` |
| `GET` | `/api/courses/{course_id}/questions` | `?status=draft\|accepted\|rejected` | Lọc theo trạng thái duyệt |
| `GET` | `/api/questions/{question_id}` | — | Một câu hỏi |
| `PATCH` | `/api/questions/{question_id}/review` | `{"status": "accepted"\|"rejected"}` | Câu `accepted` bắt buộc có `source_refs` |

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
- `query` mặc định là `concept`, sau đó là tên môn học.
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
    "prompt_version": "mcq-v1.1",
    "source_count": 5
  }
}
```

### 7.2. Trạng thái lưu trữ

`CourseCatalog` và `InMemoryQuestionBank` là implementation tham chiếu, chưa
phải database. `create_app(services=...)` nhận repository thay thế, nên khi nhóm
chốt SQLite/PostgreSQL chỉ cần viết lớp mới cùng interface thay vì sửa route.
