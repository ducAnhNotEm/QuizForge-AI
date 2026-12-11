# IMPLEMENTATION_PLAN_V2.md — QuizForge-AI

> **Trạng thái:** Kế hoạch thực thi dựa trên code thật tại commit `4023c4b` (nhánh `fix/adaptive-e2e-robustness`), cập nhật ngày **04-12-2026**.
>
> **Tài liệu này thay thế:**
> - Phần "trạng thái milestone" trong `IMPLEMENTATION_PLAN.md` (đang ghi M3A "Not started" dù code đã chạy).
> - Toàn bộ baseline trong `imple.md` (đang mô tả repo ở giai đoạn chưa có `backend/app.py`, chưa có frontend).
>
> Hai tài liệu cũ vẫn giữ để tham khảo lịch sử, nhưng **không dùng để đánh giá tiến độ** nữa.
>
> **Đối tượng đọc:** SV1 (RAG/dữ liệu), SV2 (sinh câu hỏi/thuật toán thích ứng), SV3 (UI/QA/tích hợp), người review PR, giảng viên hướng dẫn.

---

## 0. Tóm tắt điều hành

### 0.1. Sự thật đang có

QuizForge-AI hiện **đã chạy được luồng end-to-end**, không còn là "bộ thư viện backend có test":

```
Tạo môn học
  → Upload PDF/DOCX/TXT
  → Parse + chunk + embedding + Chroma
  → Tìm kiếm lai (vector + keyword rerank)
  → Sinh MCQ bằng Gemini có kiểm duyệt chất lượng
  → Duyệt câu hỏi (accept/reject)
  → Bài kiểm tra đầu vào thích ứng 4–12 câu
  → Hồ sơ năng lực theo chủ đề + gợi ý hành động
  → Hiển thị trên UI "Bản đồ năng lực"
```

Bằng chứng tại thời điểm viết tài liệu:

| Hạng mục | Kết quả |
|---|---|
| Backend tests | **258 passed** (`python -m pytest -q tests`, 8.28s) |
| Frontend tests | **5 passed** (`npm run test`) |
| Frontend build | **OK** (`npm run build`) |
| E2E thủ công | Upload → index → search → generate → diagnostic 8 câu → profile → mastery UI |
| Nhánh hiện tại | `fix/adaptive-e2e-robustness` (2 commit chưa merge) |

### 0.2. Ba việc quan trọng nhất

1. **Làm cho `concept_ids` có dữ liệu thật.** Hiện câu hỏi sinh ra gần như luôn có `concept_ids = []`, nên toàn bộ bài diagnostic bị gom vào một topic `bloom:understand`. Đây là lỗi bản chất làm "bản đồ năng lực" trông đẹp nhưng không đo được nhiều chủ đề.
2. **Chứng minh thuật toán bằng số liệu.** Cần `scripts/simulate_learners.py` + báo cáo hội tụ. Không được tuyên bố "thích ứng tốt" chỉ vì UI chạy.
3. **Đóng vòng bằng chứng tài liệu.** Sửa README hỏng link, thêm ảnh demo, `docs/TEST_PLAN.md`, `docs/EVALUATION_PLAN.md`, và ghi lại quyết định thiết kế ngày 04-12.

### 0.3. Không làm trong đợt này

- Không clone lại Dify. Các kỹ thuật đáng dùng (dedupe embedding, weighted rerank) đã được port và lưu patch trong `docs/dify-patches/`.
- Không rewrite thành 6 bảng + `learner_store.py` + `routes_learning_data.py` + `routes_adaptive.py` đúng nguyên văn issue #14–#16. Thiết kế đó không khớp code hiện tại và tạo rủi ro lớn trước demo.
- Không cam kết "IRT chuẩn" hay "Rasch/Elo chuẩn". Thuật toán hiện tại là một mô hình logistic một tham số **tự xây dựng, chưa hiệu chỉnh**; tài liệu và UI phải nói rõ đây là ước lượng.
- Không thêm OCR, thanh toán, phân quyền phức tạp, xuất đề PDF/Word.

### 0.4. Thứ tự ưu tiên đề xuất

| Thứ tự | Gói việc | Lý do |
|---|---|---|
| 1 | WS-6: tài liệu + demo + test plan | Khóa bằng chứng, đóng #9/#10, không rủi ro code |
| 2 | WS-1: concept extraction + tagging | Mở khóa chất lượng diagnostic, gốc của mọi metric |
| 3 | WS-5: simulation + evaluation | Chứng minh thuật toán, đóng #17 |
| 4 | WS-2: persistence tối thiểu | Chống mất dữ liệu khi restart, cần trước khi demo dài |
| 5 | WS-3/WS-4: tinh chỉnh adaptive + practice loop | Nâng chất lượng sau khi có số liệu |
| 6 | WS-7/WS-8: frontend hardening + observability | Đánh bóng, không chặn demo |

---

## 1. Baseline đã kiểm chứng

### 1.1. Git và môi trường

| Thông tin | Giá trị |
|---|---|
| Repo | `https://github.com/ducAnhNotEm/QuizForge-AI.git` |
| Nhánh hiện tại | `fix/adaptive-e2e-robustness` |
| Commit đầu nhánh | `9067135` — fallback sinh câu hỏi khi query không khớp tài liệu |
| Commit thứ hai | `4023c4b` — đồng bộ bản đồ năng lực với hồ sơ backend |
| Base | `e8541e1` (nhánh `feature/frontend-adaptive-ui`) |
| Trạng thái merge | **Chưa merge** vào base, chưa mở PR |
| Python | 3.12 |
| Node | Next.js 15.1.6, React 19 |

### 1.2. Cổng chất lượng hiện tại

```powershell
# Backend
python -m pytest -q tests
# 284 passed, 1 warning in 6.61s

# Frontend
cd frontend
npm run test       # 5 passed
npm run lint
npm run build      # OK
```

> **Lưu ý vận hành:** không chạy `npm run build` khi `next dev` đang chạy. Build sẽ ghi đè `.next` và dev server có thể báo `Cannot find module './253.js'`. Dừng dev, build, rồi chạy lại dev.

### 1.3. API hiện có

| Method | Đường dẫn | Trạng thái |
|---|---|---|
| GET | `/api/health` | Có |
| GET/POST | `/api/courses` | Có |
| POST/GET | `/api/courses/{course_id}/documents` | Có |
| GET | `/api/courses/{course_id}/search` | Có, hỗ trợ `keyword_weight`, `neighbor_window` |
| GET | `/api/courses/{course_id}/concepts` | Có (WS-1) |
| POST | `/api/courses/{course_id}/concepts/extract` | Có (WS-1) |
| PATCH | `/api/concepts/{concept_id}` | Có (WS-1) |
| POST | `/api/courses/{course_id}/questions/generate` | Có |
| GET | `/api/courses/{course_id}/questions` | Có, lọc `status` |
| GET | `/api/questions/{question_id}` | Có |
| PATCH | `/api/questions/{question_id}/review` | Có |
| POST | `/api/courses/{course_id}/diagnostics` | Có, tạo session |
| GET | `/api/diagnostics/{session_id}` | Có |
| POST | `/api/diagnostics/{session_id}/answers` | Có |
| GET | `/api/courses/{course_id}/profile?learner_id=` | Có |

### 1.4. Module map

| File | Trách nhiệm | Ghi chú |
|---|---|---|
| `backend/app.py` | FastAPI factory, toàn bộ route, `AppServices`, error handlers | ~800 dòng; chưa tách router |
| `backend/schemas.py` | Toàn bộ Pydantic schema, gồm `TargetMCQuestion`, diagnostic/profile, `Concept`, `AttemptRecord`, `ConceptMastery` | 3 schema cuối **chưa được dùng** |
| `backend/catalog.py` | `CourseCatalog`, `DocumentRecord` in-memory, chống trùng SHA-256 | Mất khi restart |
| `backend/concepts.py` | `ConceptRecord`, `ConceptCatalog`, trích xuất n-gram, gắn `concept_ids` | In-memory; ID ổn định theo course + tên |
| `backend/question_bank.py` | `InMemoryQuestionBank`, review status | Mất khi restart |
| `backend/learning.py` | `LearningService`: session, chọn câu, ability, mastery, profile, recommendation | In-memory, có lock |
| `backend/retrieval.py` | `CourseRetriever`, hybrid rerank, `retrieve_fallback`, `_sample_evenly` | Đã port từ Dify |
| `backend/generation.py` | Pipeline generate → parse → quality gate → adapter | Có retry/refusal, nhận danh sách concept |
| `backend/prompts.py` | Prompt MCQ, `PROMPT_VERSION = "mcq-v1.2"` | Hỗ trợ danh sách concept cần bao phủ |
| `backend/quality_gate.py` | Kiểm tra schema, trùng stem, nguồn, distractor | |
| `backend/llm_client.py` | Gemini/OpenAI/Ollama, retry, timeout | |
| `frontend/src/app/page.tsx` | State trung tâm, gọi API, retry generation | |
| `frontend/src/components/DiagnosticView.tsx` | Bài kiểm tra thích ứng | |
| `frontend/src/components/MasteryAndHistoryViews.tsx` | Bản đồ năng lực + lịch sử | Đã đọc profile backend |
| `frontend/src/lib/telemetry.ts` | Lưu attempt luyện tập vào `localStorage` | Chưa đồng bộ backend |

### 1.5. Hạn chế đã biết (phải ghi vào báo cáo)

1. **Toàn bộ dữ liệu mất khi restart backend**: course, document metadata, question, diagnostic session, profile đều in-memory. Vector store Chroma thì persist, nhưng metadata quan hệ thì không.
2. **`concept_ids` từng gần như luôn rỗng.** ~~`GenerateQuestionsRequest.concept_ids` chỉ được truyền vào metadata của câu hỏi, không ảnh hưởng prompt/retrieval.~~ **Đã xử lý một phần ở WS-1 (2026-12-10):** upload tự trích xuất khái niệm, generate tự chọn tối đa 8 concept, truy vấn theo từng concept và gắn nhãn deterministic sau quality gate. Chất lượng vẫn phụ thuộc tài liệu và catalog còn in-memory.
3. **Diagnostic là ước lượng, không phải trắc nghiệm chuẩn hóa.** Ability cập nhật bằng `0.25 * (observed - expected)`, chưa hiệu chỉnh độ khó thật, chưa có SE chuẩn.
4. **Mastery là EMA `0.7*old + 0.3*score`, khởi tạo 0.5.** Topic mới trả lời 1 câu sai sẽ thành 0.35; 1 câu đúng thành 0.65. Con số này rất nhạy với may mắn.
5. **Practice attempt chỉ nằm ở `localStorage`**, không cập nhật profile backend. Recommendation trả `question_ids` nhưng frontend chưa chắc đã dùng hết.
6. **README trỏ tới file không tồn tại**: `CLAUDE_PROJECT_CONTEXT.md`, `BAO_CAO_PHAN_CONG_NHIEM_VU.md`.
7. **Chưa có ảnh/video demo**, chưa có `scripts/simulate_learners.py`, `docs/TEST_PLAN.md`, `docs/EVALUATION_PLAN.md`.
8. **Issue GitHub lệch thiết kế**: #14–#16 mô tả 6 bảng + learner store + router riêng; code thật gom trong `learning.py` và `app.py`.

---

## 2. Đối chiếu issue GitHub và quyết định xử lý

Tại ngày 04-12-2026 có 8 issue mở, 0 PR mở.

| Issue | Nội dung tóm tắt | Thực tế trong code | Quyết định | Việc còn lại |
|---|---|---|---|---|
| **#7** | UI upload, sinh câu hỏi, review, citation | Đã có `WorkspaceView`, `QuestionBankView`, `QuizAndCitationView` | **Đóng sau khi có ảnh demo** | Chụp screenshot 3 trạng thái, ghi evidence |
| **#8** | Tích hợp E2E, timeout, click liên tục | Luồng E2E đã chạy; nút bấm có disable khi loading | **Hoàn tất M4.6; kiểm tra lại M4.7** | Test timeout LLM, double-click, ghi kết quả |
| **#9** | Chạy test, lint, ca lỗi, quét secret | 258 backend + 5 frontend pass; build OK | **Làm nốt checklist** | `npm run lint`, test file lỗi/model timeout, quét secret, viết `TEST_PLAN.md` |
| **#10** | README, ảnh demo, tài liệu báo cáo | README có link hỏng, chưa có ảnh | **Làm** | Sửa README, thêm screenshot/GIF, demo script, phân rõ tái sử dụng vs tự làm |
| **#14** | Concept + learner store + 6 bảng + E1–E5 | Chỉ có schema `Concept`/`AttemptRecord` chưa dùng; chưa có store | **Viết lại phạm vi** | Giữ M3A.3 (concept extraction) → WS-1; bỏ 6 bảng + router riêng; persistence tối giản ở WS-2 |
| **#15** | Mastery, ZPD p=70%, router E6–E9 | Đã có trong `learning.py` với thiết kế khác | **Viết lại phạm vi** | Giữ tinh thần ZPD + mastery; bỏ `mastery.py`/`selection.py`/`routes_adaptive.py`; cải tiến ở WS-3/4 |
| **#16** | API contract v2 + đăng ký router + E2E test | Route nằm trong `app.py`, không có router riêng | **Viết lại phạm vi** | Cập nhật `docs/API_CONTRACT.md`; thêm integration test; không tách router nếu không cần |
| **#17** | Mô phỏng học sinh + evaluation plan | Chưa có | **Làm nguyên** | WS-5 |

### 2.1. Vì sao không làm đúng nguyên văn #14–#16

**#14 — 6 bảng + `learner_store.py` + `routes_learning_data.py`:**

- Code hiện tại đã có `LearningService` xử lý session/profile trong một chỗ, có lock, có test.
- Tách thành 6 bảng + store + router riêng sẽ buộc sửa `AppServices`, `create_app`, toàn bộ test route, frontend API client, và tạo hai nguồn sự thật (in-memory cũ + DB mới).
- Trước demo, rủi ro lớn hơn lợi ích. Cách đúng là **thêm persistence tối giản phía sau interface**, không đổi hình dạng API.

**#15 — `mastery.py`, `selection.py`, ZPD p=70%, E6–E9:**

- Thuật toán hiện tại đã là một dạng chọn câu theo ability + topic coverage. Chỉ thiếu bước làm rõ ZPD và kiểm chứng bằng simulation.
- Issue yêu cầu "Rasch/Elo" với con số cụ thể (`0.1875`, `-0.3125`, `b* ≈ theta - 0.405`) trong khi code dùng logistic slope 4.0. Với slope 4.0, p=0.7 lệch khoảng 0.21, không phải 0.405. Copy công thức sẽ tạo ra hai hệ đơn vị trộn nhau.
- Tách module chỉ đáng làm nếu có >1 thuật toán cần so sánh. Hiện chưa.

**#16 — router riêng + API contract v2:**

- `app.py` hiện ~800 dòng, chưa đến ngưỡng buộc tách. Tách router lúc này chỉ tạo conflict merge.
- Phần có giá trị là **cập nhật `docs/API_CONTRACT.md`** và **integration test**. Giữ phần đó, bỏ phần đăng ký router.

### 2.2. Mẫu comment đóng/viết lại issue

**#7:**

```markdown
Đã hoàn tất trong frontend hiện tại:
- Upload + trạng thái loading/empty/error: `WorkspaceView.tsx`
- Hiển thị câu hỏi, 4 phương án, đáp án, giải thích, citation: `QuizAndCitationView.tsx`
- Accept/Reject: `QuestionBankView.tsx` + `PATCH /api/questions/{id}/review`
- Ảnh demo: `docs/demo/` (đính kèm sau khi chụp)

Đóng issue sau khi ảnh demo được merge.
```

**#14:**

```markdown
Sau khi đối chiếu code tại `4023c4b`, phạm vi issue này được thu gọn:
- GIỮ: trích xuất khái niệm từ chunk (M3A.3) → triển khai trong `backend/concepts.py`, WS-1.
- BỎ: 6 bảng + `learner_store.py` + `routes_learning_data.py` + E1–E5 riêng.
- LÝ DO: `LearningService` hiện đã xử lý session/profile; persistence sẽ được thêm sau interface ở WS-2, không đổi API.

Issue được viết lại thành "[M3A] Trích xuất và gắn khái niệm cho câu hỏi".
```

**#15:**

```markdown
Phần mastery + chọn câu thích ứng đã có trong `backend/learning.py` (không phải `mastery.py`/`selection.py`).
Giữ tinh thần ZPD p=70% nhưng triển khai trong thuật toán hiện tại; bỏ router E6–E9 riêng.
Các cải tiến được theo dõi ở WS-3/WS-4 của `IMPLEMENTATION_PLAN_V2.md`.
```

**#16:**

```markdown
Route hiện nằm trực tiếp trong `backend/app.py`; không có `routes_learning_data.py`/`routes_adaptive.py`.
Giữ lại phần có giá trị:
- cập nhật `docs/API_CONTRACT.md` theo endpoint thật;
- thêm integration test backend với LLM mock.
Không tách router trước demo để tránh conflict.
```

---

## 3. Nguyên tắc kiến trúc

1. **Tiến hóa, không rewrite.** Mọi thay đổi phải chạy được với test cũ trong cùng PR. Nếu phải đổi hành vi, thêm feature flag hoặc tham số mặc định giữ hành vi cũ.
2. **Storage-agnostic.** `LearningService`, `CourseCatalog`, `InMemoryQuestionBank` giữ nguyên interface; persistence được thêm phía sau, không rò rỉ SQL vào route.
3. **Concept-first.** Không có concept ID thật thì mọi metric mastery/ZPD chỉ là một topic giả. Ưu tiên WS-1 trước WS-3/4.
4. **API backward-compatible.** Chỉ thêm field optional/endpoint mới; không đổi tên field cũ. Frontend cũ vẫn phải chạy.
5. **Bằng chứng trước tuyên bố.** Mỗi thay đổi thuật toán phải có test hoặc simulation; mỗi issue đóng phải có commit/ảnh/log.
6. **Không secret trong repo.** Chỉ `.env.example`; `.env` nằm trong `.gitignore`.
7. **Tiếng Việt trong commit/PR.** Theo yêu cầu của nhóm; code/identifier vẫn tiếng Anh.

---

## 4. Các workstream chi tiết

### WS-1 — Trích xuất khái niệm và gắn `concept_ids` (P0)

> **Trạng thái:** đã triển khai trên nhánh `feature/concept-tagging` (2026-12-10).
> Backend 284 test pass; prompt `mcq-v1.2`; 3 endpoint concept đã có trong
> `docs/API_CONTRACT.md`.
>
> **Đã thử tài liệu thật (2026-12-11):** 3 PDF `Mạng nâng cao 4/5/6` qua route
> upload, mỗi tài liệu cho 12 concept; các concept chính đọc được: `Mạng cảm
> biến không dây`, `Giao thức định tuyến`, `Thông điệp yêu cầu tuyến RREQ`,
> `Thông điệp lỗi tuyến RERR`, `Chuẩn truyền thông IEEE 802.15.4`. Chất lượng
> còn lẫn vài cụm generic/fragment, cần duyệt tay hoặc tinh chỉnh thêm.
>
> **Luồng đầy đủ với Gemini (2026-12-11):** sinh 10 câu → 9 accepted; diagnostic
> 8 câu → 8 topic, profile hiển thị đúng tên concept (đã bind resolver từ
> `ConceptCatalog` thay vì in hash).

#### Mục tiêu

Biến `concept_ids` từ trường rỗng thành dữ liệu thật, để:

- Diagnostic có nhiều topic thay vì một `bloom:understand`.
- Mastery theo chủ đề có ý nghĩa.
- Recommendation chọn đúng chủ đề yếu.
- Simulation đo được coverage.

#### Hiện trạng

- `TargetMCQuestion.concept_ids` tồn tại (`backend/schemas.py:192`).
- `GenerateQuestionsRequest.concept_ids` tồn tại (`backend/app.py:155`) nhưng chỉ được truyền vào `generate_validated_questions(..., concept_ids=payload.concept_ids)`.
- Trong `backend/generation.py`, `concept_ids` chỉ được đưa vào `to_target_question(...)` → metadata. Prompt không nhận danh sách này; LLM không biết phải bao phủ khái niệm nào.
- `backend/learning.py:112` `_topic_for()` lấy concept đầu tiên; nếu rỗng thì rơi về Bloom.
- `backend/prompts.py` chỉ có `concept: Optional[str]` đơn lẻ.

#### Thiết kế

**1. Module mới `backend/concepts.py`**

```python
@dataclass(frozen=True)
class ConceptRecord:
    concept_id: str          # concept_<sha256(course_id, name)[:12]>
    course_id: str
    name: str
    aliases: tuple[str, ...]
    importance: float        # 0..1, chuẩn hóa trong course
    source_doc_ids: tuple[str, ...]
```

```python
class ConceptCatalog:
    """Thread-safe in-memory catalog, thay được bằng SQLite ở WS-2."""
    def extract(self, course_id: str, chunks: Sequence[DocumentChunk]) -> list[ConceptRecord]: ...
    def list(self, course_id: str) -> list[ConceptRecord]: ...
    def get(self, concept_id: str) -> ConceptRecord | None: ...
    def replace(self, course_id: str, concepts: Sequence[ConceptRecord]) -> None: ...
```

**2. Thuật toán trích xuất (không cần thư viện NLP nặng)**

Đầu vào: toàn bộ `DocumentChunk.text` của course (lấy từ `vector_store.get_chunks(course_id=...)` hoặc danh sách chunk trả về khi upload).

```
Bước 1 — Chuẩn hóa:
  Unicode NFC, casefold, gộp khoảng trắng, bỏ ký tự điều khiển.

Bước 2 — Ứng viên n-gram:
  Tokenize bằng regex \w+ (giữ tiếng Việt).
  Sinh n-gram 1..3 token.
  Loại n-gram bắt đầu/kết thúc bằng stopword.
  Loại n-gram < 4 ký tự hoặc > 80 ký tự.
  Đếm tần suất trên toàn course.

Bước 3 — Lọc:
  frequency >= 3 (cấu hình được; tài liệu nhỏ dùng >= 2).
  Loại ứng viên là con của ứng viên khác nếu tần suất không cao hơn 1.5 lần.
  Loại trùng sau chuẩn hóa.

Bước 4 — Chấm điểm:
  score = freq * (1 + 0.5 * (n_tokens - 1))
        * (1 + 0.3 * title_bonus)
        * (1 + 0.2 * first_chunk_bonus)
  title_bonus = 1 nếu n-gram xuất hiện trong chunk đầu tiên của tài liệu.
  Chuẩn hóa min-max về 0..1.

Bước 5 — Chọn:
  Lấy tối đa 12 khái niệm (mặc định), tối thiểu 5 nếu tài liệu đủ dài.
  Ưu tiên đa dạng: không lấy hai khái niệm có chứa nhau.
```

> **Vì sao không dùng LLM để trích xuất ngay:** tốn quota, khó test, và kết quả không deterministic. LLM extraction có thể là endpoint riêng sau này, có cache theo hash tài liệu.

**3. Gắn concept cho câu hỏi**

```python
def assign_concept_ids(
    question: TargetMCQuestion,
    concepts: Sequence[ConceptRecord],
    requested_ids: Sequence[str] = (),
) -> list[str]:
    text = " ".join([
        question.question,
        next(o.text for o in question.options if o.id == question.correct_option_id),
        question.explanation,
    ])
    scored = sorted(
        ((concept, lexical_overlap(text, concept.name, concept.aliases)) for concept in concepts),
        key=lambda pair: pair[1],
        reverse=True,
    )
    if scored and scored[0][1] >= 0.34:
        return [scored[0][0].concept_id]
    if requested_ids:
        return [requested_ids[0]]
    return []
```

Sau khi gắn từng câu, chạy **bước cân bằng coverage**:

- Với mỗi concept được yêu cầu mà chưa có câu nào, lấy câu có điểm cao nhất (dù dưới ngưỡng) và gán concept đó.
- Không gán một câu cho quá 2 concept.
- Nếu vẫn không đủ, giữ nguyên `[]` và ghi log `concept_unassigned`.

**4. Mở rộng prompt hỗ trợ danh sách concept**

- `backend/prompts.py`:
  - Thêm tham số `concepts: Sequence[str] | None`.
  - Sinh mục "Khái niệm cần bao phủ" trong user prompt.
  - Yêu cầu mỗi câu tập trung vào một khái niệm trong danh sách; không bịa khái niệm ngoài context.
  - Tăng `PROMPT_VERSION` lên `mcq-v1.2`.
- `backend/generation.py`:
  - Thêm `concepts` vào `generate_validated_questions` và `build_mcq_prompt`.
  - Giữ `concept` đơn lẻ để backward-compatible.
- `backend/app.py` route generate:
  - Nếu `payload.concept_ids` có giá trị, resolve tên từ `ConceptCatalog` và truyền vào prompt.
  - Nếu rỗng và course đã có concept, tự chọn tối đa `min(count, 8)` concept theo thứ tự importance/round-robin.
  - Sau quality gate, gọi `assign_concept_ids` cho từng câu trước `add_many`.
  - Ghi `generator_model`, `prompt_version` như hiện tại.

**5. Endpoint quản lý concept**

| Method | Endpoint | Mô tả |
|---|---|---|
| GET | `/api/courses/{course_id}/concepts` | Danh sách concept + importance |
| POST | `/api/courses/{course_id}/concepts/extract` | Trích xuất lại từ toàn bộ chunk của course |
| PATCH | `/api/concepts/{concept_id}` | Đổi tên/alias/thêm thủ công |

Response mẫu:

```json
{
  "data": [
    {
      "concept_id": "concept_2f8c1a9b7d4e",
      "course_id": "course_ab12cd34ef56",
      "name": "cây nhị phân tìm kiếm",
      "aliases": ["BST", "binary search tree"],
      "importance": 1.0
    }
  ]
}
```

**6. Tích hợp lúc upload**

Trong `upload_document`, sau `services.index_document(...)`:

```python
chunks = await run_in_threadpool(...)
services.concepts.extract(course_id, chunks)
```

Nếu extraction lỗi, **không** làm hỏng upload: log warning, trả document bình thường, cho phép gọi lại endpoint extract.

#### File thay đổi

- Mới: `backend/concepts.py`
- Sửa: `backend/app.py`, `backend/prompts.py`, `backend/generation.py`, `backend/schemas.py` (nếu cần response model), `backend/catalog.py` (nếu gắn concept count), `frontend/src/lib/api.ts`, `frontend/src/lib/types.ts`
- Test: `tests/test_concepts.py`, `tests/test_generation.py`, `tests/test_app.py`, `tests/test_prompts.py` (nếu có)

#### Test bắt buộc

| Test | Kỳ vọng |
|---|---|
| `test_extract_returns_stable_ids` | Cùng input → cùng `concept_id`, không phụ thuộc thứ tự chunk |
| `test_extract_ignores_stopwords` | "của", "và", "là" không thành concept |
| `test_extract_caps_at_limit` | ≤ 12 concept |
| `test_assign_prefers_correct_option_and_explanation` | Câu nói về "cây nhị phân" được gán đúng concept |
| `test_assign_balances_requested_concepts` | Mỗi concept được yêu cầu có ít nhất 1 câu nếu pool đủ |
| `test_generate_prompt_contains_concepts` | Prompt v1.2 chứa danh sách concept, không chứa concept ngoài context |
| `test_generate_persists_concept_ids` | Response API có `concept_ids` khác rỗng |
| `test_diagnostic_topics_distinct` | Pool 8 câu, 4 concept → profile có ≥ 4 topic |

#### Definition of Done

- [x] Upload một tài liệu thật tạo ra 5–12 concept (3 PDF Mạng nâng cao: 12 concept/tài liệu).
- [x] Sinh 8 câu với `concept_ids=[]` cho ra ≥ 4 concept khác nhau (10 câu → 9 accepted, 8 concept).
- [x] Diagnostic trên pool đó có ≥ 4 topic trong profile (8 câu → 8 topic, tên concept đọc được).
- [x] `PROMPT_VERSION` đã tăng; test snapshot prompt cập nhật.
- [x] Không làm hỏng 258 test cũ (284 passed).
- [x] `docs/API_CONTRACT.md` có 3 endpoint concept.

**Ước lượng:** 2–3 ngày (SV1), 1 ngày test/tích hợp (SV3).

---

### WS-2 — Persistence tối giản bằng SQLite (P1)

#### Mục tiêu

Không mất course/document/question/diagnostic/profile khi restart backend, mà **không đổi API** và **không rewrite** service.

#### Hiện trạng

- `CourseCatalog`: dict trong bộ nhớ.
- `InMemoryQuestionBank`: dict trong bộ nhớ.
- `LearningService`: `_sessions`, `_profiles` trong bộ nhớ.
- Chroma đã persist chunk/embedding, nhưng metadata course/document thì không.

#### Thiết kế

**1. Interface store**

```python
class CourseStore(Protocol):
    def save_course(self, course: Course) -> None: ...
    def list_courses(self) -> list[Course]: ...
    def save_document(self, record: DocumentRecord) -> None: ...
    def list_documents(self, course_id: str) -> list[DocumentRecord]: ...

class QuestionStore(Protocol):
    def upsert(self, question: TargetMCQuestion) -> None: ...
    def list(self, course_id: str, status: QuestionStatus | None = None) -> list[TargetMCQuestion]: ...
    def get(self, question_id: str) -> TargetMCQuestion | None: ...

class LearningStore(Protocol):
    def load_session(self, session_id: str) -> dict | None: ...
    def save_session(self, session_id: str, state: dict) -> None: ...
    def load_profile(self, course_id: str, learner_id: str) -> dict | None: ...
    def save_profile(self, course_id: str, learner_id: str, state: dict) -> None: ...
    def reset_profile(self, course_id: str, learner_id: str) -> None: ...
```

- `InMemory*Store` giữ nguyên hành vi cũ, dùng cho test.
- `Sqlite*Store` triển khai bằng `sqlite3` stdlib, **không thêm dependency**.
- `AppServices` nhận `storage` (mặc định memory); route không biết store nào.

**2. Sáu bảng SQLite**

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS courses (
    course_id   TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    doc_id      TEXT PRIMARY KEY,
    course_id   TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    file_name   TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    page_count  INTEGER NOT NULL,
    chunk_count INTEGER NOT NULL,
    created_at  TEXT NOT NULL,
    UNIQUE (course_id, sha256)
);

CREATE TABLE IF NOT EXISTS questions (
    question_id  TEXT PRIMARY KEY,
    course_id    TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    status       TEXT NOT NULL,
    payload_json TEXT NOT NULL,          -- toàn bộ TargetMCQuestion
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_questions_course_status
    ON questions(course_id, status);

CREATE TABLE IF NOT EXISTS concepts (
    concept_id   TEXT PRIMARY KEY,
    course_id    TEXT NOT NULL REFERENCES courses(course_id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    importance   REAL NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    UNIQUE (course_id, name)
);

CREATE TABLE IF NOT EXISTS diagnostic_sessions (
    session_id   TEXT PRIMARY KEY,
    course_id    TEXT NOT NULL,
    learner_id   TEXT NOT NULL,
    status       TEXT NOT NULL,
    state_json   TEXT NOT NULL,          -- pool_ids, served, answers, ability, ...
    started_at   TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_course_learner
    ON diagnostic_sessions(course_id, learner_id);

CREATE TABLE IF NOT EXISTS learner_state (
    course_id  TEXT NOT NULL,
    learner_id TEXT NOT NULL,
    state_json TEXT NOT NULL,            -- ability, counters, topics
    updated_at TEXT,
    PRIMARY KEY (course_id, learner_id)
);
```

> **Vì sao `payload_json` thay vì bảng options chuẩn hóa:** schema câu hỏi còn đang tiến hóa (concept_ids, distractor_rationales, prompt_version). Lưu JSON giữ nguyên hợp đồng Pydantic, tránh migration mỗi lần thêm field. Khi cần query theo concept, thêm bảng `question_concepts(question_id, concept_id)` sau — chưa cần bây giờ.

**3. Cách nối vào service**

- `LearningService.__init__(..., store: LearningStore | None = None)`.
- `start_diagnostic`: sau khi tạo session, `store.save_session(...)`, `store.save_profile(...)`.
- `answer`: trong cùng một transaction logic (SQLite `BEGIN IMMEDIATE`), cập nhật session + profile. Nếu lỗi, rollback cả hai.
- `get_session`: nếu không có trong cache, thử `store.load_session()` rồi dựng `_SessionState`.
- `profile`: lazy-load profile từ store nếu cache miss.
- `reset_profile`: xóa learner_state + các session của learner (phục vụ test/demo).

**4. Cấu hình**

```env
# backend/.env.example
QUIZFORGE_STORAGE=sqlite          # memory | sqlite
QUIZFORGE_DB_PATH=./data/quizforge.db
```

- Test mặc định `QUIZFORGE_STORAGE=memory` để không tạo file.
- Dev/demo dùng SQLite. Thư mục `data/` nằm trong `.gitignore`.
- `PRAGMA user_version` để quản lý migration; migration đầu tiên là schema trên.

**5. Rủi ro cần xử lý**

- SQLite chỉ cho một writer; dùng `threading.RLock` quanh ghi + WAL. Chấp nhận được với một process uvicorn.
- Nếu chạy nhiều worker, SQLite vẫn ổn với WAL nhưng có thể `database is locked`; ghi rõ "single worker" trong README.
- Không lưu parsed text/embedding vào SQLite; Chroma vẫn là nguồn chunk.
- Không cố migrate dữ liệu in-memory cũ (không có gì để migrate).

#### File thay đổi

- Mới: `backend/storage.py` (Protocol + in-memory), `backend/sqlite_storage.py` (hoặc gộp), `tests/test_storage.py`
- Sửa: `backend/catalog.py`, `backend/question_bank.py`, `backend/learning.py`, `backend/app.py`, `backend/.env.example`, `README.md`
- Test: `tests/test_persistence.py`

#### Test bắt buộc

| Test | Kỳ vọng |
|---|---|
| `test_sqlite_roundtrip_course_question` | Tạo course + question, tạo app mới cùng DB, dữ liệu còn |
| `test_sqlite_diagnostic_resume` | Tạo session, answer 3 câu, restart, GET session vẫn đúng câu tiếp theo |
| `test_sqlite_profile_after_restart` | Profile mastery/topics giữ nguyên |
| `test_answer_transaction_rollback` | Giả lập lỗi ghi profile → session không tăng answered |
| `test_memory_store_still_default` | Test cũ không cần DB vẫn pass |
| `test_duplicate_document_unique` | UNIQUE(course_id, sha256) hoạt động |

#### Definition of Done

- [ ] Restart backend, course/question/profile vẫn còn khi `QUIZFORGE_STORAGE=sqlite`.
- [ ] Không có file DB nào bị commit (`data/` trong `.gitignore`).
- [ ] 258 test cũ + test mới pass.
- [ ] `docs/ARCHITECTURE.md` mô tả hai backend storage.
- [ ] README ghi rõ single-worker.

**Ước lượng:** 4–5 ngày (SV1 + SV2 review).

---

### WS-3 — Nâng cấp thuật toán thích ứng (P1)

#### Mục tiêu

Làm rõ ZPD, giảm lặp câu, thêm tín hiệu tin cậy, nhưng **không đổi mặc định 8 câu** trước khi có simulation.

#### Hiện trạng

- Chọn câu: topic ít trả lời nhất trước, sau đó difficulty gần ability nhất (`_select_next`).
- Ability: `ability + 0.25 * (observed - expected)`, clamp 0.05–0.95.
- Expected: logistic `1 / (1 + exp(-4*(ability - center)))`, center easy/medium/hard = 0.25/0.50/0.75.
- Không có exposure control; cùng một câu có thể xuất hiện ở nhiều session.
- Không có confidence/response time.

#### Thiết kế

**1. ZPD tường minh (p = 0.70)**

Giữ topic coverage là tiêu chí đầu tiên. Trong nhóm câu cùng topic ít trả lời nhất, sắp xếp theo:

```python
p = _expected_correct(session.ability, item.question.difficulty)
key = (
    abs(p - 0.70),          # ưu tiên câu có xác suất đúng gần 70%
    exposure_count[item.id],
    _DIFFICULTY_ORDER[item.question.difficulty],
    item.question.created_at,
    item.question.id,
)
```

- Với 3 mức difficulty, p=0.70 thường rơi vào medium. Điều này tốt: không nhảy sang hard khi ability trung bình.
- Ghi công thức vào docstring + `docs/ARCHITECTURE.md`. Không dùng con số `b* = theta - 0.405` của issue vì slope khác.
- Nếu muốn ZPD mịn hơn, cần difficulty là số thực (`b`) thay vì enum; để P2.

**2. Exposure control**

- `LearningService` giữ `_exposure: dict[str, Counter[str]]` theo course.
- Khi chọn câu, ưu tiên câu chưa/ít xuất hiện.
- Nếu pool còn < 4 câu chưa dùng, cho phép dùng lại câu ít xuất hiện nhất; không bao giờ lặp trong cùng session (đã có `served`).
- Không cần schema mới; nếu WS-2 đã làm, có thể thêm cột `times_served` vào `questions` sau.

**3. Tín hiệu confidence và thời gian**

Mở rộng request (backward-compatible):

```python
class AnswerDiagnosticRequest(BaseModel):
    question_id: str
    selected_option_id: Optional[OptionId] = None
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    time_spent_seconds: Optional[float] = Field(default=None, ge=0, le=600)
```

- Lưu vào `_SessionState` (và `state_json` nếu WS-2 xong).
- **Chưa dùng để đổi mastery** trong đợt này. Chỉ hiển thị/ghi log để sau này hiệu chỉnh.
- Lý do: chưa có dữ liệu hiệu chuẩn; dùng confidence để nhân điểm sẽ tạo công thức không kiểm chứng được.

**4. Stopping rule (tùy chọn, sau simulation)**

- Hiện tại `total_planned` cố định 8. Giữ nguyên cho demo.
- Đề xuất thử nghiệm: sau tối thiểu 4 câu, tính `SE ≈ 1 / sqrt(sum(p*(1-p)))`; dừng khi `SE <= 0.20` và đã phủ ≥ 3 topic.
- Chỉ bật khi `StartDiagnosticRequest.adaptive_length=True` (field mới, mặc định false).
- Nếu bật, `DiagnosticProgress.total_planned` có thể giảm; frontend phải đọc lại progress sau mỗi answer (đã làm).
- Khi tắt, hành vi giống hệt hiện tại.

**5. Không đổi các công thức sau nếu chưa có số liệu**

- `_MASTERY_OLD_WEIGHT = 0.7`, `_MASTERY_NEW_WEIGHT = 0.3`.
- `_ABILITY_LEARNING_RATE = 0.25`.
- Ngưỡng level 0.45/0.65/0.80.
- Ngưỡng recommendation 0.60/0.70.

Mọi thay đổi phải được chứng minh bằng WS-5 (MAE, level accuracy) và ghi trong PR.

#### File thay đổi

- Sửa: `backend/learning.py`, `backend/app.py`, `frontend/src/lib/types.ts`, `frontend/src/lib/api.ts`, `frontend/src/components/DiagnosticView.tsx`
- Test: `tests/test_learning.py`, `tests/test_app.py`

#### Test bắt buộc

| Test | Kỳ vọng |
|---|---|
| `test_selection_prefers_p70_within_topic` | Với ability 0.5, câu medium được chọn trước easy/hard |
| `test_selection_respects_topic_coverage` | Topic ít trả lời vẫn được ưu tiên dù p khác 0.7 |
| `test_no_repeat_within_session` | Không lặp câu |
| `test_exposure_prefers_unused` | Câu ít dùng được chọn trước |
| `test_confidence_optional_backward_compatible` | Request cũ không có confidence vẫn chạy |
| `test_adaptive_length_off_by_default` | `total_planned` vẫn 8 |

#### Definition of Done

- [ ] Không đổi kết quả diagnostic mặc định trên cùng bộ câu/chuỗi đáp án (snapshot test).
- [ ] Có test exposure + ZPD.
- [ ] UI hiển thị/ghi nhận confidence nếu được gửi (có thể ẩn sau flag).
- [ ] Simulation ở WS-5 chứng minh không giảm level accuracy.

**Ước lượng:** 2–3 ngày (SV2).

---

### WS-4 — Vòng luyện tập và chất lượng profile (P1)

#### Mục tiêu

Nối practice attempt từ frontend vào backend để mastery cập nhật sau mỗi lần luyện, không chỉ sau diagnostic.

#### Hiện trạng

- `AttemptRecord` và `ConceptMastery` có trong `backend/schemas.py` nhưng **không có route nào dùng**.
- Frontend lưu `LocalAttemptRecord` vào `localStorage` (`frontend/src/lib/telemetry.ts`).
- `MasteryAndHistoryViews` hiển thị lịch sử local; profile backend chỉ cập nhật từ diagnostic.
- Recommendation trả `question_ids` nhưng chưa có CTA "luyện ngay" rõ ràng.

#### Thiết kế

**1. Endpoint attempt**

```http
POST /api/courses/{course_id}/attempts
Content-Type: application/json

{
  "learner_id": "local-learner",
  "question_id": "q_...",
  "selected_option_id": "B",
  "is_correct": false,
  "difficulty": "medium",
  "bloom_level": "understand",
  "time_spent_seconds": 42.5,
  "confidence": 0.4,
  "dont_know": false,
  "client_attempt_id": "uuid-..."
}
```

- `client_attempt_id` thêm vào `AttemptRecord` (optional, unique theo learner) để chống nộp trùng khi frontend retry.
- Server lấy `concept_ids` từ question trong bank (không tin client).
- Nếu question không tồn tại → 404 `QUESTION_NOT_FOUND`.
- Nếu sai `is_correct` so với đáp án → 422 `ATTEMPT_INCONSISTENT`.
- Cập nhật topic mastery theo cùng công thức EMA; tăng `answered`, `correct`, `sessions` không đổi.
- Trả về `LearnerProfile` mới để frontend cập nhật ngay.

> **Vì sao không tin `is_correct` từ client:** đó là dữ liệu học tập, có thể bị sửa. Server luôn so với `correct_option_id`. `dont_know=True` tính sai.

**2. Đồng bộ localStorage**

- Khi mở app, frontend đọc `localStorage`, lọc các attempt chưa có `syncedAt`, gửi lần lượt (hoặc batch) lên backend.
- Thành công → đánh dấu `syncedAt`; thất bại → giữ lại, thử lại lần sau.
- Không chặn UI nếu backend lỗi.
- Có nút "Xóa lịch sử local" trong phần cài đặt/ẩn.

**3. Mastery và độ tin cậy**

- Giữ EMA cho mặc định.
- Thêm vào `TopicMastery` (optional):
  - `confidence_low`, `confidence_high` ( khoảng tin cậy Beta-Binomial )
  - hoặc `mastery_se` để UI hiển thị "±".
- Công thức Beta-Binomial đề xuất (chỉ để tham khảo/experiment):
  `(correct + 2*0.5) / (attempts + 2)`.
- Không đổi mặc định trước khi WS-5 đo. Nếu đổi, phải có migration và so sánh snapshot.

**4. Recommendation CTA**

- `Recommendation.question_ids` đã có; frontend dùng để mở quiz với đúng câu.
- Thêm nút "Luyện chủ đề yếu" ở `MasteryAndHistoryViews`.
- Nếu `question_ids` rỗng → disable nút + tooltip "Chưa đủ câu hỏi trong chủ đề này".

#### File thay đổi

- Sửa: `backend/app.py`, `backend/schemas.py`, `backend/learning.py`, `frontend/src/lib/api.ts`, `frontend/src/lib/types.ts`, `frontend/src/lib/telemetry.ts`, `frontend/src/app/page.tsx`, `frontend/src/components/MasteryAndHistoryViews.tsx`
- Test: `tests/test_attempts.py`, `tests/test_learning.py`, frontend test cho sync (nếu kịp)

#### Test bắt buộc

| Test | Kỳ vọng |
|---|---|
| `test_attempt_updates_topic_mastery` | 1 đúng sau 1 sai → mastery tăng đúng EMA |
| `test_attempt_rejects_wrong_is_correct` | 422 |
| `test_attempt_idempotent_by_client_id` | Gửi 2 lần cùng client_attempt_id → chỉ cộng 1 |
| `test_attempt_unknown_question` | 404 |
| `test_profile_reflects_attempts` | GET profile thấy attempts tăng |
| `test_dont_know_counts_wrong` | mastery giảm, selected_option_id null |

#### Definition of Done

- [ ] Làm quiz luyện → profile backend tăng attempts ngay.
- [ ] Reload trang → attempt local được sync, không nhân đôi.
- [ ] Recommendation có CTA hoạt động.
- [ ] `docs/API_CONTRACT.md` có endpoint attempts.

**Ước lượng:** 3 ngày (SV2 + SV3).

---

### WS-5 — Mô phỏng học sinh và kế hoạch đánh giá (P1, issue #17)

#### Mục tiêu

Chứng minh bằng số liệu rằng diagnostic hội tụ và chọn đúng chủ đề yếu; tạo tài liệu evaluation cho báo cáo.

#### Thiết kế `scripts/simulate_learners.py`

**1. Đầu vào**

```text
--learners 100
--questions-per-topic 5
--topics 6
--seed 42
--min-questions 4
--max-questions 12
--out docs/evaluation
--format both          # json + markdown
```

**2. Sinh dữ liệu giả lập**

- Mỗi learner có `true_ability ~ Normal(0.5, 0.18)` clamp 0.05–0.95.
- Mỗi topic có độ khó nền `topic_b ~ Normal(0, 0.15)`.
- Mỗi câu có difficulty enum easy/medium/hard và `b_center` 0.25/0.50/0.75.
- Xác suất đúng:

```python
p = 1 / (1 + exp(-4 * (true_ability - b_center - topic_b)))
```

- Thêm slip/guess:
  - `slip = 0.05` (biết nhưng trả lời sai)
  - `guess = 0.20` (không biết nhưng đúng)
  - `p_observed = p * (1 - slip) + (1 - p) * guess`
- Sinh câu hỏi tổng hợp với `concept_ids` thật (mỗi topic một concept), để exercise đúng `_topic_for`.

**3. Chạy**

- Ưu tiên gọi `LearningService` trực tiếp (không cần HTTP, không cần LLM).
- Mỗi learner: `start_diagnostic` → lặp `answer` với đáp án theo `p_observed` → lấy `profile`.
- Ghi lại: ability ước lượng, level, topics, recommendation, số câu, thời gian.

**4. Metric**

| Metric | Công thức | Ngưỡng kỳ vọng |
|---|---|---|
| Ability MAE | mean(abs(est - true)) | < 0.12 |
| Level accuracy | % learner đúng band | > 0.75 |
| Topic coverage | #topic có ít nhất 1 câu / min(8, #topic) | > 0.80 |
| Weakest-topic hit | % learner recommendation đúng topic yếu nhất | > 0.60 |
| Exposure max share | câu được dùng nhiều nhất / tổng lượt phục vụ | < 0.25 |
| Avg questions | trung bình số câu | 4–12 |
| Completion | % session hoàn thành | 100% |

**5. Output**

- `docs/evaluation/simulation_<seed>.json` (machine-readable).
- `docs/evaluation/simulation_report.md` (bảng + nhận xét).
- Console summary:

```text
[simulate] learners=100 seed=42
ability_mae=0.081  level_acc=0.91  coverage=0.87
weakest_hit=0.72  exposure_max=0.19  avg_questions=8.0
```

**6. Test CI**

- `tests/test_simulation.py`: 20 learner, seed cố định, chạy < 5s.
- Assert:
  - `ability_mae < 0.15`
  - `level_acc > 0.70`
  - `coverage > 0.80`
  - không có exception.
- Không chạy 1000 learner trong CI.

#### `docs/EVALUATION_PLAN.md`

Nội dung tối thiểu:

1. Câu hỏi nghiên cứu: diagnostic 8 câu có phân biệt được mức năng lực không?
2. Đối tượng: 3–5 sinh viên cùng học phần, đồng ý tham gia.
3. Quy trình:
   - Pre-test 10 câu chuẩn (giảng viên cung cấp).
   - Làm diagnostic 8 câu.
   - So sánh level/weakest topic với pre-test.
   - Post-test sau 1 tuần luyện tập.
4. Metric: thời gian, điểm pre/post, mức hài lòng 1–5, ghi chú lỗi.
5. Bảo mật: ẩn danh `learner_id`, không lưu tên/email.
6. Hạn chế: mẫu nhỏ, không ngẫu nhiên, không đủ để kết luận thống kê.

#### Definition of Done

- [ ] `python scripts/simulate_learners.py --learners 100 --seed 42` chạy một lệnh.
- [ ] Báo cáo có bảng metric + nhận xét.
- [ ] Test simulation chạy trong CI.
- [ ] `docs/EVALUATION_PLAN.md` hoàn chỉnh.
- [ ] Issue #17 đóng với link commit.

**Ước lượng:** 2 ngày (SV3), 1 ngày review (SV2).

---

### WS-6 — Tài liệu, demo và bằng chứng (P0, issue #9/#10)

#### Mục tiêu

Người ngoài clone repo có thể chạy trong 15 phút; giảng viên thấy bằng chứng rõ ràng; không còn link hỏng.

#### Việc cụ thể

**1. Sửa README**

- Sửa/xóa link tới `CLAUDE_PROJECT_CONTEXT.md`, `BAO_CAO_PHAN_CONG_NHIEM_VU.md`.
- Thêm:
  - Yêu cầu Python 3.12, Node 20.9+, Ollama/Gemini.
  - Cài đặt backend/frontend từng bước.
  - Cấu hình `.env` (copy từ `.env.example`).
  - Lệnh chạy test.
  - Ảnh chụp 3 màn hình: upload, sinh câu hỏi + citation, bản đồ năng lực.
  - GIF demo 20–30 giây (nếu kịp).
  - Bảng "Tái sử dụng từ QuestGen/Dify" vs "Tự xây dựng".
  - Known limitations (copy từ mục 1.5).
- Không commit `node_modules`, `.next`, `data/`, `.env`.

**2. `docs/TEST_PLAN.md`**

- Bảng test matrix: unit / contract / integration / manual.
- Kết quả 258 backend + 5 frontend.
- Các ca thủ công:
  - File sai định dạng (`.exe`) → 422 `UNSUPPORTED_FILE_TYPE`.
  - File rỗng → 422 `EMPTY_DOCUMENT`.
  - File quá 20MB → 413 `FILE_TOO_LARGE`.
  - PDF scan không text → 422 `EMPTY_DOCUMENT` (cùng handler với file rỗng).
  - Gemini timeout → 503/retry, UI báo lỗi thân thiện.
  - Click liên tục nút Generate → chỉ một request, nút disable.
  - Upload trùng SHA → 409 `DUPLICATE_DOCUMENT`.
  - Diagnostic pool < 4 → 409 `DIAGNOSTIC_NOT_READY`, UI gợi ý sinh thêm câu.
- Cách chạy lại từng ca.

**3. `docs/DEMO_SCRIPT.md`**

Kịch bản 5 phút:

1. Tạo môn "Cấu trúc dữ liệu".
2. Upload 1 PDF nhỏ.
3. Search thử "cây nhị phân".
4. Generate 8 câu, chỉ vào citation + quality gate.
5. Accept 6 câu, reject 2 câu.
6. Làm diagnostic 8 câu.
7. Chỉ vào bản đồ năng lực + recommendation.
8. Nói rõ giới hạn (in-memory, ước lượng).

Phương án dự phòng khi Gemini lỗi:

- Dùng sẵn fixture câu hỏi trong `tests/fixtures/` hoặc seed script.
- Không demo generate trực tiếp nếu quota thấp; dùng video đã quay.

**4. Ảnh/video**

- Thư mục `docs/demo/`:
  - `01-upload.png`
  - `02-generate-citation.png`
  - `03-diagnostic.png`
  - `04-mastery.png`
  - `demo.gif` (tùy chọn)
- Chụp bằng cửa sổ 1440×900, không lộ API key/email.
- Nén < 2MB mỗi ảnh.

**5. Ghi quyết định**

Thêm `docs/meeting-notes/2026-12-04-adaptive-e2e.md`:

- Chốt fallback retrieval khi query không khớp.
- Chốt profile backend là nguồn sự thật cho bản đồ năng lực.
- Chốt không rewrite theo issue #14–#16.
- Chốt branch `fix/adaptive-e2e-robustness` merge sau khi review.

**6. Cập nhật tài liệu cũ**

- `IMPLEMENTATION_PLAN.md`: thêm banner "Tài liệu lịch sử — xem `IMPLEMENTATION_PLAN_V2.md`".
- `docs/API_CONTRACT.md`: bổ sung diagnostic/profile/concept/attempt.
- `docs/ARCHITECTURE.md`: thêm sơ đồ storage + luồng adaptive.

#### Definition of Done

- [ ] README không còn link 404.
- [ ] Có ít nhất 3 ảnh demo trong repo.
- [ ] `TEST_PLAN.md` và `EVALUATION_PLAN.md` tồn tại.
- [ ] Demo chạy được từ clone sạch theo README.
- [ ] Issue #9/#10 có comment evidence.

**Ước lượng:** 2 ngày (SV3), hỗ trợ ảnh từ cả nhóm.

---

### WS-7 — Frontend hardening (P2)

#### Mục tiêu

Không mất bài đang làm khi reload; lỗi rõ ràng; thao tác không tạo request trùng.

#### Việc cụ thể

1. **Resume diagnostic**
   - Lưu `session_id` vào `localStorage` khi bắt đầu.
   - Khi mount, nếu có session và status `in_progress`, gọi `GET /api/diagnostics/{id}` và khôi phục.
   - Nếu 404 (backend restart), xóa key và hiện CTA làm lại.
2. **Chống double-click**
   - Disable nút khi `loading` (đã có ở một số chỗ; rà soát toàn bộ).
   - Dùng một `AbortController` cho request generate; hủy request cũ nếu bấm lại.
3. **Error UX**
   - Map mã lỗi:
     - `NO_CONTEXT` → "Tài liệu chưa có nội dung phù hợp. Thử tải thêm tài liệu."
     - `DIAGNOSTIC_NOT_READY` → "Cần ít nhất 4 câu hỏi đã duyệt. Sinh thêm câu."
     - `SERVICE_UNAVAILABLE` → "Chưa cấu hình model/embedding. Kiểm tra `.env`."
     - `DUPLICATE_DOCUMENT` → "Tài liệu này đã được tải lên."
   - Không hiển thị stack trace/raw JSON.
4. **Mastery map**
   - Đã đọc profile backend; thêm trạng thái `assessed=false` rõ ràng ("Chưa có dữ liệu — làm bài kiểm tra").
   - Nếu `topics` rỗng, không vẽ biểu đồ 0%.
5. **Accessibility**
   - `aria-live="polite"` cho feedback đúng/sai.
   - Focus vào câu hỏi mới sau khi trả lời.
   - Phím A/B/C/D chọn đáp án (nếu không xung đột).
6. **Practice CTA**
   - Dùng `recommendation.question_ids`.

#### Test

- Thêm test cho hàm map lỗi (nếu tách được).
- Manual: reload giữa diagnostic; bấm Generate 5 lần liên tiếp; tắt backend giữa chừng.

**Ước lượng:** 2 ngày (SV3).

---

### WS-8 — Observability và vận hành (P2)

#### Mục tiêu

Khi demo lỗi, biết lỗi ở đâu trong < 1 phút.

#### Việc cụ thể

1. **Request ID**
   - Middleware sinh `request_id` (uuid4 ngắn), trả header `X-Request-ID`.
   - Log dòng: `request_id method path status duration_ms`.
   - Không log nội dung tài liệu, API key, đáp án.
2. **Health mở rộng**

```json
{
  "status": "ok",
  "prompt_version": "mcq-v1.2",
  "question_count": 24,
  "storage": "sqlite",
  "llm_configured": true,
  "embedding_model": "embeddinggemma"
}
```

3. **Metrics in-process (tùy chọn)**

- `diagnostics_started`, `diagnostics_completed`, `generation_refused`, `retrieval_fallback_used`.
- Endpoint `GET /api/metrics` (chỉ dev) hoặc log khi shutdown.
- Không cần Prometheus cho đồ án.

4. **Log mức WARNING/ERROR**

- `retrieval_fallback_used` khi query không khớp.
- `concept_unassigned` khi tagging thất bại.
- `llm_retry` kèm attempt number, không kèm key.

**Ước lượng:** 1–2 ngày (SV3/SV2).

---

## 5. Thay đổi API contract

### 5.1. Nguyên tắc

- Endpoint cũ giữ nguyên path/method.
- Chỉ thêm field optional vào request/response.
- Error format giữ nguyên `{"error": {"code", "message", "details"}}`.

### 5.2. Endpoint mới

| Method | Endpoint | Request | Response |
|---|---|---|---|
| GET | `/api/courses/{course_id}/concepts` | — | `{data: Concept[]}` |
| POST | `/api/courses/{course_id}/concepts/extract` | `{force?: bool}` | `{data: Concept[], extracted: int}` |
| PATCH | `/api/concepts/{concept_id}` | `{name?, aliases?}` | `{data: Concept}` |
| POST | `/api/courses/{course_id}/attempts` | `AttemptRecord` | `{data: LearnerProfile, attempt_id}` |

### 5.3. Field mới (optional)

| Schema | Field | Kiểu | Mặc định |
|---|---|---|---|
| `AnswerDiagnosticRequest` | `confidence` | `float 0..1` | `null` |
| `AnswerDiagnosticRequest` | `time_spent_seconds` | `float 0..600` | `null` |
| `AttemptRecord` | `client_attempt_id` | `string` | `null` |
| `DiagnosticSession` | `stop_reason` | `"completed" \| "max_questions" \| "se_threshold"` | `null` |
| `LearnerProfile` | `mastery_method` | `"ema_v1"` | `"ema_v1"` |

### 5.4. Hành vi thay đổi có kiểm soát

- `POST /questions/generate`:
  - Nếu `concept_ids` rỗng và course có concept → tự chọn concept, prompt v1.2.
  - Nếu `concept_ids` có giá trị → dùng đúng danh sách, gắn `concept_ids` vào câu trả về.
  - Không đổi response shape.
- `GET /profile`:
  - `topics` có thể nhiều hơn trước (do concept thật).
  - `overall_mastery` vẫn là trung bình các topic đã đánh giá.
- `POST /diagnostics`:
  - Vẫn yêu cầu ≥ 4 câu không bị reject.
  - Nếu pool toàn rejected → 409 `DIAGNOSTIC_NOT_READY`.

### 5.5. Ví dụ diagnostic

**Tạo session:**

```http
POST /api/courses/course_ab12/diagnostics
{
  "learner_id": "local-learner",
  "question_count": 8
}
```

```json
{
  "data": {
    "session_id": "diag_9f3c2a1b7d4e6f80",
    "status": "in_progress",
    "question": {
      "id": "q_...",
      "difficulty": "medium",
      "bloom_level": "understand",
      "question": "...",
      "options": [{"id": "A", "text": "..."}],
      "concept_ids": ["concept_2f8c1a9b7d4e"]
    },
    "feedback": null,
    "progress": {"answered": 0, "total_planned": 8, "min_questions": 4},
    "result": null
  }
}
```

**Trả lời:**

```http
POST /api/diagnostics/diag_9f3c2a1b7d4e6f80/answers
{
  "question_id": "q_...",
  "selected_option_id": "B",
  "confidence": 0.6,
  "time_spent_seconds": 38.2
}
```

Response có `feedback` (đáp án + giải thích + topic) và câu tiếp theo; khi xong có `result`.

---

## 6. Data model chi tiết

### 6.1. `TargetMCQuestion` (đã có)

Các field quan trọng cho adaptive:

| Field | Dùng ở đâu |
|---|---|
| `id` | session served, answer |
| `course_id` | scope |
| `difficulty` | chọn câu, expected probability |
| `bloom_level` | fallback topic |
| `concept_ids` | topic thật, mastery |
| `status` | loại rejected khỏi pool |
| `correct_option_id` | chấm điểm server-side |
| `explanation` | feedback |
| `source_refs` | citation |
| `prompt_version` | truy vết |

### 6.2. `ConceptRecord` (mới)

| Field | Kiểu | Ghi chú |
|---|---|---|
| `concept_id` | str | deterministic |
| `course_id` | str | |
| `name` | str | hiển thị |
| `aliases` | tuple[str] | tagger |
| `importance` | float | xếp hạng |
| `source_doc_ids` | tuple[str] | truy vết |

### 6.3. `_SessionState` persistence

Khi lưu JSON:

```json
{
  "session_id": "diag_...",
  "course_id": "course_...",
  "learner_id": "local-learner",
  "pool_ids": ["q1", "q2", "..."],
  "total_planned": 8,
  "min_questions": 4,
  "ability": 0.52,
  "answered": 3,
  "correct": 2,
  "served": ["q1", "q2", "q3"],
  "current_id": "q4",
  "topic_answers": {"concept:a": 1, "concept:b": 2},
  "feedback": null,
  "result": null,
  "started_at": "...",
  "completed_at": null
}
```

Khi load, map `pool_ids` → question từ `QuestionStore`; nếu câu đã bị xóa/reject, đánh dấu session lỗi và trả 409 `DIAGNOSTIC_STALE`.

### 6.4. `_ProfileState` persistence

```json
{
  "learner_id": "local-learner",
  "course_id": "course_...",
  "ability": 0.61,
  "answered": 8,
  "correct": 5,
  "sessions": 1,
  "topics": {
    "concept:...": {
      "name": "Cây nhị phân",
      "attempts": 3,
      "correct": 1,
      "mastery": 0.382,
      "last_practiced_at": "..."
    }
  },
  "updated_at": "..."
}
```

### 6.5. Ràng buộc

- `questions.status` ∈ `draft|accepted|rejected`.
- `diagnostic_sessions.status` ∈ `in_progress|completed`.
- `learner_state` PK `(course_id, learner_id)`.
- `documents` UNIQUE `(course_id, sha256)`.
- `concepts` UNIQUE `(course_id, name)`.

---

## 7. Kế hoạch kiểm thử

### 7.1. Test matrix

| Lớp | File hiện có | Mục tiêu | Khi nào chạy |
|---|---|---|---|
| Unit schema | `test_schemas.py`, `test_contract.py` | Pydantic, enum, validation | Mỗi PR |
| Ingestion | `test_documents.py`, `test_ingestion.py` | Parse/chunk/index | Mỗi PR |
| Retrieval | `test_retrieval.py`, `test_vector_store.py` | Hybrid, fallback, course scope | Mỗi PR |
| Generation | `test_generation.py`, `test_mcq_parsing.py`, `test_quality_gate.py`, `test_prompt_context.py` | Prompt, parse, quality | Mỗi PR |
| LLM | `test_llm_resilience.py` | Retry/timeout | Mỗi PR |
| API | `test_app.py`, `test_m2_contracts.py` | Route, error code | Mỗi PR |
| Learning | `test_learning.py` | Session, ability, mastery, profile | Mỗi PR |
| Concepts (mới) | `test_concepts.py` | Extract/tag | WS-1 |
| Persistence (mới) | `test_persistence.py` | Restart, transaction | WS-2 |
| Attempts (mới) | `test_attempts.py` | Idempotency, mastery | WS-4 |
| Simulation (mới) | `test_simulation.py` | Hội tụ nhẹ | WS-5 |
| Frontend | `src/lib/__tests__/*.test.ts` | Helper/telemetry | Mỗi PR |

### 7.2. Lệnh chạy

```powershell
# Toàn bộ backend
python -m pytest -q tests

# Một file
python -m pytest -q tests/test_learning.py -v

# Frontend
cd frontend
npm run test
npm run lint
npm run build

# Simulation
python scripts/simulate_learners.py --learners 100 --seed 42

# Kiểm tra secret sơ bộ
git grep -n -E "AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9]{20,}|GEMINI_API_KEY=.+"
```

### 7.3. E2E checklist thủ công

- [ ] Tạo course mới.
- [ ] Upload PDF hợp lệ → 201, `chunk_count > 0`.
- [ ] Upload lại cùng file → 409.
- [ ] Search query có trong tài liệu → có chunk + citation.
- [ ] Search query không có trong tài liệu → fallback vẫn trả chunk (nếu có tài liệu).
- [ ] Generate 8 câu → `questions` có `concept_ids` khác rỗng; `rejected` có lý do nếu có.
- [ ] Accept/reject câu → status đổi.
- [ ] Start diagnostic → câu đầu medium.
- [ ] Trả lời đúng liên tiếp → câu khó dần; sai liên tiếp → câu dễ dần (trong cùng topic).
- [ ] Hoàn thành 8 câu → `result` có `topics`, `weakest_topic`, `recommendation`.
- [ ] Profile → `overall_mastery`, `level`, `confidence` khớp result.
- [ ] Mastery UI hiển thị đúng, không còn 0% khi backend có dữ liệu.
- [ ] Restart backend (nếu WS-2) → dữ liệu còn.
- [ ] Reload giữa diagnostic (nếu WS-7) → tiếp tục đúng câu.

### 7.4. Tiêu chí chất lượng test

- Không có test ngủ/sleep thật; mock HTTP.
- Test deterministic: seed cố định cho simulation.
- Không gọi Gemini trong CI; dùng `FakeLLM`.
- Thời gian toàn bộ backend < 15s (hiện 8.28s).

---

## 8. Definition of Done toàn dự án

Một thay đổi chỉ được coi là xong khi:

1. **Code**
   - [ ] Chạy được trên Python 3.12 / Node 20.9+.
   - [ ] Không thêm dependency nếu stdlib làm được.
   - [ ] Type hint đầy đủ; không `except:` trần.
2. **Test**
   - [ ] Test mới cho hành vi mới.
   - [ ] Không giảm số test pass.
   - [ ] Frontend `npm run test`, `lint`, `build` pass.
3. **API**
   - [ ] Backward-compatible hoặc có ghi chú breaking change.
   - [ ] `docs/API_CONTRACT.md` cập nhật.
4. **Tài liệu**
   - [ ] README/ARCHITECTURE cập nhật nếu setup/thay đổi kiến trúc.
   - [ ] Known limitations ghi rõ.
5. **Bằng chứng**
   - [ ] Commit message tiếng Việt, mô tả lý do + cách test.
   - [ ] PR có ảnh/log nếu thay đổi UI/hành vi.
   - [ ] Issue được comment evidence trước khi đóng.
6. **An toàn**
   - [ ] Không commit `.env`, DB, ảnh chứa API key.
   - [ ] Không log dữ liệu nhạy cảm.

---

## 9. Lộ trình và phân công

### 9.1. Kịch bản A — "Demo an toàn" (1 tuần)

Mục tiêu: có bằng chứng, không rủi ro code.

| Ngày | Việc | Người |
|---|---|---|
| 1 | WS-6: sửa README, test plan, demo script | SV3 |
| 2 | Chụp ảnh, quay GIF, kiểm tra clone sạch | SV3 |
| 3 | Merge `fix/adaptive-e2e-robustness` sau review | SV1/SV2 |
| 4 | Chạy lại toàn bộ test, đóng #7/#8/#9/#10 | Cả nhóm |
| 5 | Dự phòng lỗi demo, tập demo 2 lần | Cả nhóm |

**Kết quả:** repo sạch, tài liệu đầy đủ, demo ổn định. Chưa có concept/simulation.

### 9.2. Kịch bản B — "Chất lượng lõi" (2 tuần)

Mục tiêu: concept thật + simulation, đóng #14 (phần giữ lại) + #17.

| Tuần | Việc | Người |
|---|---|---|
| 1 | WS-1 concept extraction + prompt v1.2 + test | SV1 |
| 1 | WS-5 simulation + evaluation plan | SV3 |
| 2 | Tích hợp concept vào diagnostic, đo lại profile | SV2 |
| 2 | Viết báo cáo simulation, đóng #17 | SV3 |
| 2 | Regression + merge | Cả nhóm |

**Kết quả:** diagnostic có ≥ 4 topic thật, có số liệu hội tụ.

### 9.3. Kịch bản C — "Sản phẩm" (4 tuần)

Mục tiêu: persistence + practice loop + hardening.

| Tuần | Việc | Người |
|---|---|---|
| 1 | WS-1 + WS-5 | SV1/SV3 |
| 2 | WS-2 SQLite + test restart | SV1/SV2 |
| 3 | WS-3 ZPD/exposure + WS-4 attempts | SV2 |
| 4 | WS-7 frontend + WS-8 observability + demo | SV3 |

**Kết quả:** dữ liệu sống qua restart, practice cập nhật mastery, UI chắc chắn.

### 9.4. Phân công theo thế mạnh

| Thành viên | Workstream chính | Hỗ trợ |
|---|---|---|
| SV1 | WS-1 (concept), WS-2 (persistence) | Review retrieval/prompt |
| SV2 | WS-3 (adaptive), WS-4 (attempts) | Review learning tests |
| SV3 | WS-5 (simulation), WS-6 (docs/demo), WS-7/8 | Integration, API client |

---

## 10. Rủi ro và cách giảm thiểu

| Rủi ro | Xác suất | Ảnh hưởng | Giảm thiểu |
|---|---|---|---|
| Concept extraction tiếng Việt kém, ra từ vô nghĩa | Trung bình | Cao | Heuristic + stopword list + cho phép PATCH thủ công; đo bằng mắt trên 2 tài liệu thật; fallback Bloom |
| Prompt v1.2 làm LLM trả JSON hỏng | Trung bình | Cao | Giữ parser hiện tại; test prompt; quality gate loại câu lỗi; có thể tắt concept list bằng flag |
| SQLite `database is locked` | Thấp | Trung bình | WAL + lock + single worker; ghi rõ trong README |
| Đổi mastery/ZPD làm lệch demo | Trung bình | Cao | Mặc định giữ công thức cũ; thay đổi sau flag; snapshot test |
| Gemini hết quota/timeout khi demo | Cao | Cao | Fixture câu hỏi + video dự phòng; retry/backoff hiện có; demo generate trước |
| Scope creep vì issue #14–#16 | Cao | Trung bình | Bám WS; issue viết lại; không tách router/6 bảng |
| Simulation "đẹp giả" do dữ liệu tự sinh | Trung bình | Trung bình | Ghi rõ giả định; thêm slip/guess; so sánh với pre-test thật ở evaluation plan |
| Thành viên nghỉ/trễ | Trung bình | Trung bình | Kịch bản A độc lập, có thể demo ngay |
| README vẫn sai sau merge | Thấp | Thấp | Checklist clone sạch trước demo |

---

## 11. Checklist đóng issue

### #7 — UI upload/generate/review

- [ ] Ảnh `docs/demo/01-upload.png`
- [ ] Ảnh `docs/demo/02-generate-citation.png`
- [ ] Ảnh `docs/demo/03-review.png`
- [ ] Comment evidence + close

### #8 — E2E

- [ ] Kết quả E2E trong `docs/TEST_PLAN.md`
- [ ] Test timeout LLM (mock)
- [ ] Test double-click generate
- [ ] Comment + close

### #9 — Test/lint/security

- [ ] `python -m pytest -q tests` → 258+ pass
- [ ] `npm run test` → 5+ pass
- [ ] `npm run lint` → 0 error
- [ ] `npm run build` → OK
- [ ] Bảng ca lỗi trong `TEST_PLAN.md`
- [ ] Quét secret: không có key thật
- [ ] Comment + close

### #10 — README/demo/report

- [ ] README sửa link, thêm quickstart
- [ ] Ảnh/GIF demo
- [ ] Phân rõ tái sử dụng vs tự làm
- [ ] Comment + close

### #14 — viết lại

- [ ] Comment phạm vi mới (chỉ concept extraction)
- [ ] WS-1 xong
- [ ] Đóng issue cũ hoặc tạo issue mới "Concept extraction & tagging"

### #15 — viết lại

- [ ] Comment lý do không tách `mastery.py`/`selection.py`
- [ ] WS-3 xong
- [ ] Đóng hoặc tạo issue "ZPD & exposure control"

### #16 — viết lại

- [ ] `docs/API_CONTRACT.md` cập nhật
- [ ] Integration test backend với LLM mock
- [ ] Comment lý do không tách router
- [ ] Đóng

### #17 — giữ nguyên

- [ ] `scripts/simulate_learners.py`
- [ ] `docs/TEST_PLAN.md` có kết quả
- [ ] `docs/EVALUATION_PLAN.md`
- [ ] Known limitations
- [ ] Comment + close

---

## 12. Phụ lục

### 12.1. Cấu trúc file sau khi hoàn thành (dự kiến)

```text
backend/
  app.py
  catalog.py
  concepts.py            # mới WS-1
  documents.py
  embeddings.py
  generation.py
  ingestion.py
  learning.py
  llm_client.py
  mcq_parsing.py
  prompts.py
  quality_gate.py
  question_bank.py
  retrieval.py
  schemas.py
  storage.py             # mới WS-2
  vector_store.py
  .env.example

frontend/
  src/app/page.tsx
  src/components/...
  src/lib/api.ts
  src/lib/types.ts
  src/lib/telemetry.ts

scripts/
  simulate_learners.py   # mới WS-5

docs/
  API_CONTRACT.md
  ARCHITECTURE.md
  DEMO_SCRIPT.md         # mới WS-6
  EVALUATION_PLAN.md     # mới WS-5
  TEST_PLAN.md           # mới WS-6
  demo/                  # mới WS-6
  evaluation/            # mới WS-5
  meeting-notes/
    2026-12-04-adaptive-e2e.md
  dify-patches/

tests/
  test_attempts.py       # mới WS-4
  test_concepts.py       # mới WS-1
  test_persistence.py    # mới WS-2
  test_simulation.py     # mới WS-5
  ...
```

### 12.2. Biến môi trường

```env
# LLM
QUIZFORGE_LLM_PROVIDER=gemini          # gemini | openai | ollama
QUIZFORGE_LLM_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=...
QUIZFORGE_LLM_TIMEOUT_SECONDS=45
QUIZFORGE_LLM_MAX_RETRIES=3
QUIZFORGE_LLM_TEMPERATURE=0.2

# Storage (mới WS-2)
QUIZFORGE_STORAGE=sqlite               # memory | sqlite
QUIZFORGE_DB_PATH=./data/quizforge.db

# Frontend
BACKEND_URL=http://127.0.0.1:8000
# NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

### 12.3. Lệnh vận hành

```powershell
# Backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
Copy-Item backend\.env.example backend\.env
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000 --reload

# Frontend
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev

# Test
python -m pytest -q tests
cd frontend
npm run test
npm run lint
npm run build

# Simulation
python scripts/simulate_learners.py --learners 100 --seed 42 --out docs/evaluation
```

### 12.4. Lưu ý khi merge

- `fix/adaptive-e2e-robustness` hiện chưa merge. Trước khi merge:
  - [ ] Review 2 commit `9067135`, `4023c4b`.
  - [ ] Chạy lại 258 test + frontend build.
  - [ ] Kiểm tra không có file `.next`, `data/`, `.env` bị tracked.
  - [ ] Cập nhật `docs/CHANGELOG` nếu có.
- Sau khi merge, tạo PR từ nhánh mới cho từng WS; không gộp nhiều WS vào một PR lớn.

### 12.5. Câu hỏi mở cần chốt với giảng viên

1. Có cần chứng minh "hội tụ" bằng thuật toán chuẩn (Rasch/IRT) hay chỉ cần mô phỏng nội bộ?
2. Có cần đăng nhập/learner thật hay tiếp tục `learner_id` ẩn danh?
3. Có cần lưu dữ liệu qua restart khi demo không, hay chấp nhận in-memory?
4. Mẫu đánh giá thực tế 3–5 sinh viên có nằm trong yêu cầu bắt buộc không?
5. Thời hạn demo chính xác để chọn kịch bản A/B/C.

---

**Hết tài liệu.**
