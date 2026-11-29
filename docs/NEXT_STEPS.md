# Lộ Trình Việc Cần Làm Tiếp Theo (QuizForge-AI)

> **Bối cảnh:** Nhánh `feature/frontend-adaptive-ui` đã hoàn thiện lớp giao diện Next.js (`frontend/`) dựa trên thiết kế `CogniLearn AI`, nối trực tiếp với toàn bộ REST API hiện có trong [`backend/app.py`](../backend/app.py) và [`docs/API_CONTRACT.md`](./API_CONTRACT.md). Tài liệu này tổng hợp các đầu việc tiếp theo theo thứ tự ưu tiên **P0 → P1 → P2** để đưa hệ thống từ bản chạy thử nghiệm (MVP) lên hoàn chỉnh.

---

## 1. Tổng quan những gì đã xong vs. còn thiếu

| Thành phần | Trạng thái hiện tại | Ghi chú |
|---|---|---|
| **Tạo & quản lý môn học** | Đã nối API (`GET/POST /api/courses`) | Dữ liệu hiện lưu trong RAM (`CourseCatalog`) |
| **Upload PDF/DOCX/TXT & RAG** | Đã nối API (`POST /documents`, `GET /search`) | Embedding đang bắt buộc **Ollama local** (`embeddinggemma`) |
| **Sinh câu hỏi AI + Quality Gate** | Đã nối API (`POST /questions/generate`) | Hỗ trợ Gemini / OpenAI / Ollama; tối đa 10 câu/batch |
| **Kho câu hỏi & Kiểm duyệt** | Đã nối API (`GET /questions`, `PATCH /review`) | Hỗ trợ lọc `draft`/`accepted`/`rejected`, kiểm tra `source_refs` |
| **Luyện tập & Đối chiếu nguồn** | Đã chạy trên Frontend | Điểm số & lịch sử đang lưu cục bộ ở `localStorage` |
| **Bản đồ năng lực & Lịch sử** | UI sẵn sàng (dữ liệu cục bộ) | `backend/schemas.py` đã có schema, `backend/app.py` chưa có route |

---

## 2. Danh sách công việc ưu tiên tiếp theo

### P0 — Cần làm ngay để dùng mượt với Gemini API & không mất dữ liệu

1. **Thêm `GeminiEmbeddingProvider` vào [`backend/embeddings.py`](../backend/embeddings.py)**
   - **Vấn đề:** Hiện tại chỉ cần `GEMINI_API_KEY` là sinh được câu hỏi, nhưng bước upload tài liệu và tìm kiếm RAG vẫn gọi `OllamaEmbeddingProvider` (`http://127.0.0.1:11434`, model `embeddinggemma`). Nếu máy không chạy Ollama, upload file sẽ báo `SERVICE_UNAVAILABLE` / `EMBEDDING_ERROR`.
   - **Việc cần làm:**
     - Thêm `GeminiEmbeddingProvider` (gọi `models/text-embedding-004:embedContent` hoặc `batchEmbedContents` bằng `GEMINI_API_KEY`) trong `create_embedding_provider()`.
     - Cho phép chọn `QUIZFORGE_EMBEDDING_PROVIDER=gemini` (bên cạnh `ollama`).
     - Lưu ý tách collection ChromaDB theo `embedder.model_name` (đã có sẵn trong `vector_store.py`) để không trộn vector khác chiều.

2. **Lưu trữ bền vững (Database Persistence) thay cho In-Memory**
   - **Vấn đề:** `CourseCatalog` và `InMemoryQuestionBank` trong `backend/app.py` hiện lưu trên RAM; mỗi lần restart `uvicorn` là mất danh sách môn học, danh sách file đã đăng ký và ngân hàng câu hỏi (trong khi ChromaDB đã lưu vector trên đĩa).
   - **Việc cần làm:**
     - Hiện thực repository SQLite (cho local dev) hoặc PostgreSQL (theo [`imple.md`](../imple.md) Workstream B) cùng interface với `CourseCatalog` và `InMemoryQuestionBank`, truyền qua `create_app(services=...)` mà không cần sửa routes.

3. **Thêm API xóa tài liệu & đồng bộ ChromaDB**
   - **Vấn đề:** Frontend hiện chỉ xem được danh sách tài liệu đã upload; chưa xóa được file upload nhầm.
   - **Việc cần làm:**
     - Thêm `DELETE /api/courses/{course_id}/documents/{doc_id}` gọi xóa record trong catalog và `delete_document(...)` trong vector store.

---

### P1 — Nối các tính năng Frontend đã giữ lại từ Stitch sang Backend thật

4. **Mở API Student Model & Luyện tập thích ứng (`AttemptRecord` & `ConceptMastery`)**
   - **Bối cảnh:** [`backend/schemas.py`](../backend/schemas.py) đã định nghĩa sẵn `Concept`, `QuizRequest`, `AttemptRecord`, `ConceptMastery`. Giao diện `Bản đồ năng lực` và `Lịch sử luyện tập` đã dựng sẵn UI và đang chạy bằng `localStorage` ([`frontend/src/lib/telemetry.ts`](../frontend/src/lib/telemetry.ts)).
   - **Việc cần làm:**
     - Thêm `POST /api/courses/{course_id}/attempts` để lưu từng lượt trả lời (`selected_option_id`, `dont_know`, `hint_used`, `time_spent_seconds`).
     - Thêm `GET /api/courses/{course_id}/mastery` trả về độ thành thạo theo khái niệm và từng tầng Bloom.
     - Thêm `POST /api/courses/{course_id}/practice/next` chọn câu hỏi tiếp theo theo trình độ / điểm yếu của người học (ZPD).
     - Thay hàm đọc/ghi `localStorage` ở Frontend bằng gọi các API này.

5. **Tự động trích xuất Chủ đề vi mô (Micro-concepts) khi nạp tài liệu**
   - **Bối cảnh:** Stitch có danh sách chủ đề con theo từng tài liệu; hiện Frontend tạm dùng *Sổ tay chủ đề nhanh* lưu cục bộ.
   - **Việc cần làm:**
     - Khi ingest tài liệu (hoặc qua 1 endpoint `/concepts/extract`), trích xuất heading/khái niệm chính gắn với `doc_id` và `chunk_id` để người dùng tick chọn trực tiếp khi sinh câu hỏi.

6. **Chỉnh sửa câu hỏi trực tiếp trong `Kho câu hỏi`**
   - **Việc cần làm:**
     - Thêm `PATCH /api/questions/{question_id}` cho phép giảng viên/người dùng sửa lại câu dẫn, 4 phương án hoặc giải thích trước khi bấm `Chấp nhận`.

---

### P2 — Hoàn thiện chất lượng, xuất đề & vận hành

7. **Xuất bộ đề thi (Export)**
   - Thêm nút xuất danh sách câu hỏi `accepted` ra JSON, DOCX, PDF (kèm phiếu đáp án) hoặc GIFT/Moodle XML.

8. **Xử lý nền cho batch lớn & Upload lớn**
   - Với yêu cầu > 10 câu (gọi nhiều batch) hoặc PDF lớn, chuyển sang job bất đồng bộ (hoặc SSE progress) thay vì chờ 1 HTTP request dài.

9. **Nâng cấp bảo mật & Thiết lập CI tự động**
   - Nâng cấp `next` trong `frontend/package.json` lên bản `15.x` mới nhất đã vá `CVE-2025-66478`.
   - Thêm `.github/workflows/ci.yml` tự động chạy:
     - Backend: `python -m pytest -q`
     - Frontend: `npm test`, `npx tsc --noEmit`, `npm run build`
   - Bổ sung E2E test (Playwright) kiểm thử luồng Tạo môn → Upload → Search → Sinh câu → Duyệt → Luyện tập.

---

## 3. Hướng dẫn chạy nhanh nhánh hiện tại

```powershell
# Terminal 1: Backend (tại thư mục gốc)
$env:QUIZFORGE_LLM_PROVIDER = "gemini"
$env:QUIZFORGE_LLM_MODEL = "gemini-2.5-flash"
$env:GEMINI_API_KEY = "<API_KEY_CUA_BAN>"
uvicorn backend.app:app --reload --port 8000

# Terminal 2: Frontend (tại thư mục frontend/)
cd frontend
npm install
npm run dev
```

Mở `http://localhost:3000` (Next.js tự proxy `/api/*` sang `http://127.0.0.1:8000/api/*`).
