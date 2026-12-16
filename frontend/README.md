# QuizForge-AI Frontend

Giao diện Next.js (App Router, TypeScript, Tailwind CSS) được chuyển thể từ bộ thiết kế Cognitive AI (`DESIGN.md`) và điều chỉnh khớp trực tiếp với các endpoint trong `backend/app.py` và `docs/API_CONTRACT.md`.

## Chạy thử nghiệm cùng Backend

### 1. Bật FastAPI Backend (cổng 8000)

Tại thư mục gốc dự án (`d:\AI_sinh_cau_hoi`):

```powershell
$env:QUIZFORGE_LLM_PROVIDER = "gemini"
$env:QUIZFORGE_LLM_MODEL = "gemini-2.5-flash"
$env:GEMINI_API_KEY = "<API_KEY_CUA_BAN>"

uvicorn backend.app:app --reload --port 8000
```

> **Lưu ý Embedding (RAG):** Upload tài liệu (`POST /documents`) và tìm kiếm ngữ nghĩa (`GET /search`) dùng embedding provider cấu hình qua `QUIZFORGE_EMBEDDING_PROVIDER` (`ollama` mặc định với `embeddinggemma` tại `http://127.0.0.1:11434`, hoặc `gemini` / `openai`). Xem `backend/.env.example` để cấu hình.

### 2. Bật Next.js Frontend (cổng 3000)

```powershell
cd frontend
npm install
npm run dev
```

Mở trình duyệt tại `http://localhost:3000`. Next.js tự proxy mọi request `/api/*` sang `http://127.0.0.1:8000/api/*` (có thể ghi đè qua biến môi trường `BACKEND_URL`).

## Kiểm thử Frontend

```powershell
npm test
npx tsc --noEmit
npm run build
```
