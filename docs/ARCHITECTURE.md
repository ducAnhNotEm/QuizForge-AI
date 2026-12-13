# ARCHITECTURE & DESIGN OVERVIEW
# Dự án: QuizForge-AI (AI Tutor)

> **Mục tiêu:** Tài liệu mô tả kiến trúc tổng thể và luồng tương tác giữa các module cho dự án QuizForge-AI.

---

## 1. Kiến trúc Hệ thống Tổng thể

Hệ thống được xây dựng theo mô hình Client-Server hiện đại:

```
[ Frontend: Next.js (TypeScript, Tailwind CSS) ]
                   │
                   ▼ (REST API / JSON)
[ Backend: FastAPI (Python 3.11+) ]
   ├── Documents & Ingestion (SV1) ───► Vector Database (ChromaDB)
   ├── Metadata, Questions & Profiles ─► SQLite (backend/storage.py)
   ├── Question Generation (SV2)  ───► LLM Provider (Gemini / OpenAI / Ollama)
   └── Integration & Review API (SV3)
```

---

## 2. Phân chia Trách nhiệm & Module (SV1, SV2, SV3)

| Module | Thành viên phụ trách | File / Thư mục chính | Nhiệm vụ |
|---|---|---|---|
| **Retrieval & Documents** | **SV1** | `backend/documents.py`<br>`backend/ingestion.py`<br>`backend/retrieval.py` | Tiếp nhận file tải lên (.pdf, .docx, .txt), bóc tách văn bản, cắt đoạn (chunking), đánh chỉ mục vào Vector Store có gắn thẻ `course_id`; lấy mẫu toàn bộ chunk khi tạo đề. |
| **Generation & Quality** | **SV2** | `backend/generation.py`<br>`backend/exam_plan.py`<br>`backend/quality_gate.py` | Xây blueprint 6 mức Bloom (10–50 câu, dễ → khó), gọi LLM theo batch, validate JSON Schema và bằng chứng trích dẫn trước khi lưu câu hỏi. |
| **Frontend & Integration** | **SV3** | `frontend/src/app/page.tsx`<br>`frontend/src/components/`<br>`backend/app.py` | Giao diện 3 tab Không gian học / Bài kiểm tra / Kết quả học tập; upload tài liệu, tạo đề, làm bài, hiển thị đánh giá theo mức nhận thức. |

---

## 3. Luồng Tương tác End-to-End (M1.1)

```text
[Người dùng]
     │ 1. Chọn Môn học & Upload File (.pdf/.docx/.txt)
     ▼
[Frontend UI]
     │ 2. POST /api/courses/{course_id}/documents
     ▼
[Backend - SV1]
     │ 3. Trích xuất text -> Cắt chunk -> Nhúng vector -> Lưu ChromaDB
     ▼
[Người dùng]
     │ 4. Bấm "Tạo đề kiểm tra"
     ▼
[Backend - SV1]
     │ 5. Lấy mẫu đều toàn bộ chunk của môn (không cần similarity query)
     ▼
[Backend - SV2]
     │ 6. Blueprint: clamp(số chunk, 10, 50) câu, đủ 6 mức Bloom, dễ → khó
     │ 7. Gọi LLM theo batch ≤10 câu; mỗi câu gắn đúng source_id của chunk
     │    được giao; validate schema, trùng lặp, bằng chứng trong chính nguồn đó
     │ 8. Câu hợp lệ lưu thẳng "accepted"; tái dùng câu trong kho cho tầng/đoạn
     │    còn thiếu, bù tối đa 20 lượt theo batch ≤10 qua hai vòng, rồi sinh
     │    câu bù phủ ở mức ghi nhớ (không lưu kho) cho đoạn vẫn còn thiếu
     │ 9. Sắp xếp lại toàn bộ câu theo Bloom rồi độ khó trước khi mở phiên
     ▼
[Frontend UI]
     │ 10. Mở phiên tuyến tính, hiển thị câu 1 ở tầng Nhận biết
     ▼
[Người dùng]
     │ 11. Trả lời từng câu; xem đáp án, giải thích và nguồn sau mỗi câu
     ▼
[Backend - SV3]
        12. Chấm điểm, cập nhật hồ sơ và trả kết quả theo 6 mức nhận thức

Luồng kho câu hỏi nội bộ (giữ để tương thích API, không nằm trong UI học sinh):
`POST /questions/generate` -> câu "draft" -> `PATCH /questions/{id}/review`.
```

---

## 4. Công nghệ Sử dụng
- **Frontend:** Next.js (App Router), React, Tailwind CSS, Lucide Icons.
- **Backend:** Python 3.11, FastAPI, Uvicorn, Pydantic v2.
- **Metadata:** SQLite (WAL) trong `backend/storage.py`, chọn file qua `QUIZFORGE_DB_PATH`.
- **RAG & Vector:** LangChain / LlamaIndex, ChromaDB; embedding qua Ollama, Gemini hoặc endpoint OpenAI-compatible (`/embeddings`).
- **LLM Support:** Google Gemini, OpenAI GPT, hoặc Ollama (Local LLM).
