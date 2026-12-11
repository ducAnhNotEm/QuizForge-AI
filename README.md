# QuizForge-AI (AI Tutor)

> **Mục tiêu:** Hệ thống trợ lý AI hỗ trợ sinh viên học tập thông qua việc tải tài liệu bài giảng, trích xuất kiến thức và tự động tạo câu hỏi trắc nghiệm kiểm tra chất lượng cao có dẫn chứng nguồn.

Dự án tham khảo kiến trúc từ [QuestGen-AI-Agent](https://github.com/cRED-f/QuestGen-AI-Agent) và phát triển theo mô hình phân công nhóm 3 người.

---

## 📚 Tài liệu Dự án

- 🤖 [Tài liệu bối cảnh & Handoff cho Claude / AI (CLAUDE_PROJECT_CONTEXT.md)](CLAUDE_PROJECT_CONTEXT.md)
- 📑 [Báo cáo phân công nhiệm vụ nhóm 3 người (BAO_CAO_PHAN_CONG_NHIEM_VU.md)](BAO_CAO_PHAN_CONG_NHIEM_VU.md)
- 🧭 [Kế hoạch triển khai thực tế v2 — baseline 04-12-2026 (IMPLEMENTATION_PLAN_V2.md)](IMPLEMENTATION_PLAN_V2.md)
- 📋 [Kế hoạch triển khai lịch sử (IMPLEMENTATION_PLAN.md)](IMPLEMENTATION_PLAN.md)
- 🔌 [Hợp đồng API & JSON Schema (docs/API_CONTRACT.md)](docs/API_CONTRACT.md)
- 🏛️ [Kiến trúc hệ thống tổng quan (docs/ARCHITECTURE.md)](docs/ARCHITECTURE.md)
- 🧠 [Pipeline nhúng và lưu vector (docs/INGESTION.md)](docs/INGESTION.md)
- 🔎 [Kỹ thuật RAG lấy từ Dify (docs/RAG_DIFY_INTEGRATION.md)](docs/RAG_DIFY_INTEGRATION.md)
- 📝 [Biên bản chốt phạm vi MVP (docs/meeting-notes/decisions.md)](docs/meeting-notes/decisions.md)

---

## 👥 Phân công Vai trò Nhóm 3 người

| Thành viên | Vai trò | Khu vực phụ trách chính |
|---|---|---|
| **SV1** | RAG & Document Pipeline | `backend/documents.py`, `backend/ingestion.py` (Upload, trích xuất text, chia chunk, vector indexing) |
| **SV2** | Question Generation & Quality | `backend/generation.py`, `backend/exam_builder.py` (Prompt engineering, validate JSON Schema, chống trùng lặp) |
| **SV3** | UI & E2E Integration, QA | `app/(root)/chat/page.tsx`, `components/` (Frontend UI, review flow, điều phối API và kiểm thử tích hợp) |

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
| `QUIZFORGE_LLM_PROVIDER` | `ollama` (mặc định), `gemini`, `openai` |
| `QUIZFORGE_LLM_MODEL` | Tên model sinh câu hỏi, ví dụ `qwen2.5` |
| `GEMINI_API_KEY` / `OPENAI_API_KEY` | Chỉ cần khi chọn provider tương ứng |
| `OLLAMA_BASE_URL` | Mặc định `http://127.0.0.1:11434` |
| `QUIZFORGE_EMBEDDING_MODEL` | Model nhúng, mặc định `embeddinggemma` |
| `QUIZFORGE_CHROMA_PATH` | Thư mục lưu ChromaDB |
| `QUIZFORGE_CORS_ORIGINS` | Danh sách origin frontend, phân tách bằng dấu phẩy |

Chạy test (không cần mạng, không cần Chroma):

```bash
python -m pytest -q
```

Luồng MVP đã nối: tạo môn → tải tài liệu → tìm kiếm → sinh câu hỏi (quality
gate + chống trùng) → duyệt `accepted`/`rejected`. Đặc tả chi tiết ở
[`docs/API_CONTRACT.md`](docs/API_CONTRACT.md) mục 7.
