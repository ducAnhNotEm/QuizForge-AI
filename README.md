# QuizForge-AI (AI Tutor)

> **Mục tiêu:** Hệ thống trợ lý AI hỗ trợ sinh viên học tập thông qua việc tải tài liệu bài giảng, trích xuất kiến thức và tự động tạo câu hỏi trắc nghiệm kiểm tra chất lượng cao có dẫn chứng nguồn.

Dự án tham khảo kiến trúc từ [QuestGen-AI-Agent](https://github.com/cRED-f/QuestGen-AI-Agent) và phát triển theo mô hình phân công nhóm 3 người.

---

## 📚 Tài liệu Dự án

- 🧭 [Kế hoạch triển khai thực tế v2 — baseline 04-12-2026 (IMPLEMENTATION_PLAN_V2.md)](IMPLEMENTATION_PLAN_V2.md)
- 📋 [Kế hoạch triển khai lịch sử (IMPLEMENTATION_PLAN.md)](IMPLEMENTATION_PLAN.md)
- 🚦 [Lộ trình việc tiếp theo (docs/NEXT_STEPS.md)](docs/NEXT_STEPS.md)
- 🔌 [Hợp đồng API & JSON Schema (docs/API_CONTRACT.md)](docs/API_CONTRACT.md)
- 🏛️ [Kiến trúc hệ thống tổng quan (docs/ARCHITECTURE.md)](docs/ARCHITECTURE.md)
- 🧠 [Pipeline nhúng và lưu vector (docs/INGESTION.md)](docs/INGESTION.md)
- 🔎 [Kỹ thuật RAG lấy từ Dify (docs/RAG_DIFY_INTEGRATION.md)](docs/RAG_DIFY_INTEGRATION.md)
- 📝 [Biên bản chốt phạm vi MVP (docs/meeting-notes/decisions.md)](docs/meeting-notes/decisions.md)

---

## 👥 Phân công Vai trò Nhóm 3 người

| Thành viên | Vai trò | Khu vực phụ trách chính |
|---|---|---|
| **SV1** | RAG & Document Pipeline | `backend/documents.py`, `backend/ingestion.py`, `backend/retrieval.py` (Upload, trích xuất text, chia chunk, vector indexing) |
| **SV2** | Question Generation & Quality | `backend/generation.py`, `backend/exam_plan.py`, `backend/quality_gate.py` (Blueprint Bloom, prompt, validate JSON Schema, chống trùng lặp) |
| **SV3** | UI & E2E Integration, QA | `frontend/src/app/page.tsx`, `frontend/src/components/` (UI 4 tab, làm đề, kết quả nhận thức, trợ lý học tập, điều phối API và kiểm thử tích hợp) |

---

## 🚀 Công nghệ Sử dụng

- **Frontend:** Next.js (App Router), React, Tailwind CSS, TypeScript
- **Backend:** FastAPI, Python 3.11+, Uvicorn, Pydantic v2
- **Vector & RAG:** LangChain / LlamaIndex, ChromaDB
- **LLM:** Google Gemini / OpenAI / Ollama

---

## ▶️ Chạy Backend

```bash
pip install -r requirements.txt
uvicorn backend.app:app --reload --port 8000
```

Kiểm tra nhanh: `GET http://127.0.0.1:8000/api/health`.

Biến môi trường tối thiểu (mặc định dùng Ollama local):

| Biến | Ý nghĩa |
|---|---|
| `QUIZFORGE_LLM_PROVIDER` | `ollama` (mặc định), `gemini`, `openai` (mọi endpoint OpenAI-compatible: OpenAI, XAH, DeepSeek…) |
| `QUIZFORGE_LLM_MODEL` | Tên model sinh câu hỏi, ví dụ `qwen2.5` hoặc `deepseek-v4.1-flash` |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | Chỉ cần khi chọn provider tương ứng; `OPENAI_API_KEY` dùng chung cho LLM và embedding OpenAI-compatible |
| `OPENAI_API_BASE_URL` | Base URL khi provider là `openai`, ví dụ `https://api.xah.io/v1` |
| `OLLAMA_BASE_URL` | Mặc định `http://127.0.0.1:11434` |
| `QUIZFORGE_EMBEDDING_PROVIDER` | `ollama` (mặc định), `gemini`, `openai` |
| `QUIZFORGE_EMBEDDING_MODEL` | Model nhúng; mặc định tùy provider (`embeddinggemma`, `gemini-embedding-001`, `text-embedding-3-small`) |
| `QUIZFORGE_RETRIEVAL_MAX_DISTANCE` | Ngưỡng cosine distance tối đa của kết quả tìm kiếm; mặc định `0.45`, nên nâng ~`0.7` khi dùng `text-embedding-3-small` |
| `QUIZFORGE_CHROMA_PATH` | Thư mục lưu ChromaDB |
| `QUIZFORGE_DB_PATH` | File SQLite cho môn học/tài liệu/câu hỏi/concept/hồ sơ/phiên làm bài; mặc định `backend/data/quizforge.db`, đặt `memory` để chạy tạm |
| `QUIZFORGE_SESSION_TTL_DAYS` | TTL của phiên làm bài trước khi bị dọn; mặc định `7` |
| `QUIZFORGE_CORS_ORIGINS` | Danh sách origin frontend, phân tách bằng dấu phẩy; mặc định chỉ `http://localhost:3000`, không dùng `*` |
| `QUIZFORGE_RATE_LIMIT_PER_MINUTE` | Rate limit in-process cho endpoint tốn LLM/embedding (`/exams`, `/questions/generate`, `/assistant/chat`); mặc định `30`, đặt `0` để tắt khi test local |
| `QUIZFORGE_ASSISTANT_ENABLED` | Bật/tắt trợ lý học tập; mặc định `true`, đặt `false` để trả `503 ASSISTANT_DISABLED` |
| `QUIZFORGE_ASSISTANT_MAX_MESSAGE_CHARS` | Giới hạn ký tự mỗi tin nhắn chat; mặc định `2000` |
| `QUIZFORGE_ASSISTANT_MAX_CONTEXT_TOKENS` | Ngân sách token context gửi LLM; mặc định `4000` |
| `QUIZFORGE_ASSISTANT_TOP_K` / `QUIZFORGE_ASSISTANT_SUMMARY_TOP_K` | Số chunk retrieval cho hỏi đáp/giải thích và cho tóm tắt; mặc định `5` / `10` |
| `QUIZFORGE_ASSISTANT_HISTORY_MESSAGES` | Số tin nhắn gần nhất đưa vào prompt; mặc định `6` |
| `QUIZFORGE_ASSISTANT_MAX_CHUNKS` | Số chunk tối đa trong một context; mặc định `8` |

> Dữ liệu môn học, tài liệu, câu hỏi, khái niệm, hồ sơ năng lực và phiên làm bài
> được lưu vào SQLite và tồn tại qua lần restart (phiên hết hạn theo TTL).
> Request lỗi trả `error.details.request_id` và header `X-Request-ID` để đối chiếu
> log; API key và nội dung tài liệu/chat không được ghi log.
>
> **Giới hạn bản local:** không có auth, `learner_id` do client gửi, khóa tuần tự
> và rate limit đều in-process (chỉ đúng với một worker), SQLite single writer.
> Nếu deploy public cần bổ sung auth, TLS, rate limit phân tán/phía gateway, DB
> multi-user và quy trình backup.
>
> Khi đổi provider/model embedding, vector cũ không dùng lại được: xóa thư mục
> Chroma hiện tại (hoặc đặt `QUIZFORGE_CHROMA_COLLECTION` mới) rồi upload lại
> tài liệu để lập chỉ mục bằng embedding mới.

Chạy test (không cần mạng, không cần Chroma):

```bash
python -m pytest -q
```

Luồng MVP đã nối: tạo môn → tải tài liệu → tạo đề trải đều trên tài liệu (10–50
câu, đủ 6 mức Bloom, dễ → khó) → làm bài → xem kết quả theo mức nhận thức →
hỏi đáp với trợ lý dựa trên chính tài liệu. Giao diện học sinh có 4 tab:
**Không gian học**, **Bài kiểm tra**, **Kết quả học tập**, **Trợ lý học tập**.
Trợ lý trả lời kèm chip trích dẫn (file, trang/đoạn, đoạn trích), từ chối khi
tài liệu không có thông tin, và lưu hội thoại vào SQLite để tải lại sau restart.
Các API sinh câu hỏi/duyệt câu hỏi cũ vẫn tồn tại cho kho câu hỏi nội bộ nhưng
không còn nút thừa trên UI. Đặc tả chi tiết ở
[`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) mục 7.

---

## ▶️ Chạy Frontend

```bash
cd frontend
npm install
npm run dev
```

Mở `http://localhost:3000`. Next.js proxy `/api/*` sang backend
`http://127.0.0.1:8000`; chạy backend trước khi mở UI.

Kiểm tra frontend: `npm test`, `npm run lint`, `npx tsc --noEmit`, `npm run build`.
Frontend đang dùng Next.js `15.5.31` (bản vá nhánh 15.x) kèm override `postcss`
`8.5.35` để `npm audit` sạch lỗ hổng đã biết tại thời điểm nâng cấp.
