# Lộ Trình Việc Cần Làm Tiếp Theo (QuizForge-AI)

> **Bối cảnh:** Frontend Next.js (`frontend/`) đã nối trực tiếp với REST API trong [`backend/app.py`](../backend/app.py) và [`docs/API_CONTRACT.md`](./API_CONTRACT.md). Tài liệu này tổng hợp các đầu việc tiếp theo theo thứ tự ưu tiên **P0 → P1 → P2** để đưa hệ thống từ bản chạy thử nghiệm (MVP) lên hoàn chỉnh.
>
> **Cập nhật 11-12-2026:** P0 #2 (lưu trữ SQLite), P0 #3 (API + nút xóa tài liệu) và P1 #6 (sửa câu hỏi nháp) đã hoàn thành, kèm test. Các mục còn lại vẫn giữ nguyên thứ tự ưu tiên.
>
> **Cập nhật 13-12-2026:** Luồng học sinh được rút gọn còn 3 tab (Không gian học / Bài kiểm tra / Kết quả học tập). Đề kiểm tra mới dùng `POST /courses/{id}/exams`: phủ toàn bộ tài liệu, 10–50 câu, đủ 6 mức Bloom, dễ → khó; câu qua quality gate được auto-accept. UI semantic search, kho câu hỏi và luyện tập cũ đã bỏ khỏi luồng học sinh (API vẫn giữ để tương thích).

---

## 1. Tổng quan những gì đã xong vs. còn thiếu

| Thành phần | Trạng thái hiện tại | Ghi chú |
|---|---|---|
| **Tạo & quản lý môn học** | Đã nối API (`GET/POST /api/courses`) | Lưu bền vững trong SQLite (`backend/storage.py`) |
| **Upload PDF/DOCX/TXT & RAG** | Đã nối API (`POST /documents`, `GET /search`) | Embedding hỗ trợ Ollama, Gemini và OpenAI-compatible (`text-embedding-3-small`) |
| **Sinh đề kiểm tra + Quality Gate** | Đã nối API (`POST /courses/{id}/exams`) | Phủ toàn bộ chunk, 10–50 câu, đủ 6 mức Bloom, batch ≤10 câu/lần; câu hợp lệ auto-accept |
| **Kho câu hỏi & Kiểm duyệt** | API còn, không còn trong UI học sinh | `GET /questions`, `PATCH /review`, `PATCH /questions/{id}` giữ cho quản trị/kiểm thử |
| **Bài kiểm tra & Kết quả nhận thức** | Đã chạy trên Frontend | Tab Bài kiểm tra làm đề tuyến tính; tab Kết quả hiển thị 6 tầng Bloom, chủ đề yếu, gợi ý |
| **Hồ sơ năng lực** | Đọc `/profile` (server, persist SQLite) | `cognitive` + `cognitive_level` cộng dồn qua các đề; không cần lịch sử localStorage |

---

## 2. Danh sách công việc ưu tiên tiếp theo

### P0 — Cần làm ngay để dùng mượt với Gemini API & không mất dữ liệu

1. **✅ Đã xong — Embedding không cần Ollama (`GeminiEmbeddingProvider` + OpenAI-compatible)**
   - **Đã làm:** `backend/embeddings.py` có `GeminiEmbeddingProvider` và `OpenAIEmbeddingProvider` (dùng `OPENAI_API_KEY` + `OPENAI_API_BASE_URL`, ví dụ XAH `text-embedding-3-small`), chọn qua `QUIZFORGE_EMBEDDING_PROVIDER=gemini|openai|ollama`. ChromaDB tách collection theo `embedder.model_name` để không trộn vector khác chiều.

2. **✅ Đã xong — Lưu trữ bền vững (Database Persistence) thay cho In-Memory**
   - **Vấn đề:** `CourseCatalog` và `InMemoryQuestionBank` trong `backend/app.py` hiện lưu trên RAM; mỗi lần restart `uvicorn` là mất danh sách môn học, danh sách file đã đăng ký và ngân hàng câu hỏi (trong khi ChromaDB đã lưu vector trên đĩa).
   - **Đã làm:** `backend/storage.py` cung cấp `SqliteCourseCatalog`, `SqliteQuestionBank`, `SqliteConceptCatalog`, `SqliteProfileStore`; `AppServices.from_environment()` chọn SQLite theo `QUIZFORGE_DB_PATH`. Hồ sơ mastery được lưu sau mỗi câu trả lời.

3. **✅ Đã xong — Thêm API xóa tài liệu & đồng bộ ChromaDB**
   - **Vấn đề:** Frontend hiện chỉ xem được danh sách tài liệu đã upload; chưa xóa được file upload nhầm.
   - **Đã làm:** `DELETE /api/courses/{course_id}/documents/{doc_id}` xóa chunk trong Chroma, bản ghi catalog và nguồn concept; frontend có nút xóa trong danh sách tài liệu.

---

### P1 — Hoàn thiện trải nghiệm học sinh và dữ liệu học tập

4. **Mở API Student Model & luyện tập theo điểm yếu (`AttemptRecord` & `ConceptMastery`)**
   - **Bối cảnh:** `backend/schemas.py` đã định nghĩa `Concept`, `QuizRequest`, `AttemptRecord`, `ConceptMastery`; hồ sơ hiện cộng dồn mastery/Bloom từ các đề. Chưa có API lưu từng lượt trả lời có thời gian làm bài và gợi ý luyện riêng.
   - **Việc cần làm:**
     - Thêm `POST /api/courses/{course_id}/attempts` để lưu từng lượt trả lời (`selected_option_id`, `dont_know`, `hint_used`, `time_spent_seconds`).
     - Thêm `GET /api/courses/{course_id}/mastery` trả về độ thành thạo theo khái niệm và từng tầng Bloom.
     - Thêm `POST /api/courses/{course_id}/practice/next` chọn câu hỏi tiếp theo theo trình độ / điểm yếu của người học (ZPD).
     - Hiển thị các gợi ý này trong tab Kết quả học tập thay vì thêm tab mới.

5. **Tự động trích xuất Chủ đề vi mô (Micro-concepts) khi nạp tài liệu**
   - **Bối cảnh:** Đề hiện phủ theo chunk; concept giúp báo cáo chủ đề yếu dễ hiểu hơn với học sinh.
   - **Việc cần làm:**
     - Khi ingest tài liệu (hoặc qua endpoint `/concepts/extract`), trích xuất heading/khái niệm chính gắn với `doc_id` và `chunk_id`; dùng làm nhãn chủ đề trong kết quả, không bắt học sinh tick chọn trước khi tạo đề.

6. **✅ Đã xong — Chỉnh sửa câu hỏi trực tiếp trong kho câu hỏi**
   - **Đã làm:** `PATCH /api/questions/{question_id}` sửa câu dẫn, 4 phương án, đáp án, giải thích, độ khó/Bloom khi câu còn `draft`; validate lại toàn bộ và chặn trùng stem. UI kho câu hỏi đã bỏ khỏi luồng học sinh; API giữ cho quản trị.

---

### P2 — Hoàn thiện chất lượng, xuất đề & vận hành

7. **Xuất bộ đề thi (Export)**
   - Thêm nút xuất danh sách câu hỏi `accepted` ra JSON, DOCX, PDF (kèm phiếu đáp án) hoặc GIFT/Moodle XML.

8. **Xử lý nền cho batch lớn & Upload lớn**
   - Với yêu cầu > 10 câu (gọi nhiều batch) hoặc PDF lớn, chuyển sang job bất đồng bộ (hoặc SSE progress) thay vì chờ 1 HTTP request dài.

9. **Nâng cấp bảo mật & Thiết lập CI tự động**
   - Đã thêm `.github/workflows/ci.yml` chạy tự động:
     - Backend: `python -m pytest -q`
     - Frontend: `npm test`, `npx tsc --noEmit`, `npm run build`
   - Kiểm tra phiên bản `next` trong `frontend/package.json` khi có bản vá `CVE-2025-66478` mới hơn.
   - Bổ sung E2E test (Playwright) kiểm thử luồng Tạo môn → Upload → Tạo đề phủ toàn bộ → Làm bài → Xem kết quả nhận thức.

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
