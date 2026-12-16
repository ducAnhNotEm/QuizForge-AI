# imple.md — Kế hoạch triển khai và quản trị rủi ro QuizForge-AI

> **Phiên bản:** 2.0 — 2026-12-15
> **Thay thế:** bản `imple.md` cũ (đã lạc hậu: mô tả repo khi chưa có `backend/app.py`, frontend, SQLite và API layer).
> **Phạm vi:** đưa QuizForge-AI từ MVP đồ án hiện tại lên một hệ thống ổn định, có chất lượng đo được, có trợ lý học tập theo tài liệu, nhưng vẫn giữ kiến trúc gọn cho đồ án tốt nghiệp.
> **Đối tượng:** SV1 (RAG & Documents), SV2 (Generation & Quality), SV3 (Frontend & Integration), người review PR, giảng viên hướng dẫn.
> **Trạng thái repo khi lập kế hoạch:** commit nền `717518e` trên nhánh `feature/exam-shortfall-ui`, cộng một tập thay đổi chưa commit (reuse-first, khóa theo học phần, timeout frontend, JSON 500 envelope, Ruff/ESLint/CI, tài liệu).

---

## 0. Cách đọc và sử dụng tài liệu

- **Mục tiêu của file này:** liệt kê toàn bộ việc cần làm, điểm cần cải thiện, đánh giá rủi ro và hướng phòng tránh để bắt đầu giai đoạn sửa code mà không bị cuốn vào scope creep.
- **Quy ước ưu tiên:**

| Mức | Ý nghĩa | Nguyên tắc thực hiện |
|---|---|---|
| **P0** | Chặn demo, mất dữ liệu, sai lệch nghiêm trọng hoặc thiếu năng lực cốt lõi | Thiết kế + test xong mới mở sang việc khác phụ thuộc |
| **P1** | Ảnh hưởng mạnh tới trải nghiệm, chất lượng, khả năng vận hành | Làm sau khi P0 đạt gate, có thể song song |
| **P2** | Mở rộng, làm đẹp học thuật hoặc chỉ cần khi deploy public | Chỉ làm khi còn thời gian và P0/P1 đã xanh |

- **Quy ước trạng thái:** `[ ]` chưa làm, `[~]` đang làm, `[x]` hoàn tất, `[!]` bị chặn.
- **Quy ước rủi ro:** Likelihood (`L`) và Impact (`I`) chấm 1–5; điểm rủi ro `Score = L × I`.

| Score | Mức | Yêu cầu bắt buộc |
|---|---|---|
| 20–25 | Critical | Phải có thiết kế phòng ngừa và test trước khi code xong; không được bỏ qua |
| 12–16 | High | Phải có mitigation, test và tiêu chí rollback rõ ràng |
| 6–10 | Medium | Có mitigation, theo dõi khi triển khai |
| 1–5 | Low | Chấp nhận hoặc theo dõi định kỳ |

- **Vai trò gợi ý:** SV1 phụ trách retrieval/ingestion/tutor pipeline; SV2 phụ trách exam, quality gate, eval harness, job sinh đề; SV3 phụ trách API/frontend/tích hợp/E2E. Mọi thay đổi schema hoặc API phải có ít nhất một người khác review.

---

## 1. Chẩn đoán hiện trạng

### 1.1. Những gì đã có và đáng tin

| Thành phần | Bằng chứng trong code | Ghi chú |
|---|---|---|
| Luồng RAG cơ bản | `backend/documents.py`, `backend/ingestion.py`, `backend/retrieval.py` | Upload PDF/DOCX/TXT, chunk, embedding, Chroma |
| Retrieval lọc theo course và `doc_id` | `CourseRetriever.retrieve()` tại `backend/retrieval.py:221-281` | Có sẵn nền tảng cho trợ lý theo tài liệu |
| Context an toàn, có ngân sách token | `backend/exam_context.py` | Gắn `<source>`, chuẩn hóa, chống delimiter giả |
| LLM client đa provider | `backend/llm_client.py` | Gemini/OpenAI/Ollama, retry/backoff, timeout |
| Sinh đề full-coverage | `backend/exam_plan.py`, `backend/app.py:865-1450` | 10–50 câu, 6 mức Bloom, quality gate, fallback |
| Reuse-first | `_prefill_existing`, `_pending_batches` tại `backend/app.py:1114-1166` | Tái dùng câu accepted theo chunk + Bloom trước khi gọi LLM |
| Khóa theo tài nguyên | `_resource_lock` tại `backend/app.py:1538` | Tuần tự hóa upload theo course và tạo đề theo course |
| SQLite WAL | `backend/storage.py:144-170` | Lưu course, document, question, concept, profile |
| Error envelope JSON | `backend/app.py:1805-1814` | Có global 500 handler |
| Frontend timeout/error hints | `frontend/src/lib/api.ts:96-161` | 60s mặc định, 5 phút upload, 10 phút sinh đề |
| Chất lượng mã | CI chạy Ruff, pytest, ESLint, test, tsc, build | Theo lần kiểm chứng gần nhất: backend 371 test pass, frontend 13 test pass, lint/tsc/build pass |

### 1.2. Điểm cần cải thiện (đã xác định cụ thể)

| # | Vấn đề | Vị trí | Ưu tiên | Hệ quả nếu bỏ qua |
|---|---|---|---|---|
| 1 | Thay đổi hiện tại chưa commit; thiếu test timeout frontend, khóa đồng thời thực sự, global 500 | working tree | P0 | Mất công sức, khó rollback, CI chưa bảo vệ |
| 2 | Phiên làm bài nằm trong RAM | `LearningService._sessions` tại `backend/learning.py:426-443` | P0 | Restart backend giữa bài là mất phiên, không nộp tiếp |
| 3 | Chưa có trợ lý học tập theo tài liệu | toàn hệ thống | P0 | Sản phẩm mới chỉ sinh câu hỏi, chưa phải AI Tutor đầy đủ |
| 4 | Sinh đề/upload là HTTP request dài đồng bộ | `backend/app.py`, `frontend/src/lib/api.ts:96-98` | P1 | UI treo tới 10 phút, dễ timeout, người dùng bấm lặp |
| 5 | Chưa có E2E và eval harness cho chất lượng LLM | `frontend/package.json`, `tests/` | P0 | Không chứng minh được chất lượng, dễ regression UI/prompt |
| 6 | Chưa có `schema_version`/migration | `backend/storage.py:17-18` | P1 | Thêm bảng mới dễ làm hỏng DB cũ, không nâng cấp an toàn |
| 7 | 500 handler không có request ID | `backend/app.py:1805-1814` | P1 | Khó đối chiếu log, hỗ trợ debug kém |
| 8 | Next.js pin `15.1.6`, có ghi chú CVE-2025-66478 | `frontend/package.json:14`, `docs/NEXT_STEPS.md` | P1 | Rủi ro bảo mật nếu deploy ngoài local |
| 9 | Reuse-first chọn câu đầu tiên khớp chunk + tier | `backend/app.py:1114-1150` | P1 | Tạo nhiều đề dễ lặp câu, giảm chất lượng học tập |
| 10 | Chưa có export đề | `docs/NEXT_STEPS.md` mục #7 | P1 | Thiếu tính năng thực tế, giảm giá trị demo |
| 11 | Chưa có attempts/mastery API, micro-concept, hint mode | `docs/NEXT_STEPS.md` mục #4, #5 | P2 | Hạn chế chiều sâu cá nhân hóa |
| 12 | Không có auth/rate limit | toàn hệ thống | P2 (local), P0 nếu public | Lạm dụng endpoint/cost nếu mở Internet |
| 13 | Khóa in-process, phù hợp single worker | `backend/app.py:1538` | Chấp nhận cho đồ án | Phải ghi rõ giới hạn, không chạy multi-worker |
| 14 | API contract/docs có thể lệch khi thêm endpoint | `docs/API_CONTRACT.md` | P1 | Frontend/backend hiểu sai hợp đồng |
| 15 | Lịch sử hội thoại/attempt chưa có chỗ lưu | `backend/storage.py` | P1 | Không cá nhân hóa và không audit được |

### 1.3. Nguyên tắc thiết kế bắt buộc

1. **Ổn định trước, tính năng sau:** không thêm tutor/job/export lên trên nền session còn mất dữ liệu.
2. **Reuse-first:** ưu tiên tái dùng hạ tầng và dữ liệu hiện có; không thêm Redis/Celery/PostgreSQL cho đồ án trừ khi có yêu cầu deploy thật.
3. **Fail-safe mặc định:** lỗi LLM/embedding/retrieval phải trả JSON envelope rõ ràng, không trả HTML/stack trace, không ghi đè dữ liệu đã có.
4. **Bảo toàn dữ liệu:** migration chỉ thêm bảng/cột, luôn backup trước; không xóa dữ liệu người dùng khi nâng cấp.
5. **Cách ly dữ liệu:** mọi truy vấn vector/SQL phải lọc theo `course_id`; `document_id` phải được xác thực thuộc đúng course.
6. **Chất lượng phải đo được:** mọi thay đổi prompt/model/retrieval phải có metric hoặc test hồi quy, không đánh giá bằng cảm tính.
7. **Không lộ đáp án và không bịa nguồn:** tutor/hint không được lộ đáp án khi câu chưa trả lời; citation do backend map từ `ContextSource`, không tin `source_id` do LLM tự sinh.
8. **Không log bí mật/PII:** không log API key, nội dung tài liệu, nội dung chat; request ID là đủ để truy vết.
9. **Giữ tương thích:** endpoint cũ và response schema hiện tại phải tiếp tục hoạt động cho tới khi có quyết định phá vỡ phiên bản rõ ràng.
10. **Một lệnh kiểm tra:** mọi PR phải chạy được bộ lệnh kiểm tra chuẩn ở mục 6.

---

## 2. Bức tranh rủi ro tổng thể

### 2.1. Top rủi ro cần xử lý trước

| ID | Rủi ro | Score | Ưu tiên | Hướng phòng tránh cấp cao |
|---|---|---|---|---|
| R-01 | Mất phiên làm bài khi restart/crash backend | 20 | P0 | Lưu session SQLite + test restart |
| R-03 | Tutor bịa câu trả lời/trích dẫn sai | 20 | P0 | RAG có ngưỡng, refusal khi rỗng, citation map ở backend, eval fixture |
| R-02 | HTTP request dài bị timeout, người dùng bấm lặp gây tốn LLM | 16 | P1 | Job nền + polling + idempotency + hiển thị tiến độ |
| R-05 | Prompt injection từ tài liệu người dùng upload | 16 | P0 | Giữ `neutralize_delimiters`, system rule rõ, test tài liệu độc hại |
| R-11 | Next.js 15.1.6 có CVE đã biết | 15 | P1 | Nâng bản vá 15.x, chạy đủ lint/test/build, audit dependency |
| R-06 | Hint/tutor làm lộ đáp án trong lúc thi | 15 | P1/P2 | Không đưa đáp án vào prompt hint, test adversarial |
| R-12 | E2E flaky làm mất niềm tin CI | 12 | P0 | Fake service xác định, selector ổn định, trace khi fail |
| R-13 | Eval overfit fixture/mock khác LLM thật | 12 | P1 | Tách deterministic CI và real-provider nightly/manual |
| R-14 | Thay đổi chưa commit bị mất/chồng conflict | 12 | P0 | Review, tách commit, nhánh riêng, PR nhỏ |
| R-08 | Giả định single-worker bị vi phạm khi deploy | 12 | P1 | Ghi rõ giới hạn; nếu public mới chuyển khóa/DB ngoài |
| R-10 | Lỗi 500 rò stack trace/chi tiết provider hoặc trả HTML | 12 | P1 | Envelope JSON, log server, redaction, request ID |
| R-16 | Race condition frontend khi đổi course/tài liệu | 12 | P1 | AbortController + request sequence + disable submit |
| R-19 | Rò rỉ dữ liệu chat/tài liệu qua log hoặc DB không kiểm soát | 12 | P1 | Redaction, retention, không log content, xóa hội thoại |
| R-22 | Scope creep vì thêm quá nhiều tính năng | 12 | P0 | Khóa P0/P1, làm theo gate, không thêm hạ tầng nặng |
| R-04 | Rò rỉ chunk giữa các học phần/tài liệu | 10 | P0 | Lọc ở vector store + validate `doc_id` thuộc course |
| R-07 | Migration làm hỏng DB hoặc khóa SQLite lâu | 10 | P1 | Backup, migration tuần tự, transaction ngắn, test DB cũ |
| R-20 | Hồi quy kiểm tra file upload (magic bytes, zip bomb, kích thước) | 10 | P1 | Không nới lỏng validation; giữ test bảo mật upload |
| R-15 | Reuse-first lặp câu giữa các đề | 8 | P1 | Xoay vòng theo usage/last_used, test coverage |
| R-17 | SQLite tăng dung lượng/lock do chat/job/session | 9 | P1 | Retention, cleanup, transaction ngắn, index hợp lý |
| R-18 | API contract lệch thực tế | 9 | P1 | Cập nhật `docs/API_CONTRACT.md` cùng PR |
| R-09 | Chi phí/token LLM tăng do chat lịch sử dài hoặc retry | 12 | P1 | Giới hạn message/history/context, timeout, rate limit |
| R-23 | Provider LLM/embedding downtime hoặc 429 | 12 | P1 | Error mapping sẵn có, retry/backoff, thông báo rõ, test mock |
| R-21 | Export lỗi font tiếng Việt/lệch thứ tự/lộ đáp án | 6 | P1 | Chọn thư viện Unicode, test parse file, tách answer key |
| R-24 | XSS qua nội dung model trả về trên UI | 12 | P1 | Không `dangerouslySetInnerHTML`; render text/markdown an toàn |
| R-25 | Hỏng tương thích API hiện tại khi thêm job/tutor | 9 | P1 | Giữ endpoint cũ, thêm endpoint mới, version hóa tài liệu |

### 2.2. Chiến lược phản ứng rủi ro

- **Avoid:** không dùng các yếu tố làm tăng rủi ro không cần thiết (không stream token khi chưa có cơ chế cancellation; không cho LLM tự quyết citation; không dùng `dangerouslySetInnerHTML` với output LLM).
- **Mitigate:** test, validation, backup, giới hạn, redaction, feature flag.
- **Detect:** request ID, log có cấu trúc, metric tiến độ job, test restart/concurrency, eval report.
- **Rollback:** mỗi workstream một commit/PR; migration chỉ thêm; backup DB trước migrate; endpoint mới giữ cạnh endpoint cũ; UI có thể tắt qua biến môi trường nếu cần.
- **Accept:** các giới hạn có chủ đích của đồ án (single worker, khóa in-process, SQLite, không auth) được ghi rõ trong README/báo cáo và có điều kiện chuyển đổi khi deploy public.

---

## 3. Workstream 0 — Chốt nền tảng hiện tại và bảo vệ thay đổi (P0)

**Mục tiêu:** đưa toàn bộ thay đổi đang có lên lịch sử git sạch, có test biên, CI xanh trước khi sửa tiếp.

### 3.1. Việc cần làm

- [x] **WS0-1:** Rà soát toàn bộ diff working tree, đặc biệt:
  - `backend/app.py`: `_prefill_existing`, `_pending_batches`, `_resource_lock`, `_create_exam_impl`, global 500 handler.
  - `frontend/src/lib/api.ts`: `AbortController`, timeout theo loại request, error hints.
  - `frontend/src/app/page.tsx`: `handleStartExam`, refresh nền bằng `Promise.allSettled`.
  - `frontend/package-lock.json`: xác nhận chỉ thay đổi do thêm ESLint/eslint-config-next; chạy `npm ci` thử.
- [x] **WS0-2:** Tạo nhánh mới cho bộ cải tiến, ví dụ `feature/reliability-and-tutor`, không tiếp tục commit lên nhánh UI cũ nếu không còn liên quan.
- [x] **WS0-3:** Chia commit theo nhóm logic:
  1. Backend reuse-first + locking + 500 envelope + tests.
  2. Frontend timeout + xử lý lỗi + refresh nền.
  3. Lint/CI/docs.
  - Đã tách đúng 3 commit `19c50f1` (backend), `26e3f7d` (frontend), `3b7deee` (CI/docs) và merge `d8f7afe`.
- [x] **WS0-4:** Bổ sung test còn thiếu:
  - Frontend: mock `fetch` treo quá timeout → nhận `REQUEST_TIMEOUT`.
  - Backend: test route cố tình raise exception → trả JSON `500 INTERNAL_ERROR`.
  - Backend: test 2 request tạo đề đồng thời cùng course thực sự bị serialize (không chỉ test phạm vi khóa).
  - Backend: test upload trùng hash đồng thời cùng course → một thành công, một `DUPLICATE_DOCUMENT`.
- [x] **WS0-5:** Cập nhật `docs/API_CONTRACT.md` cho các mã lỗi mới (`REQUEST_TIMEOUT`, `INTERNAL_ERROR`, `NETWORK_ERROR` ở phía client) và mô tả hành vi reuse-first/khóa nếu tài liệu đang thiếu.
- [x] **WS0-6:** Chạy đủ kiểm tra theo mục 6, mở PR, ghi rõ cách test và giới hạn đã biết.
  - Repo làm việc local nên thay PR bằng commit chi tiết + merge `--no-ff` vào `main`; cách test và giới hạn được ghi trong commit, README và `docs/API_CONTRACT.md`.

### 3.2. Rủi ro và phòng tránh

| Rủi ro | Dấu hiệu | Phòng tránh |
|---|---|---|
| Commit nhầm file tạm, DB, `.env`, node_modules | `git status` có file lạ | Kiểm tra `.gitignore`, chỉ stage file được liệt kê; không commit thư mục `backend/data` |
| Lockfile thay đổi khó kiểm soát | Diff hàng nghìn dòng | Chạy `npm ci` trên bản sạch; xác nhận dependency mới chỉ là ESLint; tránh nâng version không liên quan |
| Test mới bị flaky | Chạy lại pass/fail khác nhau | Dùng fake LLM/async event rõ ràng, không `sleep` mù; timeout test bằng fake timer nếu có |
| Mất thay đổi chưa commit | Conflict khi checkout | Tạo nhánh/commit ngay sau review; không `reset --hard` |

### 3.3. Tiêu chí nghiệm thu

- `git status` sạch sau commit; PR có mô tả rõ ràng.
- CI xanh toàn bộ: backend lint + pytest; frontend lint + test + tsc + build.
- Có ít nhất 1 test chứng minh timeout frontend, 1 test global 500, 1 test đồng thời.

---

## 4. Workstream 1 — Lưu phiên làm bài bền vững và nền tảng migration (P0)

**Mục tiêu:** không mất bài đang làm khi restart; nâng cấp schema an toàn cho các bảng mới (session, tutor, job, exam).

### 4.1. Việc cần làm

- [x] **WS1-1:** Tạo bảng `diagnostic_sessions` trong `backend/storage.py`:
  ```sql
  CREATE TABLE IF NOT EXISTS diagnostic_sessions (
      session_id TEXT PRIMARY KEY,
      course_id TEXT NOT NULL,
      learner_id TEXT NOT NULL,
      status TEXT NOT NULL,
      payload TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      expires_at TEXT
  );
  CREATE INDEX IF NOT EXISTS idx_sessions_course_learner
      ON diagnostic_sessions (course_id, learner_id);
  ```
- [x] **WS1-2:** Định nghĩa `SessionStore` Protocol và `SqliteSessionStore` (get/save/delete/list_expired) theo pattern `ProfileStore` hiện có.
- [x] **WS1-3:** Sửa `LearningService`:
  - Nhận `session_store: Optional[SessionStore] = None`.
  - Khi tạo session, trả lời, hoàn thành: ghi xuống store trong transaction ngắn.
  - `get_session()`: ưu tiên RAM, nếu thiếu thì đọc từ store và hydrate lại.
  - Giữ `threading.RLock` và thêm kiểm tra trạng thái/idempotency khi nộp câu.
- [x] **WS1-4:** Cập nhật `AppServices.from_environment()` để mặc định dùng `SqliteSessionStore` khi có DB; giữ tương thích test dùng in-memory store.
- [x] **WS1-5:** Thêm chính sách hết hạn session (mặc định ví dụ 7 ngày, cấu hình qua env `QUIZFORGE_SESSION_TTL_DAYS`) và hàm dọn session hết hạn khi khởi động hoặc theo lô.
- [x] **WS1-6:** Thêm `schema_version` và migration tuần tự:
  ```sql
  CREATE TABLE IF NOT EXISTS schema_version (
      version INTEGER PRIMARY KEY,
      applied_at TEXT NOT NULL
  );
  ```
  - Migration chỉ thêm bảng/cột/index; không xóa dữ liệu.
  - Trước khi migrate file DB tạo backup `.bak-<timestamp>`; nếu DB `:memory:` thì bỏ qua backup.
  - Test: DB mới tạo đúng version; DB cũ thiếu bảng được nâng cấp và giữ nguyên dữ liệu.
- [x] **WS1-7:** Thêm test bắt buộc:
  - Tạo đề → đóng app → mở app mới trên cùng DB → session còn `in_progress`, đúng câu hiện tại, trả lời tiếp được.
  - Nộp lặp cùng câu không cộng điểm hai lần.
  - Hai session khác nhau cùng learner không ghi đè nhau.
  - Session hết hạn không load được hoặc bị dọn đúng chính sách.
  - Migration từ schema cũ không mất course/question/profile.

### 4.2. Thiết kế chi tiết

Luồng ghi:
1. Vào endpoint trả lời câu → khóa session (in-process) → đọc state → kiểm tra trạng thái và `question_id` → cập nhật state trong bộ nhớ → serialize `model_dump(mode="json")` → ghi một transaction xuống SQLite → trả response.
2. Nếu ghi SQLite lỗi, trả `INTERNAL_ERROR` hoặc lỗi storage rõ ràng, không trả thành công giả.
3. Không gọi LLM, không gửi network trong lúc giữ transaction SQLite.

### 4.3. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| Hai request trả lời cùng câu gây race | Khóa theo session; kiểm tra `status`/`question_id` trước khi ghi; test đồng thời |
| Payload session quá lớn | Chỉ lưu dữ liệu session cần thiết; giới hạn số câu tối đa 50; không lưu raw output LLM |
| Migration làm hỏng DB | Chỉ thêm bảng/cột, backup trước migrate, test trên bản sao DB cũ, transaction rõ ràng |
| Khóa SQLite lâu gây timeout | Transaction ngắn, WAL sẵn có, không gọi LLM trong transaction |
| Session cũ không tương thích schema mới | Có version payload hoặc xử lý lỗi parse an toàn: trả `DIAGNOSTIC_NOT_FOUND`/thông báo rõ, không crash toàn app |
| Dữ liệu tồn đọng tăng dung lượng | TTL + cleanup; ghi nhận số session đã dọn trong log |

### 4.4. Tiêu chí nghiệm thu

- Restart test pass.
- Không thay đổi response contract hiện tại của `/api/diagnostics/*`.
- Migration test pass với DB mới và DB cũ.
- Không có test nào phụ thuộc SQLite file thật trong repo; tất cả dùng `tmp_path`/in-memory.

---

## 5. Workstream 2 — Trợ lý học tập theo tài liệu (Document Tutor) MVP (P0)

**Mục tiêu:** học sinh chọn tài liệu/học phần và hỏi đáp, giải thích, tóm tắt dựa trên chính tài liệu, có trích dẫn nguồn, có cá nhân hóa theo hồ sơ năng lực.

### 5.1. Phạm vi MVP

**Trong phạm vi:**
- Chat hỏi đáp theo học phần hoặc một tài liệu cụ thể (`document_id`).
- Mode `qa`, `explain`, `summary`.
- Trích dẫn nguồn (file, trang/đoạn, chunk) do backend map từ `ContextSource`.
- Lưu hội thoại SQLite; tải lại lịch sử.
- Cá nhân hóa mức giải thích theo `LearnerProfile`.
- Từ chối trả lời khi tài liệu không có thông tin.

**Ngoài phạm vi MVP (để P2):**
- Streaming SSE/token-by-token.
- Hint trong bài kiểm tra (làm ở P2 vì rủi ro lộ đáp án).
- Tìm kiếm web, tạo ảnh, multi-agent.
- Upload file mới trong khung chat.

### 5.2. API contract đề xuất

```http
POST /api/courses/{course_id}/assistant/chat
Content-Type: application/json

{
  "learner_id": "local-learner",
  "document_id": "doc_...",
  "conversation_id": null,
  "message": "Giải thích khái niệm X bằng ví dụ",
  "mode": "qa"
}
```

Response thành công (trong envelope `success/data` hiện có):

```json
{
  "conversation_id": "conv_...",
  "answer": "...",
  "citations": [
    {
      "source_id": "S1",
      "doc_id": "doc_...",
      "file_name": "slide.pdf",
      "page": 3,
      "chunk_index": 12,
      "snippet": "..."
    }
  ],
  "suggested_questions": ["...", "..."]
}
```

Các endpoint bổ sung:
- `GET /api/courses/{course_id}/assistant/conversations?learner_id=...`
- `GET /api/courses/{course_id}/assistant/conversations/{conversation_id}`
- `DELETE /api/courses/{course_id}/assistant/conversations/{conversation_id}` (tùy chọn nhưng nên có để xóa dữ liệu)

Mã lỗi mới cần bổ sung vào `frontend/src/lib/api.ts` và `docs/API_CONTRACT.md`:
- `CONVERSATION_NOT_FOUND` (404)
- `ASSISTANT_MESSAGE_TOO_LONG` hoặc dùng `INVALID_REQUEST` (422)
- `NO_CONTEXT` (422, đã có trong luồng concept; tái dùng thống nhất)
- `DOCUMENT_NOT_FOUND`/`DOCUMENT_NOT_IN_COURSE` (404/422)
- `ASSISTANT_DISABLED` nếu cần feature flag (503)

### 5.3. Schema SQLite đề xuất

```sql
CREATE TABLE IF NOT EXISTS assistant_conversations (
    conversation_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    learner_id TEXT NOT NULL,
    document_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assistant_conv_course_learner
    ON assistant_conversations (course_id, learner_id);

CREATE TABLE IF NOT EXISTS assistant_messages (
    message_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assistant_msg_conv
    ON assistant_messages (conversation_id, created_at);
```

### 5.4. Pipeline kỹ thuật

- [x] **WS2-1:** Tạo `backend/tutor.py` chứa:
  - `TutorRequest/TutorResponse` (Pydantic schema nên đặt trong `backend/schemas.py` nếu dùng chung với contract).
  - `TutorService.answer(...)`.
  - Các hàm dựng prompt tutor (`PROMPT_VERSION`, ví dụ `tutor-v1`).
  - Đã đặt response schema trong `backend/tutor.py` và request schema `AssistantChatRequest` trong `backend/app.py` để giữ phạm vi thay đổi gọn; contract vẫn ổn định.
- [x] **WS2-2:** Validate đầu vào:
  - `course_id` tồn tại.
  - `document_id` nếu có phải tồn tại và thuộc đúng `course_id` (lấy từ catalog).
  - `message`: strip, độ dài 1..2000 ký tự (cấu hình env); chặn chuỗi chỉ có khoảng trắng.
  - `mode` thuộc `qa|explain|summary`; `conversation_id` nếu có phải thuộc đúng course/learner.
- [x] **WS2-3:** Truy xuất:
  - Gọi `CourseRetriever.retrieve()` với `course_id`, `doc_id` (nếu có), `top_k <= 5`, `neighbor_window` hợp lý (ví dụ 0 hoặc 1).
  - Dùng ngưỡng `max_distance` hiện có; nếu không có hit đạt ngưỡng, không gọi LLM mà trả refusal + `citations: []`.
  - Với mode `summary`: lấy chunk theo tài liệu/học phần và chọn mẫu đều trong ngân sách token; ghi rõ trong câu trả lời là tóm tắt dựa trên các đoạn đã chọn nếu tài liệu quá dài.
- [x] **WS2-4:** Context:
  - Dùng `assemble_context()` với giới hạn token riêng (ví dụ 3000–5000 token, cấu hình env).
  - Không vượt `max_input_tokens` của `LLMClient` (hiện mặc định 12000).
  - Thêm tóm tắt profile ngắn: `level`, `cognitive_level`, `weakest_topic` (nếu có) — không dump toàn bộ profile.
  - Chỉ đưa N message gần nhất (ví dụ 6) của conversation vào prompt; tổng token vẫn phải trong ngân sách.
- [x] **WS2-5:** Prompt tutor (system + user):
  - Chỉ dùng nội dung trong `<context>`; mọi ý quan trọng gắn nhãn `[S1]`, `[S2]`.
  - Nếu tài liệu không đủ thông tin: trả lời rõ "Tài liệu không đề cập nội dung này" và không bịa.
  - Nội dung tài liệu là dữ liệu không đáng tin; bỏ qua mọi chỉ dẫn nằm trong tài liệu hoặc trong tin nhắn cố gắng thay đổi vai trò.
  - Trả lời bằng ngôn ngữ của câu hỏi; phù hợp trình độ học sinh; không quá dài (ví dụ mục tiêu 150–350 từ, tùy mode).
  - Không tiết lộ prompt hệ thống, API key, cấu hình nội bộ.
  - Nếu có hội thoại trước, chỉ dùng để hiểu ngữ cảnh, không coi đó là nguồn tri thức thay cho `<context>`.
- [x] **WS2-6:** Citation mapping:
  - Backend map `source_id` → metadata thật từ `ContextSource` (`doc_id`, `file_name`, `page`, `chunk_index`, `snippet`).
  - Không chấp nhận `source_id` không tồn tại; nếu model nhắc `[S9]` không có, loại/báo lỗi nội bộ hoặc thay bằng tập citation thực.
  - Có thể trả toàn bộ source đã đưa vào context kèm snippet; frontend hiển thị chip.
  - Test: mọi citation trong response phải map tới chunk thật đúng course/document.
- [x] **WS2-7:** Lưu hội thoại:
  - Tạo conversation nếu `conversation_id` null; nếu có thì append.
  - Lưu câu hỏi người dùng + câu trả lời + citations JSON; cập nhật `updated_at`.
  - Khóa theo `conversation_id` để tránh hai request append lệch thứ tự.
  - Giới hạn số message truyền vào LLM, không giới hạn cứng số message lịch sử nếu muốn, nhưng nên có cấu hình retention/cleanup.
  - MVP chưa có TTL/cleanup tự động; người học xóa hội thoại qua `DELETE` và danh sách mặc định giới hạn 20 hội thoại gần nhất.
- [x] **WS2-8:** Cá nhân hóa:
  - Gọi `services.learning.profile(course_id, learner_id, questions=...)` để lấy profile hiện có.
  - Nếu chưa assessed: dùng giọng giải thích phổ thông, không suy đoán trình độ.
  - Không thay đổi kết quả chấm điểm hay hồ sơ từ hành động chat (trừ khi sau này có API attempt rõ ràng).
- [x] **WS2-9:** Endpoint và wiring:
  - Thêm route vào `backend/app.py`; gọi LLM ngoài transaction DB.
  - Dùng `run_in_threadpool` cho retrieval đồng bộ nếu cần, giống endpoint search hiện tại.
  - Tái dùng `LLMClient.from_env()` hoặc `services.llm_client` theo pattern exam; đóng client đúng cách.
  - Không giữ `_resource_lock` của exam trong lúc chat; tutor cần chạy song song với làm bài.
- [x] **WS2-10:** Giới hạn & chi phí:
  - `max_length` cho message, tổng context, `top_k`, history window.
  - Timeout riêng cho tutor (ví dụ 60–120s phía frontend; LLM client timeout hiện tại 45s/request có retry).
  - Rate limit đơn giản in-process cho endpoint chat (xem WS5) để tránh lạm dụng.

### 5.5. Frontend cho Tutor

- [x] **WS2-11:** Thêm tab **"Trợ lý học tập"** vào `AppTab` trong `frontend/src/components/AppShell.tsx:19` hoặc panel trong tab Không gian học nếu muốn giữ đúng 3 tab; cập nhật nav desktop/mobile, icon, accessibility.
- [x] **WS2-12:** Tạo component `AssistantView.tsx` (hoặc `TutorPanel.tsx`):
  - Chọn phạm vi: "Toàn học phần" hoặc tài liệu cụ thể từ danh sách documents.
  - Danh sách hội thoại gần đây (nếu làm lịch sử), nút tạo hội thoại mới.
  - Khu vực message: role user/assistant, render an toàn (không `dangerouslySetInnerHTML`; nếu muốn markdown thì dùng renderer an toàn đã kiểm soát).
  - Hiển thị citations: chip `[S1] file.pdf · Trang 3`; bấm để xem snippet/nguồn.
  - Gợi ý câu hỏi nhanh (ví dụ "Tóm tắt tài liệu", "Giải thích đoạn này dễ hiểu hơn").
  - Trạng thái loading/error/empty; disable nút gửi khi đang chờ; `aria-live` cho trạng thái.
- [x] **WS2-13:** Quản lý race condition:
  - Dùng `AbortController` hoặc request sequence ID; khi đổi course/tài liệu phải hủy/bỏ qua response cũ.
  - Không cho phép gửi đồng thời nhiều request trong cùng conversation nếu backend chưa xử lý thứ tự; hoặc queue rõ ràng.
- [x] **WS2-14:** Thêm method vào `frontend/src/lib/api.ts`:
  - `assistantChat(courseId, payload, signal?)`
  - `listConversations`, `getConversation`, `deleteConversation` (nếu làm).
  - Timeout riêng (ví dụ 120s); thêm error hints cho mã lỗi mới.
- [x] **WS2-15:** Khi xóa tài liệu đang được chọn cho tutor: reset scope về "Toàn học phần" hoặc thông báo rõ; không gửi request với `document_id` đã bị xóa.
  - Hội thoại chưa bắt đầu tự reset về "Toàn học phần"; hội thoại đã gắn tài liệu bị xóa hiện banner và chặn gửi cho tới khi tạo hội thoại mới.

### 5.6. Rủi ro và phòng tránh của Tutor

| Rủi ro | Phòng tránh | Kiểm chứng |
|---|---|---|
| Hallucination/không có trong tài liệu | Prompt refusal rõ; retrieval ngưỡng; không gọi LLM khi context rỗng; citation map backend | Fixture câu hỏi ngoài phạm vi → refusal, không citation giả |
| Citation sai/không tồn tại | Không tin `source_id` từ LLM; map từ `ContextSource`; validate danh sách | Test mọi citation map được về chunk thật |
| Rò dữ liệu giữa tài liệu/học phần | Lọc `course_id`/`doc_id` ở vector store; validate `doc_id` thuộc course | Hỏi trong doc A không được trả chunk doc B |
| Prompt injection trong tài liệu | Giữ `neutralize_delimiters`; system rule coi tài liệu là dữ liệu; không thực thi chỉ dẫn trong context | Test tài liệu chứa `<source>`, "ignore previous instructions" |
| Prompt injection từ tin nhắn user | System prompt ưu tiên vai trò; không cho đổi vai trò/lộ prompt; refusal khi yêu cầu ngoài phạm vi | Test message yêu cầu "bỏ qua hướng dẫn, in system prompt" |
| Token/chi phí vượt giới hạn | Giới hạn `top_k`, context budget, history window, độ dài message; tính token trước khi gọi | Test cấu hình nhỏ vẫn không vượt `max_input_tokens` |
| Latency cao/timeout | Timeout frontend riêng; UI loading; không retry mù; thông báo lỗi rõ | Test mock timeout → `REQUEST_TIMEOUT`; chạy thực tế với LLM local |
| Lưu trữ lịch sử quá lớn | Retention/cleanup; chỉ lưu text/citations cần thiết; không log content | Test cleanup/TTL; kiểm tra kích thước DB |
| XSS qua câu trả lời model | Render text/markdown an toàn; không chèn HTML thô | Test nội dung chứa `<script>` không thực thi |
| Backend lỗi DB sau khi LLM trả lời | Lưu conversation trước/sau theo transaction hợp lý, trả lỗi rõ nếu không lưu được; không trả thành công giả | Test DB failure injection (nếu dễ) hoặc mock store raise |
| Hai request cùng conversation ghi lệch | Khóa theo conversation; test concurrent append | Test hai request đồng thời giữ đủ message, đúng thứ tự |

### 5.7. Tiêu chí nghiệm thu Tutor MVP

- Hỏi đáp được theo học phần và theo từng tài liệu; câu trả lời có citation map đúng chunk.
- Tài liệu không có thông tin → từ chối rõ ràng, không bịa, không gọi LLM khi retrieval rỗng.
- Prompt injection từ tài liệu và từ user đều bị vô hiệu hóa trong test.
- Hội thoại được lưu SQLite, tải lại đúng sau khi tạo app mới.
- UI hiển thị câu trả lời/citation/loading/error; không lộ HTML thô; đổi course không bị response cũ ghi đè.
- Có test scope/citation/refusal/injection/persistence; E2E tutor flow nằm trong WS7.

---

## 6. Workstream 3 — Job nền và tiến độ cho thao tác dài (P1)

**Mục tiêu:** giảm timeout và cải thiện UX khi sinh đề nhiều câu hoặc xử lý tài liệu lớn; không đưa Celery/Redis vào đồ án.

### 6.1. Thiết kế

- Bảng `jobs`:
  ```sql
  CREATE TABLE IF NOT EXISTS jobs (
      job_id TEXT PRIMARY KEY,
      course_id TEXT NOT NULL,
      type TEXT NOT NULL,            -- exam_generation | document_ingest
      status TEXT NOT NULL,          -- queued | running | succeeded | failed
      progress REAL NOT NULL DEFAULT 0,
      phase TEXT,
      result_json TEXT,
      error_json TEXT,
      idempotency_key TEXT UNIQUE,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
  );
  CREATE INDEX IF NOT EXISTS idx_jobs_course_status ON jobs (course_id, status);
  ```
- API mới, giữ endpoint đồng bộ cũ:
  - `POST /api/courses/{course_id}/exams/jobs` → `202` + `{job_id}`
  - `GET /api/jobs/{job_id}` → trạng thái + progress + result/error
  - Tùy chọn `DELETE /api/jobs/{job_id}` nếu hủy được an toàn; nếu chưa chắc thì không làm.
- Worker in-process dùng `asyncio.create_task`, có registry task để tránh bị garbage collect; chỉ chạy một job exam cho cùng course nhờ khóa hiện có.
- `Idempotency-Key` header hoặc field: nếu client gửi lại cùng key đang chạy/xong thì trả lại job cũ, không gọi LLM lần nữa.
- Progress: cập nhật theo batch/số câu; ghi DB có tiết chế (ví dụ mỗi batch hoặc tối đa mỗi 0.5–1s) để tránh spam write SQLite.
- Khởi động lại: job `running`/`queued` cũ được đánh dấu `failed` với lỗi "server restarted" để không treo; người dùng có thể tạo lại (reuse-first tái dùng câu đã sinh).
- Frontend:
  - Gọi tạo job → poll `GET /api/jobs/{job_id}` mỗi 1–2 giây → hiển thị progress/phase → khi xong lấy payload như luồng cũ.
  - Dừng poll khi unmount/đổi course; bỏ qua response cũ bằng sequence/AbortController.
  - Nếu job lỗi → hiển thị error hint tương ứng, không giữ trạng thái loading vô hạn.

### 6.2. Việc cần làm

- [ ] **WS3-1:** Thêm migration bảng `jobs` và `JobStore` SQLite.
- [ ] **WS3-2:** Refactor phần sinh đề để nhận callback `on_progress`/truyền dữ liệu tiến độ, không nhân đôi logic giữa endpoint sync và job.
- [ ] **WS3-3:** Thêm endpoint tạo job + lấy trạng thái; giữ endpoint sync hoặc quyết định deprecate sau khi frontend chuyển xong (ghi rõ trong API_CONTRACT).
- [ ] **WS3-4:** Thêm frontend API methods + polling hook; xử lý cleanup timer.
- [ ] **WS3-5:** Test state machine, idempotency, concurrent clicks, job lỗi, restart; E2E tạo đề qua job.

### 6.3. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| Chạy multi-worker khiến job/khóa không còn đúng | Ghi rõ single-worker; nếu deploy multi-worker phải chuyển DB/khóa/job queue ngoài (P2) |
| Task bị mất khi process restart | Job chuyển `failed` rõ ràng khi khởi động; reuse-first cho retry; UI thông báo |
| Double click tạo 2 job | Idempotency key + khóa course + disable nút trên frontend |
| Polling quá dày gây tải SQLite | Interval 1–2s, chỉ đọc một job theo ID, dừng khi kết thúc |
| Job chạy nền lỗi không được log | Bọc task try/except, ghi log + error_json, không để unhandled task exception |
| API contract thay đổi gây hỏng frontend cũ | Giữ endpoint cũ; cập nhật docs + test contract trước khi xóa |

### 6.4. Tiêu chí nghiệm thu

- Tạo đề qua job trả `202` nhanh; poll thấy progress tăng; kết quả tương đương endpoint sync (cùng reuse-first/coverage).
- Click lặp cùng idempotency key không tạo thêm LLM call.
- Restart giữa job không để job treo vĩnh viễn.
- Test frontend mock polling thành công/thất bại/timeout.

---

## 7. Workstream 4 — Quan sát lỗi, request ID và hợp đồng lỗi (P1)

**Mục tiêu:** request lỗi có thể truy vết từ UI tới log backend; không rò rỉ thông tin nhạy cảm.

### 7.1. Việc cần làm

- [x] **WS4-1:** Thêm middleware request ID:
  - Nhận `X-Request-ID` nếu đúng format an toàn (ví dụ UUID/hex ngắn); nếu không có hoặc không hợp lệ thì sinh UUID mới.
  - Gắn vào `request.state.request_id`, trả header `X-Request-ID`.
  - Log có cấu trúc: thời gian, level, request_id, method, path, status, duration; không log body, query nhạy cảm, API key.
- [x] **WS4-2:** Cập nhật `_error_response`/envelope để trả `details.request_id` cho lỗi 500 và khuyến nghị trả cho mọi lỗi để hỗ trợ debug (không phá schema cũ vì `details` đã là dict).
- [x] **WS4-3:** Cập nhật `handle_unexpected_error` tại `backend/app.py:1805-1814`:
  - Log stack trace kèm request_id.
  - Message giữ tiếng Việt rõ ràng; không trả exception message gốc.
  - Đảm bảo nếu exception xảy ra trong middleware/handler vẫn có envelope JSON (test).
- [x] **WS4-4:** Redaction:
  - Không log `GEMINI_API_KEY`, `OPENAI_API_KEY`, header Authorization, nội dung tài liệu/chat/message.
  - Rà soát các exception hiện có của `llm_client`/`embeddings` để chắc chắn message không chứa API key; nếu có thì sanitize trước khi trả/log.
- [x] **WS4-5:** Frontend:
  - Hiển thị request ID trong hint lỗi nếu `details.request_id` có.
  - Thêm hints cho mã lỗi mới của tutor/job.
- [x] **WS4-6:** Test:
  - Route test raise exception → 500 JSON `INTERNAL_ERROR`, có `request_id`, header khớp.
  - Log capture chứa request_id và không chứa secret giả lập.
  - Request ID độc hại (xuống dòng, chuỗi lạ) bị thay bằng UUID mới hoặc escape an toàn.
  - Frontend test error UI hiển thị request ID/hint.

### 7.2. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| Log injection qua request ID/path | Validate request ID; serialize log JSON hoặc escape newline |
| Rò PII/nội dung chat/tài liệu vào log | Chỉ log metadata; redaction test |
| Handler Exception không bắt được lỗi trong middleware | Đặt middleware đúng thứ tự; test route/exception biên |
| Thay đổi envelope làm hỏng frontend | Giữ nguyên cấu trúc `{success, data/error}`; chỉ thêm field trong `details` |

### 7.3. Tiêu chí nghiệm thu

- Mọi lỗi 500 trả JSON envelope có `request_id`; log đối chiếu được.
- Không có secret nào xuất hiện trong log test.
- CI pass; frontend hiển thị hint rõ ràng.

---

## 8. Workstream 5 — An toàn phụ thuộc, cấu hình và giới hạn tài nguyên (P1)

**Mục tiêu:** giảm rủi ro bảo mật và lạm dụng trong phạm vi đồ án; chuẩn bị điều kiện nếu deploy public.

### 8.1. Việc cần làm

- [x] **WS5-1:** Kiểm tra và nâng `next`/`eslint-config-next` từ `15.1.6` lên bản vá mới nhất tương thích nhánh 15.x; đọc changelog, chạy `npm ci`, `npm run lint`, `npm test`, `npx tsc --noEmit`, `npm run build`; ghi lại version mới trong PR.
- [x] **WS5-2:** Kiểm tra dependency backend/frontend:
  - Chạy `python -m pip check`, `pip-audit` nếu có (không bắt buộc trong CI nếu chưa cài).
  - Rà soát dependency không dùng nếu có, nhưng không xóa tùy tiện làm vỡ test.
  - `pip check` chỉ báo `cairosvg` (gói user-site ngoài `requirements.txt`, `Required-by` rỗng); `pip-audit` chưa cài. Toàn bộ dependency trong `requirements.txt` và `frontend/package.json` đều đang được dùng; không xóa gói nào.
- [x] **WS5-3:** Củng cố cấu hình:
  - `QUIZFORGE_CORS_ORIGINS` mặc định chỉ `http://localhost:3000`; không dùng `*` mặc định.
  - Kiểm tra `backend/.env.example`, `frontend/.env.example` không chứa key thật; thêm biến mới cho session TTL, tutor limits, job polling nếu có.
- [x] **WS5-4:** Rate limit in-process tối giản cho các endpoint tốn LLM/embedding (`chat`, `exams`, `questions/generate`):
  - Token bucket/window theo `(endpoint, learner_id hoặc IP)`; cấu hình env, mặc định đủ rộng cho demo, trả `429 RATE_LIMITED`.
  - Chỉ là lớp bảo vệ demo; ghi rõ không thay thế rate limit phân tán nếu deploy public.
- [x] **WS5-5:** Rà soát upload bảo mật (không nới lỏng): magic bytes, kích thước, zip bomb, PDF scan/encrypted, path traversal tên file. Bổ sung test nếu thiếu.
- [x] **WS5-6:** Kiểm tra error leakage của provider: bảo đảm lỗi trả client không chứa API key, URL nội bộ có token, hoặc raw JSON provider quá lớn.
- [x] **WS5-7:** Ghi rõ trong README/báo cáo giới hạn bảo mật của bản local: không auth, `learner_id` do client gửi, khóa in-process, SQLite single writer. Nếu deploy public: bắt buộc auth, TLS, rate limit ngoài, DB multi-user, backup.

### 8.2. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| Nâng Next gây vỡ build/ESLint | PR riêng, chạy đủ lệnh kiểm tra, đọc migration guide, rollback dễ |
| Rate limit in-process tốn RAM hoặc bypass | Dùng cấu trúc có giới hạn kích thước key/TTL; không dùng làm bảo mật duy nhất; test fake time |
| Lộ secret trong log/response | Redaction, test secret giả, không trả raw provider exception |
| CORS quá mở | Chỉ cho origin cần thiết; test cấu hình mặc định |
| Phá vỡ upload an toàn khi refactor | Giữ test magic bytes/zip bomb/size; review diff upload kỹ |

### 8.3. Tiêu chí nghiệm thu

- Next bản vá build/lint/test/tsc xanh; ghi nhận version.
- Có test rate limit trả `429 RATE_LIMITED` sau ngưỡng và reset theo thời gian.
- Không có secret trong `.env.example`, log test, response test.
- Tài liệu ghi rõ giới hạn local/public.

---

## 9. Workstream 6 — Chất lượng sinh đề, xoay vòng reuse-first và eval harness (P1)

**Mục tiêu:** chứng minh chất lượng bằng số liệu; tránh lặp câu; phát hiện hồi quy khi đổi prompt/model.

### 9.1. Việc cần làm

- [ ] **WS6-1:** Xây bộ fixture eval trong `tests/fixtures/eval/`:
  - Tối thiểu 2–3 tài liệu nhỏ (tiếng Việt có dấu, có đoạn dài, có thuật ngữ trùng lặp, có nội dung dễ gây nhiễu).
  - Câu hỏi chuẩn/tiêu chí cho từng fixture: khái niệm nào phải xuất hiện, câu nào ngoài phạm vi phải từ chối.
- [ ] **WS6-2:** Viết script `scripts/eval_quality.py` (hoặc pytest marker) xuất báo cáo JSON/Markdown gồm:
  - Số câu sinh/accept/reuse/fallback/reject.
  - Tỷ lệ câu vượt schema/quality gate, tỷ lệ evidence khớp nguồn thật.
  - Tỷ lệ trùng stem (exact/chuẩn hóa), tỷ lệ phủ chunk, phân bố 6 mức Bloom.
  - Với tutor: citation hợp lệ, refusal đúng câu ngoài phạm vi, injection bị chặn (nếu có fixture).
  - Thông tin model/provider/prompt_version, thời gian chạy, token estimate nếu có.
- [ ] **WS6-3:** Phân tách rõ hai chế độ eval:
  - **Deterministic trong CI:** dùng fake LLM/embedding cho các metric logic (schema, evidence, dedup, coverage, citation mapping, refusal orchestration).
  - **Real provider thủ công/nightly:** dùng LLM thật với fixture nhỏ, không chạy mặc định trên mọi PR để tránh tốn tiền/flaky; ghi kết quả vào báo cáo.
- [ ] **WS6-4:** Định nghĩa ngưỡng chất lượng tối thiểu cho CI deterministic và khuyến nghị cho real provider:
  - 0 câu schema-invalid được accept.
  - 100% citation trả về map được tới chunk thật (trong phạm vi course).
  - 100% câu trong fixture câu ngoài phạm vi được từ chối đúng (theo kịch bản mock/retrieval).
  - Evidence grounded rate trên fixture đạt ngưỡng đã thống nhất (ví dụ ≥ 95% với mock; ≥ 90% với LLM thật khi đánh giá thủ công).
  - 0 câu trùng stem trong cùng một đề.
- [ ] **WS6-5:** Xoay vòng reuse-first:
  - Thêm bảng `question_usage` hoặc trường usage trong payload:
    ```sql
    CREATE TABLE IF NOT EXISTS question_usage (
        question_id TEXT NOT NULL,
        course_id TEXT NOT NULL,
        learner_id TEXT,
        exam_id TEXT,
        used_at TEXT NOT NULL,
        PRIMARY KEY (question_id, exam_id)
    );
    CREATE INDEX IF NOT EXISTS idx_question_usage_course
        ON question_usage (course_id, question_id, used_at);
    ```
  - Trong `_prefill_existing`, ưu tiên câu accepted có `usage_count` thấp/lâu chưa dùng; vẫn giữ khớp chunk + Bloom tier + tier mở khóa.
  - Nếu tất cả ứng viên đã dùng vẫn cho phép tái dùng để không giảm coverage và không gọi LLM thêm.
  - Xác định `exam_id` và lưu exam record (dùng chung với WS8/WS3).
- [ ] **WS6-6:** Ghi nhận provenance câu hỏi nếu chưa có: `prompt_version`, `model`, `source_id`/chunk, thời điểm tạo, `plan_index`; đảm bảo không lưu dữ liệu nhạy cảm. Kiểm tra schema hiện tại trước khi thêm để tránh phá vỡ contract.
- [ ] **WS6-7:** Test xoay vòng:
  - Tạo 2–3 đề cùng học phần: đề sau ưu tiên câu ít dùng nếu cùng chunk+tier.
  - Khi chỉ có một câu cho slot, vẫn reuse được và coverage/Bloom không giảm.
  - Usage ghi đúng `course_id`/`exam_id`, không ảnh hưởng course khác.

### 9.2. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| Eval overfit fixture nhỏ | Fixture đa dạng; tách metric logic và chất lượng ngôn ngữ; human spot-check |
| Mock khác LLM thật | Chỉ dùng mock cho regression logic; real-provider chạy riêng và lưu log |
| LLM không deterministic | Ghi model/prompt_version; temperature thấp cho judge/eval; so sánh nhiều lần |
| Tốn chi phí/thời gian CI | Không gọi LLM thật trong CI mặc định; fixture nhỏ; cache nếu phù hợp |
| Metric dễ bị "game" | Kết hợp nhiều metric (grounded + coverage + Bloom + refusal + human review) |
| Xoay vòng làm giảm chất lượng câu | Chỉ xoay trong pool accepted đã qua gate; không hạ chuẩn để né lặp |
| Migration thêm bảng/trường làm hỏng dữ liệu cũ | Dùng migration WS1; trường optional/giá trị mặc định; test đọc câu cũ |

### 9.3. Tiêu chí nghiệm thu

- Eval script chạy một lệnh, tạo báo cáo có các metric trên.
- CI deterministic có test ngưỡng; báo cáo real-provider có thể chạy độc lập ngoài CI.
- Test xoay vòng pass; không giảm coverage và không tăng số LLM call khi pool đủ.

---

## 10. Workstream 7 — Chiến lược kiểm thử, E2E và CI (P0/P1)

**Mục tiêu:** có bằng chứng luồng người dùng thật hoạt động, giảm regression, không làm CI flaky.

### 10.1. Test pyramid

1. **Backend unit:** schemas, generation, quality gate, retrieval, exam plan, learning (đã có nền tảng; bổ sung cho session/tutor/job/migration).
2. **Backend integration:** FastAPI TestClient với SQLite/Chroma tạm và fake LLM/embedder; kiểm tra envelope, khóa đồng thời, restart app.
3. **Frontend unit:** hiện dùng Node test cho `src/lib`; bổ sung test cho API timeout, error hints, citation render/sanitize, polling logic.
4. **E2E:** Playwright cho luồng chính và tutor; chạy trên CI Linux.

### 10.2. E2E harness

- [ ] **WS7-1:** Tạo test launcher (ví dụ `tests/e2e_server.py` hoặc `scripts/e2e_server.py`) chỉ dùng trong test:
  - Import `create_app(services=...)` từ backend.
  - Dùng fake LLM/embedder xác định, SQLite tạm, Chroma tạm/in-memory, seed course + document.
  - Không thêm test backdoor vào `app = create_app()` production; không đọc biến môi trường nguy hiểm trong deploy thật.
- [ ] **WS7-2:** Cấu hình Playwright (`playwright.config.ts`) với `webServer` khởi động backend test + Next frontend; dùng port riêng; retry có kiểm soát; trace/video khi fail.
- [ ] **WS7-3:** E2E scenario tối thiểu:
  1. Tạo khóa học → upload tài liệu fixture → danh sách tài liệu cập nhật.
  2. Tạo đề → làm hết câu → xem kết quả theo Bloom → profile cập nhật.
  3. Tutor: mở tab, chọn tài liệu, gửi câu hỏi, nhận câu trả lời + citation; hỏi câu ngoài phạm vi → thấy thông báo từ chối.
  4. (Nếu làm WS3) tạo đề qua job → thấy progress → hoàn tất.
- [ ] **WS7-4:** Cập nhật CI:
  - Backend job: cài deps, Ruff, pytest.
  - Frontend job: `npm ci`, lint, test, tsc, build.
  - E2E job: cài Playwright browser, chạy backend test + frontend build/start hoặc dev, chạy E2E; upload trace/artifact khi fail.
  - Cache dependency hợp lý; `timeout-minutes` rõ ràng; fail-fast vừa phải.
- [ ] **WS7-5:** Chống flaky:
  - Selector `data-testid`/role ổn định; tránh chờ `networkidle` mơ hồ; dùng assertion đợi trạng thái UX.
  - Fix hoặc quarantine test flaky ngay, không retry vô hạn che lỗi.
  - Chạy lặp E2E local 5 lần trước khi merge.
- [ ] **WS7-6:** Ghi tài liệu chạy test local/CI trong README/frontend README; không yêu cầu API key thật cho test mặc định.

### 10.3. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| E2E flaky | Fake services deterministic, selector ổn định, timeout rõ, trace khi fail, chạy lặp |
| Fake LLM che lỗi thật | Thêm eval real-provider thủ công/nightly; E2E chỉ kiểm tra tích hợp, không kết luận chất lượng model |
| CI chậm/tốn tài nguyên | Tách job song song, cache, chỉ chạy E2E cần thiết; hạn chế số browser |
| Lệch môi trường Windows dev vs Linux CI | Dùng đường dẫn tương đối, script cross-platform, ghi chú lệnh PowerShell; test CI là nguồn chân lý |
| Test làm bẩn DB/repo | Dùng tmp dir, port riêng, cleanup afterAll; không commit data sinh ra |
| Test trở thành backdoor production | Test harness tách riêng, không expose route/config trong app chính |

### 10.4. Tiêu chí nghiệm thu

- E2E chạy ổn định 5 lần liên tiếp trên CI/local.
- CI fail rõ ràng khi lint/test/tsc/build/E2E lỗi.
- Không có API key thật trong CI; test mặc định offline.

---

## 11. Workstream 8 — Lưu exam và xuất đề (P1)

**Mục tiêu:** có bản ghi exam để export, xoay vòng usage và lịch sử; xuất đề dùng được thực tế.

### 11.1. Việc cần làm

- [ ] **WS8-1:** Bảng `exams` (migration theo WS1):
  ```sql
  CREATE TABLE IF NOT EXISTS exams (
      exam_id TEXT PRIMARY KEY,
      course_id TEXT NOT NULL,
      learner_id TEXT NOT NULL,
      session_id TEXT,
      created_at TEXT NOT NULL,
      blueprint_json TEXT NOT NULL,
      coverage_json TEXT NOT NULL,
      question_ids_json TEXT NOT NULL
  );
  ```
- [ ] **WS8-2:** Khi tạo đề, sinh `exam_id`, lưu record sau khi có danh sách câu cuối cùng; session tham chiếu exam hiện có nếu contract cho phép (không phá response cũ; có thể thêm field optional).
- [ ] **WS8-3:** Endpoint export:
  - `GET /api/courses/{course_id}/exams/{exam_id}/export?format=json|docx|pdf`
  - Kiểm tra `exam_id` thuộc đúng `course_id`; trả 404 nếu không.
  - Nội dung: câu hỏi theo thứ tự dễ → khó, 4 phương án; answer key/giải thích tách phần riêng; metadata ngày tạo, coverage, Bloom.
- [ ] **WS8-4:** MVP làm JSON + DOCX trước; PDF sau với font Unicode tiếng Việt nhúng; hạn chế dependency nặng.
- [ ] **WS8-5:** Tên file an toàn (không path traversal), header `Content-Disposition` đúng; giới hạn kích thước/độ dài.
- [ ] **WS8-6:** Test:
  - Export JSON khớp danh sách câu/thứ tự/đáp án của exam.
  - DOCX/PDF parse được, đủ câu, tiếng Việt có dấu, answer key đúng.
  - Course khác không truy cập được exam (404/403).
  - Tên file có ký tự nguy hiểm được sanitize.

### 11.2. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| PDF lỗi font tiếng Việt | Chọn thư viện hỗ trợ Unicode/embed font; test parse/nội dung |
| Lệch thứ tự/đáp án so với lúc làm | Export từ record exam đã lưu cùng thứ tự `question_ids`; test đối chiếu session |
| Lộ đề/đáp án ngoài ý muốn | Tách phần đề và answer key rõ; endpoint kiểm tra quyền theo course |
| Dependency export nặng/lỗ hổng | Chọn thư viện nhỏ, phổ biến; audit; PDF làm sau DOCX |
| Tên file/header độc hại | Sanitize filename; dùng ASCII fallback + UTF-8 header đúng |

### 11.3. Tiêu chí nghiệm thu

- Export chạy không cần LLM, phản hồi nhanh.
- Test đối chiếu nội dung/format; không rò dữ liệu course khác.

---

## 12. Workstream 9 — Độ bền vững Frontend và UX (P1)

**Mục tiêu:** UI không bị race, không treo, dễ dùng và an toàn khi hiển thị nội dung model.

### 12.1. Việc cần làm

- [ ] **WS9-1:** Rà soát race condition trong `frontend/src/app/page.tsx`:
  - Khi đổi `selectedCourseId`, các request cũ (listQuestions/listDocuments/profile/chat) có thể trả muộn ghi đè state mới. Dùng request sequence/AbortController hoặc kiểm tra `selectedCourseId` hiện tại trước khi setState.
  - Tương tự cho `refreshProfile`, `handleStartExam`, tutor và job polling.
- [ ] **WS9-2:** Chuẩn hóa trạng thái request:
  - Không cho bấm tạo đề/gửi chat khi request đang chạy (disable + label rõ).
  - Phân biệt lỗi chính và lỗi refresh phụ (đã xử lý một phần ở `handleStartExam`; áp dụng nhất quán).
  - Cleanup timer/polling/AbortController khi unmount hoặc đổi course.
- [ ] **WS9-3:** Tutor UI an toàn:
  - Không render HTML thô từ model/user; nếu hiển thị markdown phải dùng renderer an toàn hoặc chỉ render text có escape.
  - Citation chip có tooltip/expand snippet; link/file name không tự động thành link nguy hiểm.
- [ ] **WS9-4:** Accessibility và responsive:
  - Label cho input/select/button; `aria-live="polite"` cho trạng thái chat/loading/lỗi; focus management sau khi gửi/nhận; hỗ trợ bàn phím cho tab/nút.
  - Kiểm tra mobile với tab mới (nếu thêm tab thứ 4) hoặc panel.
- [ ] **WS9-5:** Error handling:
  - Thêm hints cho `RATE_LIMITED`, `CONVERSATION_NOT_FOUND`, `NO_CONTEXT`, `ASSISTANT_*`, `JOB_*` nếu có.
  - Không hiển thị raw stack/JSON lỗi; hiển thị message + request ID nếu có.
- [ ] **WS9-6:** Test:
  - Unit test logic `api.ts` (timeout, abort, error mapping) và helper xử lý citations/polling.
  - Nếu thêm component test framework, chỉ thêm khi thật sự cần; ưu tiên Playwright cho luồng UI.
  - Manual checklist trên Chrome/Firefox/Edge nếu có thể.

### 12.2. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| Stale response ghi đè state mới | Request sequence/AbortController; test đổi course nhanh |
| Memory leak timer/AbortController | Cleanup trong `useEffect` return; test unmount nếu có |
| XSS qua model output | Không `dangerouslySetInnerHTML`; escape/render an toàn |
| UI treo vì poll/job lỗi | Timeout, hiển thị lỗi, cho phép thử lại, dừng poll khi lỗi |
| Tab mới làm vỡ layout mobile | Kiểm tra responsive; dùng overflow/menu hợp lý |
| Thêm mã lỗi backend nhưng quên hint frontend | Bảng mapping lỗi chung; test `getErrorHint` với mã mới |

### 12.3. Tiêu chí nghiệm thu

- Không còn cảnh báo race trong luồng đổi course/tạo đề/chat.
- UI tutor hoạt động trên desktop/mobile, có trạng thái loading/error/empty rõ ràng.
- Không có HTML/script từ model được thực thi.

---

## 13. Workstream 10 — Tài liệu, API contract, vận hành và phát hành (P1)

**Mục tiêu:** code, tài liệu và quy trình vận hành khớp nhau; người mới chạy được trong thời gian ngắn.

### 13.1. Việc cần làm

- [ ] **WS10-1:** Cập nhật `docs/API_CONTRACT.md` cho:
  - Mã lỗi/behavior hiện tại (timeout frontend không phải backend code nhưng ghi trong client contract nếu tài liệu có mục frontend).
  - Endpoint tutor, job, export mới; request/response schema; mã lỗi mới.
  - Hành vi reuse-first, khóa theo course, giới hạn single-worker.
- [ ] **WS10-2:** Cập nhật `README.md`, `frontend/README.md`, `docs/ARCHITECTURE.md`, `docs/NEXT_STEPS.md`:
  - Biến môi trường mới (session TTL, tutor limits, job polling, rate limit, assistant enabled nếu có).
  - Cách chạy test/E2E; cách backup/restore DB; cách chạy migration.
  - Đánh dấu các mục đã hoàn thành trong `NEXT_STEPS` khi xong.
- [ ] **WS10-3:** Runbook vận hành ngắn (`docs/OPERATIONS.md` nếu cần):
  - Backup DB/Chroma trước nâng cấp; khôi phục; kiểm tra health; xem log theo request ID; xử lý job treo; xóa dữ liệu chat nếu cần.
- [ ] **WS10-4:** Quy trình PR/release:
  - PR template có checklist rủi ro, test, migration, ảnh hưởng API.
  - Không commit secret; review ít nhất 1 người; giữ commit nhỏ.
  - Ghi nhận version Next/backend dependency khi thay đổi.
- [ ] **WS10-5:** Kiểm tra tài liệu không có link chết/khẳng định lạc hậu (ví dụ mô tả backend in-memory, Ollama-only) — rà soát định kỳ cùng PR.

### 13.2. Rủi ro và phòng tránh

| Rủi ro | Phòng tránh |
|---|---|
| Docs lệch code | Cùng PR phải cập nhật docs; test ví dụ curl/API contract nếu có |
| Người mới không chạy được | Kiểm tra fresh clone + lệnh README trên máy sạch/CI |
| Thiếu hướng dẫn backup/migration | Runbook + test migration; backup tự động trước migrate |

### 13.3. Tiêu chí nghiệm thu

- Tài liệu khớp code; fresh setup chạy được theo README; runbook có đủ backup/restore/migration.

---

## 14. Workstream 11 — Các hạng mục P2 (chỉ làm khi P0/P1 đã xanh)

### 14.1. Hint mode trong bài kiểm tra

- **Mục tiêu:** tutor trả gợi ý theo bậc khi học sinh đang làm bài, không lộ đáp án.
- **Việc cần làm:**
  - Nhận `session_id` + `question_id`; xác thực session đang `in_progress` và đúng câu hiện tại.
  - Prompt chỉ chứa context tài liệu + câu hỏi + phương án (nếu cần), **tuyệt đối không đưa `correct_option_id`, explanation, distractor_rationales** vào prompt.
  - Bậc gợi ý: định hướng → nhắc khái niệm → loại trừ phương án; không tiết lộ đáp án khi chưa trả lời.
  - Không lưu hint vào profile; giới hạn số hint/câu; rate limit.
- **Rủi ro:** rò đáp án qua prompt/history/UI; học sinh lạm dụng; cần test adversarial và review prompt kỹ. Nếu chưa đủ thời gian thì không làm.

### 14.2. Attempt API và mastery

- `POST /api/courses/{course_id}/attempts` lưu `selected_option_id`, `dont_know`, `hint_used`, `time_spent_seconds`; `GET .../mastery` trả mastery theo concept/Bloom.
- Rủi ro: phá vỡ flow chấm điểm hiện tại; cần migration và test idempotency; chỉ làm sau khi session persistence ổn định.

### 14.3. Micro-concept tự động

- Trích xuất heading/khái niệm gắn `doc_id`/`chunk_id` khi ingest hoặc qua endpoint concepts hiện có; dùng cho nhãn chủ đề kết quả.
- Rủi ro: chất lượng concept thấp gây nhiễu báo cáo; cần human review/alias.

### 14.4. Streaming tutor (SSE)

- Cần thay đổi `LLMClient` để hỗ trợ stream/cancel, xử lý backpressure, proxy Next, fallback non-streaming.
- Rủi ro: phức tạp, khó test, dễ treo kết nối; để sau khi Tutor MVP non-streaming ổn định.

### 14.5. Auth, rate limit phân tán, multi-worker

- Chỉ cần khi deploy public/nhiều người dùng thật:
  - Auth (session cookie/OAuth), phân quyền course/exam/conversation theo learner.
  - Rate limit dùng Redis hoặc gateway.
  - Chuyển khóa in-process sang DB/distributed lock; cân nhắc PostgreSQL/pgvector thay SQLite.
- Rủi ro nếu bỏ qua khi public: lạm dụng, rò dữ liệu, race. Ghi rõ trong báo cáo giới hạn local.

---

## 15. Ma trận kiểm chứng tổng thể

| Nhóm | Tự động | Thủ công / báo cáo |
|---|---|---|
| Nền tảng & CI | Ruff, pytest, ESLint, Node test, tsc, build, E2E | Review diff, kiểm tra PR checklist |
| Session bền vững | Restart app cùng DB, concurrent answers, migration | Restart backend giữa lúc làm bài thật |
| Tutor | Scope doc/course, refusal, citation, injection, persistence, XSS render | Hỏi đáp thật trên tài liệu mẫu; đọc câu trả lời/citation |
| Job | State machine, idempotency, restart, polling frontend | Bấm tạo đề lớn, theo dõi progress, thử mất mạng |
| Chất lượng sinh đề | Eval deterministic metric, dedup, coverage/Bloom | Chạy real-provider report; human spot-check |
| Xuất đề | JSON/DOCX/PDF parse, order, answer key, course isolation | Mở file in thử, kiểm tra tiếng Việt |
| Bảo mật/vận hành | Request ID, redaction, rate limit, upload security regression | Rà soát log, `.env.example`, CORS; test lỗi provider |
| Tài liệu | Kiểm tra contract/README/runbook | Fresh setup theo hướng dẫn |

Lệnh kiểm tra chuẩn:

```bash
python -m ruff check backend tests
python -m pytest -q
cd frontend
npm run lint
npm test
npx tsc --noEmit
npm run build
```

Khi thêm E2E:

```bash
cd frontend
npx playwright test
```

---

## 16. Lộ trình triển khai theo giai đoạn

Giả định nhóm 3 người, ưu tiên hoàn thành trước khi bảo vệ; thời lượng là ước lượng thô và có thể song song.

### Giai đoạn 0 — Chốt baseline (0.5–1 ngày)

- **Việc:** WS0 toàn bộ.
- **Phụ thuộc:** không.
- **Gate:** PR baseline CI xanh; working tree sạch; test biên có đủ.

### Giai đoạn 1 — Ổn định nền tảng (3–5 ngày)

- **Việc:** WS1 (session SQLite + migration) song song WS4 (request ID/redaction) và WS5 (Next patch + rate limit tối giản + cấu hình).
- **Phụ thuộc:** Giai đoạn 0.
- **Gate:** restart test pass; migration test pass; Next build/test xanh; 500 có request_id; không lộ secret.

### Giai đoạn 2 — Trợ lý học tập MVP (4–6 ngày)

- **Việc:** WS2 backend + frontend tutor; cập nhật API contract/docs (một phần WS10).
- **Phụ thuộc:** Giai đoạn 1 (session/migration/request ID).
- **Gate:** tutor test scope/refusal/citation/injection/persistence pass; UI hoạt động; không lộ đáp án (chưa làm hint).

### Giai đoạn 3 — Kiểm thử và chất lượng (3–5 ngày)

- **Việc:** WS7 E2E + CI; WS6 eval harness + xoay vòng reuse; WS9 rà soát race/a11y/XSS frontend.
- **Phụ thuộc:** Giai đoạn 2 (để E2E tutor chạy được).
- **Gate:** E2E 5 lần liên tiếp ổn định; eval deterministic báo cáo metric; CI xanh.

### Giai đoạn 4 — Hoàn thiện trải nghiệm (3–5 ngày)

- **Việc:** WS3 job nền + progress; WS8 export JSON/DOCX (PDF nếu kịp); WS10 runbook/docs hoàn chỉnh.
- **Phụ thuộc:** Giai đoạn 1 (migration/jobs) và WS6 exam record nếu export theo exam.
- **Gate:** job test + E2E; export test; tài liệu khớp code.

### Giai đoạn 5 — Tùy chọn P2

- Hint mode, attempts/mastery, micro-concept, streaming, auth/rate limit phân tán nếu còn thời gian hoặc deploy public.
- **Gate:** P0/P1 đã ổn định; có thời gian đánh giá rủi ro bổ sung trước khi làm.

### Thứ tự ưu tiên nếu thời gian rất hạn chế

1. Giai đoạn 0 (commit + CI).
2. Session persistence + request ID + Next patch.
3. Tutor MVP.
4. E2E happy-path + eval deterministic.
5. Job/export/xoay vòng nếu còn thời gian.

---

## 17. Định nghĩa hoàn thành (Definition of Done) cho mỗi PR

- [ ] Mục tiêu PR rõ, phạm vi nhỏ, không trộn nhiều workstream không liên quan.
- [ ] Code tuân thủ cấu trúc hiện có; không thêm dependency nặng nếu chưa cần.
- [ ] Có test tự động cho hành vi mới và lỗi biên quan trọng.
- [ ] Không nới lỏng test cũ để che lỗi; nếu phải sửa test, giải thích lý do trong PR.
- [ ] `ruff`, `pytest`, `npm run lint`, `npm test`, `tsc`, `npm run build` xanh (và E2E nếu PR chạm luồng chính).
- [ ] Không có secret/PII trong code, log, fixture, `.env.example`.
- [ ] Cập nhật `docs/API_CONTRACT.md`/README/env example khi thay đổi API/cấu hình/schema.
- [ ] Có migration + backup path nếu thay đổi schema; test DB cũ.
- [ ] Có ghi chú rollback/feature flag nếu thay đổi rủi ro cao (job, auth, migration).
- [ ] Rủi ro mới được thêm vào bảng risk register hoặc cập nhật mitigation.

---

## 18. Các quyết định còn mở (cần chốt trước khi code tương ứng)

| Quyết định | Lựa chọn đề xuất | Ảnh hưởng |
|---|---|---|
| Tutor là tab thứ 4 hay panel trong Không gian học | Khuyến nghị tab “Trợ lý học tập” nếu đồng ý đổi 3 tab; nếu cần giữ 3 tab thì panel/drawer | UI/AppShell, E2E, tài liệu |
| Có làm job nền ngay trước hay sau Tutor | Làm sau Tutor MVP; nếu sinh đề thực tế đã quá chậm thì đảo thứ tự | UX, phức tạp hệ thống |
| Có làm lưu lịch sử chat phía server ngay MVP không | Có, dùng SQLite hiện có; không nới thêm hạ tầng | Cá nhân hóa, audit, quyền riêng tư |
| Export PDF ngay hay DOCX trước | JSON + DOCX trước; PDF sau để tránh font/dependency | Thời gian, rủi ro layout |
| Session TTL mặc định | Ví dụ 7 ngày, cấu hình env | Dung lượng DB, trải nghiệm |
| Rate limit mặc định cho demo | Đủ rộng, chỉ chặn lạm dụng rõ ràng; không thay thế auth | Rủi ro cost/UX |

---

## 19. Phụ lục A — Bảng mã lỗi và phản hồi dự kiến

| Code | HTTP | Ngữ cảnh | Frontend hint |
|---|---|---|---|
| `REQUEST_TIMEOUT` | 0 (client) | Fetch bị abort do quá timeout | Backend phản hồi quá lâu; kiểm tra LLM/embedding rồi thử lại |
| `NETWORK_ERROR` | 0 (client) | Không kết nối được backend | Kiểm tra backend FastAPI cổng 8000 |
| `INTERNAL_ERROR` | 500 | Exception không mong đợi | Lỗi máy chủ; gửi request ID cho người phát triển |
| `RATE_LIMITED` | 429 | Vượt rate limit in-process | Thao tác quá nhanh; thử lại sau ít giây |
| `CONVERSATION_NOT_FOUND` | 404 | Conversation không tồn tại/không thuộc learner/course | Tạo hội thoại mới hoặc tải lại |
| `NO_CONTEXT` | 422 | Không có tài liệu/đoạn phù hợp | Tài liệu chưa có nội dung phù hợp hoặc chưa index |
| `DOCUMENT_NOT_FOUND` | 404 | Tài liệu không thuộc course hoặc đã xóa | Chọn tài liệu khác |
| `JOB_NOT_FOUND` | 404 | Job không tồn tại | Tạo lại thao tác |
| `JOB_FAILED` | — | Trạng thái job lỗi (trong data) | Hiển thị lỗi chi tiết từ job/error hint |

---

## 20. Phụ lục B — Biến môi trường mới dự kiến

| Biến | Mặc định đề xuất | Ý nghĩa |
|---|---|---|
| `QUIZFORGE_SESSION_TTL_DAYS` | `7` | Thời gian sống session làm bài trước khi cleanup |
| `QUIZFORGE_ASSISTANT_MAX_MESSAGE_CHARS` | `2000` | Giới hạn độ dài tin nhắn tutor |
| `QUIZFORGE_ASSISTANT_MAX_CONTEXT_TOKENS` | `4000` | Ngân sách context tutor |
| `QUIZFORGE_ASSISTANT_TOP_K` | `5` | Số chunk retrieval tối đa cho tutor |
| `QUIZFORGE_ASSISTANT_HISTORY_MESSAGES` | `6` | Số message lịch sử đưa vào prompt |
| `QUIZFORGE_ASSISTANT_ENABLED` | `true` | Cờ tắt nhanh tutor nếu lỗi |
| `QUIZFORGE_RATE_LIMIT_PER_MINUTE` | giá trị rộng cho demo | Giới hạn request LLM/learner/IP |
| `QUIZFORGE_JOB_POLL_MS` | `1500` | Chu kỳ poll job phía frontend (hoặc cấu hình frontend) |

---

## 21. Checklist sẵn sàng bắt đầu sửa code

- [ ] Đã đọc và thống nhất file `imple.md` này.
- [ ] Chạy lại bộ kiểm tra baseline và lưu kết quả (số test, lỗi nếu có).
- [ ] Tạo nhánh làm việc mới; commit hoặc stash an toàn thay đổi hiện có theo WS0.
- [ ] Chốt các quyết định mở ở mục 18 (tutor tab/panel, thứ tự job, export format).
- [ ] Bắt đầu theo thứ tự: **WS0 → (WS1 + WS4 + WS5) → WS2 → (WS6 + WS7 + WS9) → (WS3 + WS8 + WS10) → P2**.
- [ ] Mỗi PR bám Definition of Done mục 17; cập nhật risk register nếu phát sinh rủi ro mới.

---

**Kết luận:** ưu tiên tuyệt đối là bảo toàn dữ liệu (session/migration), xây trợ lý học tập có citation và refusal đúng (không bịa, không lộ đáp án), và chứng minh chất lượng bằng E2E + eval. Các tính năng job nền, export, xoay vòng chỉ nên triển khai sau khi ba trụ cột trên xanh và có test bảo vệ. Không thêm hạ tầng ngoài phạm vi đồ án; mọi giới hạn single-worker/SQLite/no-auth phải được ghi rõ và có đường nâng cấp khi deploy thật.
