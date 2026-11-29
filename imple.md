# imple.md — Cách một chuyên gia top 0,1% sẽ nâng cấp QuizForge-AI

> **Mục đích:** Tài liệu này không phải danh sách tính năng. Đây là **kế hoạch kỹ thuật chi tiết** để đưa repo hiện tại từ "bộ thư viện backend có test" thành **một hệ thống EdTech/RAG chạy được, đo được và tin được**.
>
> **Đối tượng đọc:** 3 thành viên SV1/SV2/SV3, người review PR, giảng viên hướng dẫn.
>
> **Trạng thái hiện tại (đã kiểm chứng):** `154 passed, 1 skipped` trên Python 3.12. `tests/test_vector_store.py` bị skip vì chưa cài `chromadb`. Không có `backend/app.py`, không có frontend, không có persistence cho course/question, và pipeline prompt → câu hỏi đang đứt.

---

## 0. Cách đọc tài liệu

- **Phần 1–2:** chẩn đoán và nguyên tắc. Đọc trước khi tranh luận giải pháp.
- **Phần 3–13:** 10 workstream kỹ thuật, mỗi workstream có: vấn đề, cách làm, code/DDL mẫu, tiêu chí nghiệm thu.
- **Phần 14–17:** lộ trình, KPI, rủi ro, Definition of Done.
- **Phần 18:** phụ lục file tree, biến môi trường, lệnh chạy.

Quy ước mức ưu tiên:

| Mức | Ý nghĩa | Thời hạn gợi ý |
|---|---|---|
| **P0** | Chặn demo hoặc gây sai dữ liệu | Tuần 1–3 |
| **P1** | Ảnh hưởng chất lượng/niềm tin | Tuần 3–7 |
| **P2** | Mở rộng khi MVP đã ổn | Tuần 8+ |

---

## 1. Chẩn đoán hiện trạng: hệ thống đang ở đâu?

### 1.1. Những gì đã tốt

| Hạng mục | Bằng chứng |
|---|---|
| Tách lớp backend rõ | `documents → ingestion → retrieval → exam_context → prompts → llm_client` |
| Dependency injection qua `Protocol` | `DocumentEmbedder`, `ChunkVectorStore`, `QueryEmbedder`, `RetrievalStore` |
| Chống prompt injection có chủ đích | `exam_context.neutralize_delimiters`, quy tắc #2 trong `SYSTEM_PROMPT` |
| Chuẩn hoá tiếng Việt | NFC, soft hyphen, UTF-16 BOM, CP1258 trong `documents.py` |
| Cách ly course ở tầng DB | `vector_store.query_chunks` dùng `where={"course_id": ...}` |
| Retry/backoff phân loại lỗi | `llm_client.py`: 429/5xx/408 retry; 401/403 không retry |
| An toàn file | magic bytes, 20MB, ZIP-bomb, PDF scan/encrypted |
| Test đơn vị | 154 test, nhiều case biên |

### 1.2. Những lỗi/thiếu hụt cụ thể (phải sửa)

| # | Vấn đề | Vị trí | Mức |
|---|---|---|---|
| 1 | Prompt trả `correct_index`, adapter chỉ đọc `correct_answer` → không parse được output thật | `backend/prompts.py:118`, `backend/schemas.py:267` | **P0** |
| 2 | Không có quality gate: không parse JSON, không validate, không dedup, không lưu | `backend/generation.py` chỉ trả `raw_output` | **P0** |
| 3 | Không có API layer / `backend/app.py` dù README và docs hướng dẫn chạy | toàn repo | **P0** |
| 4 | Không có DB cho course/document/question/review | toàn repo | **P0** |
| 5 | Chống trùng file chỉ *tính* SHA-256, không tra cứu/chặn | `backend/documents.py:402` | **P0** |
| 6 | `source_lookup` không có hàm chuyển từ `ContextSource` (`S1`, `S2`) | `backend/schemas.py:243` | **P0** |
| 7 | Nhánh kiểm tra `correct_option_id` là dead code vì `OptionId = Literal["A".."D"]` | `backend/schemas.py:161` | P1 |
| 8 | Test bị nới để chấp nhận lỗi Pydantic thay vì sửa code | `tests/test_contract.py` (working tree dirty) | P1 |
| 9 | Hai API retrieval song song, ngữ nghĩa khác nhau | `backend/retrieval.py:125` vs `:233` | P1 |
| 10 | Không có CI, không pin dependency, không LICENSE, không `.env.example` | repo root | P1 |
| 11 | Docs lệch code: collection v1 vs v2; 30MB vs 20MB; link chết | `docs/INGESTION.md:35`, `docs/API_CONTRACT.md:122`, `README.md:11-12` | P1 |
| 12 | `num_questions` cho phép 20 nhưng prompt giới hạn 10 | `backend/schemas.py:480`, `backend/prompts.py:30` | P2 |
| 13 | Embedding dùng `httpx.Client` đồng bộ, sẽ chặn event loop FastAPI | `backend/embeddings.py:148` | P1 |
| 14 | Retry có thể vượt tổng thời gian request (3 × 45s) | `backend/llm_client.py:197` | P2 |
| 15 | Schema v2 (`schema_version`, `difficulty.b`, `distractor_rationales`, `concept_id`) chưa có | `backend/schemas.py:104` | P1 |

### 1.3. Kết luận chẩn đoán

Hệ thống hiện tại là **một backend library chất lượng khá** nhưng **chưa phải một sản phẩm**. Khoảng cách lớn nhất không nằm ở thuật toán, mà ở **tính khép kín của luồng** và **khả năng đo lường chất lượng**.

Một chuyên gia sẽ không bắt đầu bằng "thêm tính năng". Họ sẽ làm theo thứ tự:

1. **Khép kín luồng tối thiểu** (upload → sinh → duyệt) để có vòng phản hồi thật.
2. **Dựng thước đo** trước khi tối ưu (eval harness).
3. **Chỉ tối ưu phần nào có số liệu chứng minh là nút thắt.**

---

## 2. Nguyên tắc thiết kế của "0,1%"

### 2.1. Evaluation-driven development

Không có eval set thì mọi tranh luận về prompt/retrieval chỉ là cảm tính. Trước khi sửa prompt lần thứ hai, phải có:

- 50–100 tài liệu mẫu (có tài liệu dài, bảng, công thức, scan, tiếng Việt có dấu).
- 200–300 câu hỏi được con người gán nhãn: `grounded`, `single_correct`, `difficulty`, `bloom`, `duplicate_of`.
- Một script chạy lại toàn bộ trong 1 lệnh, xuất báo cáo JSON/Markdown.

### 2.2. Tách "sinh" khỏi "kiểm"

- LLM **sinh** câu hỏi.
- Hệ thống **kiểm** bằng: schema, nguồn, trùng lặp, rò rỉ đáp án, thẩm định ngữ nghĩa.
- Một LLM khác (judge) chỉ dùng để **xếp hạng**, không dùng để **quyết định cuối cùng** nếu chưa calibration với nhãn người.

### 2.3. Deterministic trước, probabilistic sau

Mọi thứ có thể kiểm bằng code thì kiểm bằng code: 4 đáp án, đáp án thuộc danh sách, quote nằm trong nguồn, không trùng, không "tất cả đáp án trên". Chỉ những thứ mờ mới giao cho LLM judge.

### 2.4. Provenance là first-class

Mỗi câu hỏi phải trả lời được:

- Sinh từ **chunk nào**, **trang nào**, **phiên bản prompt nào**, **model nào**, **ngày nào**.
- Ai **duyệt**, duyệt lúc nào, sửa gì.
- Độ khó `b` đến từ **nhãn LLM** hay **hiệu chỉnh từ dữ liệu thật**.

### 2.5. Không tối ưu thứ chưa đo

- Không xây IRT đầy đủ khi chưa có 200 lượt làm bài.
- Không fine-tune khi chưa có eval set.
- Không microservices khi 3 người và một repo.
- Không multi-language/OCR/payment trong MVP.

### 2.6. Mọi thứ chạy được bằng một lệnh

```
make setup && make test && make run
```

Nếu người mới không làm được điều này trong 10 phút, hệ thống chưa đạt.

---

## 3. Kiến trúc đích

### 3.1. Sơ đồ

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Frontend (Next.js)                                                   │
│  - Course/Document manager                                           │
│  - Generate + Review UI (draft/accepted/rejected)                    │
│  - Student quiz + mastery dashboard                                  │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ REST / JSON (OpenAPI)
┌───────────────────────────────▼──────────────────────────────────────┐
│ FastAPI (backend/app.py)                                             │
│  ├── api/routes_*        (thin controllers, Pydantic I/O)            │
│  ├── core/               (config, logging, security, errors)         │
│  ├── domain/quality/     (parse → validate → verify → dedup)         │
│  ├── domain/adaptive/    (mastery, selection, concepts)              │
│  ├── rag/                (chunking, embeddings, hybrid, rerank)      │
│  └── llm/                (providers, prompts, judge)                 │
└───────┬─────────────────────┬───────────────────────┬────────────────┘
        │                     │                       │
┌───────▼────────┐   ┌────────▼─────────┐   ┌─────────▼──────────────┐
│ PostgreSQL     │   │ Redis + Worker   │   │ Object storage (local/ │
│  - metadata    │   │  - ingest jobs   │   │  S3) cho file gốc      │
│  - questions   │   │  - generate jobs │   └────────────────────────┘
│  - attempts    │   │  - eval jobs     │
│  - audit       │   └──────────────────┘
│  - pgvector    │
└────────────────┘
        │
┌───────▼──────────────────────────────────────────────────────────────┐
│ LLM/Embedding providers: Gemini | OpenAI | Ollama | local reranker   │
└──────────────────────────────────────────────────────────────────────┘
```

### 3.2. Quyết định kiến trúc

| Quyết định | Lựa chọn đề xuất | Lý do | Khi nào đổi |
|---|---|---|---|
| Vector store | **Postgres + pgvector** cho production; Chroma cho demo | Một DB duy nhất, transaction với metadata, không bị SQLite lock đa process | Nếu chỉ demo 1 process, Chroma đủ |
| DB metadata | **PostgreSQL 16** | Transaction, JSONB, full-text, pgvector | SQLite chỉ cho prototype |
| Job queue | **ARQ + Redis** | Async, nhẹ, đủ cho 3 người | Celery nếu cần workflow phức tạp |
| API | **FastAPI + Pydantic v2** | Đã có dependency, OpenAPI tự sinh | Không đổi |
| Frontend | **Next.js App Router** | Đúng docs, hệ sinh thái | Không đổi |
| Auth | **Anonymous learner + signed cookie** cho MVP | Đúng phạm vi, không PII | OAuth khi có người dùng thật |
| LLM | Provider abstraction hiện có | Đã tốt | Giữ |

### 3.3. Cấu trúc thư mục đích

```text
backend/
├── app.py                      # FastAPI app + lifespan
├── api/
│   ├── deps.py                 # DI: db, llm, embedder, current_learner
│   ├── errors.py               # exception → error envelope
│   ├── routes_health.py
│   ├── routes_courses.py
│   ├── routes_documents.py
│   ├── routes_questions.py
│   ├── routes_review.py
│   ├── routes_attempts.py
│   ├── routes_adaptive.py
│   └── routes_jobs.py
├── core/
│   ├── config.py               # pydantic-settings
│   ├── logging.py              # structlog JSON + request_id
│   ├── security.py             # upload limits, signed cookie, redaction
│   └── exceptions.py
├── db/
│   ├── models.py               # SQLAlchemy 2.0
│   ├── session.py
│   ├── repositories/
│   └── migrations/             # Alembic
├── domain/
│   ├── schemas.py              # giữ + mở rộng v2
│   ├── quality/
│   │   ├── parser.py           # JSON → TargetMCQuestion
│   │   ├── validators.py       # luật MCQ, leakage, Bloom
│   │   ├── verifier.py         # evidence + NLI/judge
│   │   ├── dedup.py            # exact + near + semantic
│   │   └── gate.py             # orchestration
│   └── adaptive/
│       ├── mastery.py          # Elo → 2PL
│       ├── selection.py        # ZPD + information gain
│       ├── concepts.py         # extraction + graph
│       └── config.py
├── rag/
│   ├── documents.py            # parser hiện có, thêm heading
│   ├── chunking.py             # structure-aware
│   ├── embeddings.py           # async + cache
│   ├── index.py                # pgvector/Chroma adapter
│   ├── hybrid.py               # BM25 + dense + RRF
│   ├── rerank.py               # cross-encoder
│   └── retrieval.py            # một API duy nhất
├── llm/
│   ├── client.py               # provider adapters
│   ├── prompts/
│   │   ├── mcq_v2.py
│   │   └── judge_v1.py
│   └── judge.py
├── workers/
│   ├── settings.py
│   └── jobs.py                 # ingest, generate, evaluate
└── eval/
    ├── datasets/
    ├── metrics.py
    └── run_eval.py
frontend/
├── app/(root)/courses/...
├── app/(root)/chat/page.tsx
├── app/(root)/quiz/...
└── components/...
```

**Chiến lược refactor:** không "big bang". Giữ các module hiện có, thêm lớp `api/`, `db/`, `domain/`, `rag/`, `llm/`; di chuyển dần từng file, mỗi PR một module, test cũ vẫn xanh.

---

## 4. Workstream A — Khép kín pipeline sinh câu hỏi (P0)

### 4.1. Vấn đề

`build_mcq_prompt()` yêu cầu model trả:

```json
{
  "questions": [
    {
      "question": "...",
      "options": ["...", "...", "...", "..."],
      "correct_index": 1,
      "explanation": "...",
      "distractor_rationales": [{"option_index": 0, "rationale": "..."}],
      "source_ids": ["S1"],
      "evidence_quote": "..."
    }
  ],
  "refusal_reason": ""
}
```

Nhưng `questgen_to_target_schema()` chỉ đọc `stem`/`question`, `correct_answer`, `source_ids`. Chạy thử đúng output trên:

```
ValueError: correct_answer '' not found in options
```

Đây là **lỗi P0 số 1**: toàn bộ M3 không thể hoạt động dù prompt và LLM client đã xong.

### 4.2. Luồng quality gate chuẩn

```text
raw LLM text
  │
  ├─ 1. extract_json_object()        # bóc ```json, tìm {...}
  ├─ 2. parse envelope               # questions[], refusal_reason
  ├─ 3. per item:
  │      ├─ schema validate          # Pydantic
  │      ├─ normalize options        # NFC, unique, bỏ tiền tố A.
  │      ├─ resolve correct_index    # int → A/B/C/D
  │      ├─ map source_ids           # S1 → SourceReference
  │      ├─ verify evidence_quote    # find_evidence + độ dài
  │      ├─ leakage checks           # option dài nhất, "tất cả..."
  │      ├─ duplicate checks         # exact + near + semantic
  │      └─ difficulty/bloom sanity
  └─ 4. persist draft + provenance
```

### 4.3. Code mẫu: parser

Thêm file `backend/domain/quality/parser.py`:

```python
from __future__ import annotations

import json
import re
from typing import Any, Sequence

from backend.exam_context import ContextSource, find_evidence
from backend.mcq_parsing import OPTION_LABELS, canon_text, strip_option_labels
from backend.schemas import (
    BloomLevel,
    DifficultyLevel,
    OptionItem,
    QuestionStatus,
    SourceReference,
    TargetMCQuestion,
)


class GenerationParseError(ValueError):
    """Raw LLM output cannot be turned into questions."""


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def extract_json_object(raw: str) -> dict[str, Any]:
    text = _FENCE.sub("", raw.strip())
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise GenerationParseError("No JSON object found in model output") from None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise GenerationParseError(f"Invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise GenerationParseError("Top-level JSON must be an object")
    return data


def _source_lookup(sources: Sequence[ContextSource]) -> dict[str, ContextSource]:
    return {source.source_id: source for source in sources}


def _to_source_ref(source: ContextSource) -> SourceReference:
    return SourceReference(
        doc_id=source.doc_id,
        file_name=source.file_name,
        page=source.page,
        snippet=source.content[:300],
        chunk_id=source.chunk_id,
    )


def parse_one_question(
    item: dict[str, Any],
    *,
    question_id: str,
    course_id: str,
    sources: Sequence[ContextSource],
    difficulty: DifficultyLevel,
    bloom: BloomLevel,
    generator_model: str,
    prompt_version: str,
    min_evidence_chars: int = 20,
) -> TargetMCQuestion:
    if not isinstance(item, dict):
        raise GenerationParseError("Question item must be an object")

    question = str(item.get("question") or "").strip()
    options_raw = item.get("options")
    correct_index = item.get("correct_index")
    explanation = str(item.get("explanation") or "").strip()
    source_ids = item.get("source_ids") or []
    evidence_quote = str(item.get("evidence_quote") or "").strip()

    if not isinstance(options_raw, list) or len(options_raw) != 4:
        raise GenerationParseError("options must contain exactly 4 strings")
    option_texts = strip_option_labels([str(option) for option in options_raw])
    if len({canon_text(text) for text in option_texts}) != 4:
        raise GenerationParseError("options must be unique")

    if not isinstance(correct_index, int) or isinstance(correct_index, bool):
        raise GenerationParseError("correct_index must be an integer 0..3")
    if not 0 <= correct_index <= 3:
        raise GenerationParseError("correct_index must be 0..3")

    if not isinstance(source_ids, list) or not source_ids:
        raise GenerationParseError("source_ids must be a non-empty list")
    lookup = _source_lookup(sources)
    unknown = [str(sid) for sid in source_ids if str(sid) not in lookup]
    if unknown:
        raise GenerationParseError(f"Unknown source_ids: {unknown}")

    if len(evidence_quote) < min_evidence_chars:
        raise GenerationParseError("evidence_quote is too short")
    if not find_evidence(evidence_quote, sources, [str(sid) for sid in source_ids]):
        raise GenerationParseError("evidence_quote not found in cited sources")

    options = [
        OptionItem(id=OPTION_LABELS[i], text=option_texts[i]) for i in range(4)
    ]
    source_refs = [_to_source_ref(lookup[str(sid)]) for sid in dict.fromkeys(source_ids)]

    return TargetMCQuestion(
        id=question_id,
        course_id=course_id,
        question=question,
        options=options,
        correct_option_id=OPTION_LABELS[correct_index],
        explanation=explanation,
        source_refs=source_refs,
        status=QuestionStatus.DRAFT,
        difficulty=difficulty,
        bloom_level=bloom,
        generator_model=generator_model,
        prompt_version=prompt_version,
    )


def parse_generation_output(
    raw: str,
    *,
    question_id_prefix: str,
    course_id: str,
    sources: Sequence[ContextSource],
    difficulty: DifficultyLevel,
    bloom: BloomLevel,
    generator_model: str,
    prompt_version: str,
) -> tuple[list[TargetMCQuestion], list[str], str]:
    """Return (questions, per-item errors, refusal_reason).

    Một item lỗi không làm hỏng cả batch: giữ item tốt, ghi lỗi để log/eval.
    """
    data = extract_json_object(raw)
    refusal = str(data.get("refusal_reason") or "").strip()
    items = data.get("questions")
    if not isinstance(items, list):
        raise GenerationParseError("questions must be a list")

    questions: list[TargetMCQuestion] = []
    errors: list[str] = []
    for index, item in enumerate(items):
        try:
            questions.append(
                parse_one_question(
                    item,
                    question_id=f"{question_id_prefix}-{index + 1}",
                    course_id=course_id,
                    sources=sources,
                    difficulty=difficulty,
                    bloom=bloom,
                    generator_model=generator_model,
                    prompt_version=prompt_version,
                )
            )
        except Exception as exc:  # giữ batch sống, log lỗi từng item
            errors.append(f"item[{index}]: {type(exc).__name__}: {exc}")
    return questions, errors, refusal
```

### 4.4. Sửa schema để giữ rationale

Thêm vào `TargetMCQuestion`:

```python
distractor_rationales: dict[str, str] = Field(
    default_factory=dict,
    description="Map option_id -> lý do đáp án đó sai (chỉ cho 3 đáp án sai)",
)
```

Validator:

```python
@model_validator(mode="after")
def validate_rationales(self):
    if not self.distractor_rationales:
        return self
    option_ids = {option.id for option in self.options}
    wrong_ids = option_ids - {self.correct_option_id}
    unknown = set(self.distractor_rationales) - option_ids
    if unknown:
        raise ValueError(f"Unknown rationale option ids: {sorted(unknown)}")
    if self.correct_option_id in self.distractor_rationales:
        raise ValueError("Correct option must not have a distractor rationale")
    if set(self.distractor_rationales) != wrong_ids:
        raise ValueError("distractor_rationales must cover all 3 wrong options")
    return self
```

**Cực kỳ quan trọng:** nếu shuffle options sau khi có rationale, phải remap key. Sửa `shuffle_options()`:

```python
old_to_new: dict[str, str] = {}
for new_index, old_index in enumerate(order):
    old = question.options[old_index]
    label = OPTION_LABELS[new_index]
    old_to_new[old.id] = label
    ...

new_rationales = {
    old_to_new[option_id]: rationale
    for option_id, rationale in question.distractor_rationales.items()
    if option_id in old_to_new
}
return question.model_copy(
    update={
        "options": new_options,
        "correct_option_id": new_correct,
        "distractor_rationales": new_rationales,
    }
)
```

Nếu không remap, rationale sẽ gắn sai đáp án sau khi shuffle — một bug rất khó phát hiện.

### 4.5. Dedup ba tầng

`backend/domain/quality/dedup.py`:

```python
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

from backend.mcq_parsing import canon_text
from backend.schemas import TargetMCQuestion


def _normalize(text: str) -> str:
    text = canon_text(text)
    return re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE).strip()


def _char_ngrams(text: str, n: int = 3) -> set[str]:
    compact = re.sub(r"\s+", " ", _normalize(text))
    if len(compact) < n:
        return {compact}
    return {compact[i : i + n] for i in range(len(compact) - n + 1)}


def jaccard(a: str, b: str, n: int = 3) -> float:
    set_a, set_b = _char_ngrams(a, n), _char_ngrams(b, n)
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


@dataclass(frozen=True)
class DuplicateVerdict:
    is_duplicate: bool
    reason: str
    matched_id: str | None = None


def find_duplicate(
    candidate: TargetMCQuestion,
    existing: Sequence[TargetMCQuestion],
    *,
    near_threshold: float = 0.85,
) -> DuplicateVerdict:
    for other in existing:
        if _normalize(candidate.question) == _normalize(other.question):
            return DuplicateVerdict(True, "exact_normalized", other.id)
        if jaccard(candidate.question, other.question) >= near_threshold:
            return DuplicateVerdict(True, "near_text", other.id)
        same_answer = (
            canon_text(
                next(o.text for o in candidate.options if o.id == candidate.correct_option_id)
            )
            == canon_text(
                next(o.text for o in other.options if o.id == other.correct_option_id)
            )
        )
        if same_answer and jaccard(candidate.question, other.question) >= 0.70:
            return DuplicateVerdict(True, "same_answer_near_text", other.id)
    return DuplicateVerdict(False, "unique")
```

Sau này thêm tầng semantic:

```python
# cosine(embed(candidate.question), embed(other.question)) >= 0.92
# chỉ dùng khi đã có embedding provider ổn định
```

**Ngưỡng phải nằm trong config**, không hardcode rải rác. Ghi lý do chọn ngưỡng vào ADR và eval report.

### 4.6. Kiểm tra rò rỉ đáp án (answer leakage)

Các heuristic deterministic:

| Kiểm tra | Cách làm | Hành động |
|---|---|---|
| Đáp án dài nhất | So độ dài đáp án đúng với trung vị 3 đáp án sai | Cảnh báo nếu đúng > 1.5× trung vị |
| Đáp án khác biệt kiểu chữ | Viết hoa, có ngoặc, có số liệu | Cảnh báo |
| "Tất cả các đáp án trên" | Regex hiện có trong `mcq_parsing` | Loại |
| Đáp án đúng lặp lại vị trí | Đếm phân bố A/B/C/D trên 100 câu | Cảnh báo nếu lệch > 40/10/10/40 |
| Đáp án đúng xuất hiện trong câu hỏi | `canon_text(answer) in canon_text(question)` | Loại hoặc cảnh báo |

### 4.7. Verifier ngữ nghĩa (P1)

Deterministic chỉ chứng minh **quote có trong nguồn**, không chứng minh **quote trả lời được câu hỏi**. Thêm một tầng:

**Cách 1 — NLI model (khuyến nghị nếu có GPU):**
- Multilingual NLI (XLM-R / ViNLI fine-tuned).
- Input: `(evidence_quote, question + correct_answer)`.
- Yêu cầu `entailment >= 0.8`; `contradiction` → loại.

**Cách 2 — LLM judge có rubric:**
- Model khác model sinh (hoặc cùng model, temperature 0).
- Rubric 1–5 cho: `grounded`, `single_correct`, `distractor_plausible`, `clarity`.
- Chỉ nhận nếu `grounded >= 4` và `single_correct >= 4`.
- Lưu judge score + rationale vào DB để audit.

**Calibration bắt buộc:** lấy 100 câu, 2 người gán nhãn độc lập, so với judge. Nếu Cohen's kappa < 0.6, judge chưa đủ tin cậy để auto-accept; chỉ dùng để xếp hạng cho người duyệt.

### 4.8. Tiêu chí nghiệm thu Workstream A

- [ ] Chạy đúng output mẫu trong `prompts.py` → tạo được `TargetMCQuestion`.
- [ ] Có test: `test_parse_generation_output_happy_path`.
- [ ] Có test: JSON hỏng, thiếu field, `correct_index=9`, quote bịa, source_id lạ, option trùng → lỗi rõ ràng, không crash.
- [ ] Có test: shuffle remap rationale đúng.
- [ ] Có test dedup: exact, near, same-answer, unique.
- [ ] Batch 10 câu, 2 câu lỗi → vẫn lưu 8 câu + log 2 lỗi.
- [ ] `pytest tests/test_quality_gate.py -q` xanh.

---

## 5. Workstream B — API, persistence và job queue (P0)

### 5.1. Vì sao phải làm ngay

Không có API/DB thì:

- Không demo được.
- Không lưu được câu hỏi để review.
- Không có dữ liệu attempts để calibration.
- Không thể đo bất kỳ KPI nào.

### 5.2. Data model tối thiểu (PostgreSQL)

```sql
-- 001_init.sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE courses (
    course_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name           TEXT NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at     TIMESTAMPTZ
);

CREATE TABLE documents (
    doc_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id      UUID NOT NULL REFERENCES courses(course_id),
    file_name      TEXT NOT NULL,
    file_type      TEXT NOT NULL CHECK (file_type IN ('pdf','docx','txt')),
    sha256         CHAR(64) NOT NULL,
    size_bytes     BIGINT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending','indexing','ready','failed')),
    error_code     TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (course_id, sha256)          -- chống trùng file trong cùng môn
);

CREATE TABLE chunks (
    chunk_id       TEXT PRIMARY KEY,
    course_id      UUID NOT NULL REFERENCES courses(course_id),
    doc_id         UUID NOT NULL REFERENCES documents(doc_id) ON DELETE CASCADE,
    chunk_index    INT NOT NULL,
    page           INT,
    heading_path   TEXT NOT NULL DEFAULT '',
    content        TEXT NOT NULL,
    embedding      vector(768),          -- đổi theo model
    tsv            tsvector,
    UNIQUE (doc_id, chunk_index)
);
CREATE INDEX ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON chunks USING gin (tsv);

CREATE TABLE question_sets (
    set_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id      UUID NOT NULL REFERENCES courses(course_id),
    created_by     TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    model          TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'draft',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE questions (
    question_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    set_id         UUID NOT NULL REFERENCES question_sets(set_id) ON DELETE CASCADE,
    course_id      UUID NOT NULL REFERENCES courses(course_id),
    concept_id     UUID,
    question       TEXT NOT NULL,
    options        JSONB NOT NULL,       -- [{"id":"A","text":"..."}]
    correct_option_id CHAR(1) NOT NULL CHECK (correct_option_id IN ('A','B','C','D')),
    explanation    TEXT NOT NULL,
    distractor_rationales JSONB NOT NULL DEFAULT '{}'::jsonb,
    bloom_level    TEXT NOT NULL,
    difficulty_label TEXT NOT NULL,
    difficulty_b   DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    b_source       TEXT NOT NULL DEFAULT 'llm' CHECK (b_source IN ('llm','calibrated')),
    source_refs    JSONB NOT NULL DEFAULT '[]'::jsonb,
    status         TEXT NOT NULL DEFAULT 'draft'
                   CHECK (status IN ('draft','accepted','rejected')),
    generator_model TEXT,
    prompt_version TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_by    TEXT,
    reviewed_at    TIMESTAMPTZ
);

CREATE TABLE concepts (
    concept_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id      UUID NOT NULL REFERENCES courses(course_id),
    name           TEXT NOT NULL,
    slug           TEXT NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    importance     DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    UNIQUE (course_id, slug)
);

CREATE TABLE chunk_concepts (
    chunk_id       TEXT REFERENCES chunks(chunk_id) ON DELETE CASCADE,
    concept_id     UUID REFERENCES concepts(concept_id) ON DELETE CASCADE,
    PRIMARY KEY (chunk_id, concept_id)
);

CREATE TABLE learners (
    learner_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE attempts (
    attempt_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    client_attempt_id UUID NOT NULL UNIQUE,      -- idempotency
    learner_id     UUID NOT NULL REFERENCES learners(learner_id),
    course_id      UUID NOT NULL REFERENCES courses(course_id),
    question_id    UUID NOT NULL REFERENCES questions(question_id),
    concept_id     UUID,
    chosen_option_id CHAR(1) NOT NULL,
    is_correct     BOOLEAN NOT NULL,
    time_spent_ms  INT,
    session_id     UUID,
    weight         DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    theta_before   DOUBLE PRECISION,
    theta_after    DOUBLE PRECISION,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE learner_concept_state (
    learner_id     UUID NOT NULL REFERENCES learners(learner_id),
    concept_id     UUID NOT NULL REFERENCES concepts(concept_id),
    theta          DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    n_attempts     INT NOT NULL DEFAULT 0,
    n_correct      INT NOT NULL DEFAULT 0,
    last_seen_at   TIMESTAMPTZ,
    PRIMARY KEY (learner_id, concept_id)
);

CREATE TABLE question_stats (
    question_id    UUID PRIMARY KEY REFERENCES questions(question_id),
    b              DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    a              DOUBLE PRECISION NOT NULL DEFAULT 1.0,   -- discrimination (2PL)
    n_attempts     INT NOT NULL DEFAULT 0,
    n_correct      INT NOT NULL DEFAULT 0,
    b_source       TEXT NOT NULL DEFAULT 'llm',
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE jobs (
    job_id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    kind           TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'queued'
                   CHECK (status IN ('queued','running','succeeded','failed','cancelled')),
    payload        JSONB NOT NULL,
    result         JSONB,
    error_code     TEXT,
    error_message  TEXT,
    progress       INT NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at     TIMESTAMPTZ,
    finished_at    TIMESTAMPTZ
);

CREATE TABLE audit_events (
    event_id       BIGSERIAL PRIMARY KEY,
    actor          TEXT NOT NULL,
    action         TEXT NOT NULL,
    entity_type    TEXT NOT NULL,
    entity_id      TEXT NOT NULL,
    before         JSONB,
    after          JSONB,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

**Ghi chú thiết kế:**

- `UNIQUE (course_id, sha256)` biến việc chống trùng file thành ràng buộc DB, không phải code if/else.
- `attempts.client_attempt_id UNIQUE` là idempotency key; retry mạng không cộng mastery hai lần.
- `question_stats.a` để sau này chuyển 2PL; MVP để mặc định 1.0.
- `audit_events` ghi mọi thay đổi `status` của câu hỏi.
- Nếu dùng SQLite cho MVP: bỏ `vector`, `tsvector`, `JSONB` → dùng `TEXT` JSON + Chroma; nhưng phải chấp nhận không có transaction giữa metadata và vector.

### 5.3. API v1 (chốt, không đổi tên lung tung)

| Method | Path | Mục đích | Response |
|---|---|---|---|
| `GET` | `/api/v1/health` | Liveness/readiness | `{status, version, deps}` |
| `POST` | `/api/v1/courses` | Tạo môn | `201 {course}` |
| `GET` | `/api/v1/courses` | Danh sách | `{items, total}` |
| `POST` | `/api/v1/courses/{course_id}/documents` | Upload | `202 {doc_id, job_id}` |
| `GET` | `/api/v1/documents/{doc_id}` | Trạng thái index | `{status, chunks, error}` |
| `DELETE` | `/api/v1/documents/{doc_id}` | Xoá tài liệu + chunk | `204` |
| `POST` | `/api/v1/courses/{course_id}/question-sets` | Sinh câu hỏi | `202 {set_id, job_id}` |
| `GET` | `/api/v1/jobs/{job_id}` | Poll job | `{status, progress, result?}` |
| `GET` | `/api/v1/question-sets/{set_id}` | Lấy bộ câu hỏi | `{questions[]}` |
| `PATCH` | `/api/v1/questions/{question_id}` | Review | `{status, reviewed_at}` |
| `POST` | `/api/v1/learners` | Tạo learner ẩn danh | `201 {learner_id}` |
| `GET` | `/api/v1/learners/{id}/courses/{cid}/mastery` | Mastery | `{concepts[]}` |
| `POST` | `/api/v1/learners/{id}/courses/{cid}/diagnostic` | Bắt đầu chẩn đoán | `{questions[]}` |
| `GET` | `/api/v1/learners/{id}/courses/{cid}/next-question` | Câu tiếp theo | `{question, reason}` |
| `POST` | `/api/v1/attempts` | Nộp bài | `{is_correct, explanation, mastery_update}` |

**Quy ước:**

- Mọi endpoint trả envelope thống nhất:

```json
{"success": true, "data": {...}, "request_id": "..."}
```

```json
{"success": false, "error": {"code": "EMPTY_DOCUMENT", "message": "...", "details": {}}, "request_id": "..."}
```

- Upload/generate là **async job**, không giữ request 60 giây. Trả `202` + `job_id`.
- `next-question` **tuyệt đối không** trả `correct_option_id`, `explanation`, `distractor_rationales`.
- `PATCH question` chỉ cho phép `draft → accepted|rejected`; `accepted` yêu cầu có ít nhất 1 `source_ref`.
- Mọi thay đổi trạng thái ghi `audit_events`.

### 5.4. FastAPI skeleton

`backend/app.py`:

```python
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.api.routes_attempts import router as attempts_router
from backend.api.routes_courses import router as courses_router
from backend.api.routes_documents import router as documents_router
from backend.api.routes_jobs import router as jobs_router
from backend.api.routes_questions import router as questions_router
from backend.core.config import Settings
from backend.core.logging import configure_logging
from backend.db.session import create_engine, create_session_factory
from backend.embeddings import create_embedding_provider
from backend.llm_client import LLMClient


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings.database_url)
    app.state.settings = settings
    app.state.session_factory = create_session_factory(engine)
    app.state.embedder = create_embedding_provider()
    app.state.llm = LLMClient.from_env()
    try:
        yield
    finally:
        await app.state.llm.aclose()
        await engine.dispose()


app = FastAPI(
    title="QuizForge-AI API",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
for router in (
    courses_router,
    documents_router,
    questions_router,
    attempts_router,
    jobs_router,
):
    app.include_router(router, prefix="/api/v1")
```

`backend/core/config.py`:

```python
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="QUIZFORGE_", env_file=".env")

    environment: str = "local"
    log_level: str = "INFO"
    database_url: str = "postgresql+asyncpg://quizforge:quizforge@localhost:5432/quizforge"
    redis_url: str = "redis://localhost:6379/0"
    max_upload_bytes: int = 20 * 1024 * 1024
    generation_max_questions: int = 10
    serve_unreviewed_questions: bool = False
```

### 5.5. Job worker với ARQ

`backend/workers/jobs.py`:

```python
import uuid

from arq import create_pool
from arq.connections import RedisSettings

from backend.db.repositories.documents import mark_document_failed, mark_document_ready
from backend.documents import parse_document
from backend.domain.quality.gate import run_quality_gate
from backend.generation import generate_questions
from backend.ingestion import index_document


async def ingest_document(ctx, doc_id: str, course_id: str, path: str) -> dict:
    try:
        parsed = parse_document(path)
        chunks = index_document(parsed, doc_id=doc_id, course_id=course_id)
        await mark_document_ready(ctx["session_factory"], doc_id, len(chunks))
        return {"doc_id": doc_id, "chunks": len(chunks)}
    except Exception as exc:
        await mark_document_failed(ctx["session_factory"], doc_id, type(exc).__name__)
        raise


async def generate_question_set(ctx, set_id: str, payload: dict) -> dict:
    retrieval = payload["retrieval"]
    result = await generate_questions(
        retrieval.chunks,
        course_name=payload["course_name"],
        bloom_level=payload["bloom"],
        difficulty=payload["difficulty"],
        count=payload["count"],
        llm_client=ctx["llm"],
    )
    questions, errors, refusal = run_quality_gate(
        result,
        course_id=payload["course_id"],
        set_id=set_id,
        existing=payload.get("existing", []),
    )
    await ctx["persist_questions"](set_id, questions, errors, refusal)
    return {"set_id": set_id, "accepted": len(questions), "errors": errors}
```

### 5.6. Idempotency và transaction

- `POST /attempts` bắt buộc header `Idempotency-Key` hoặc field `client_attempt_id`.
- Ghi attempt + cập nhật `learner_concept_state` + `question_stats` trong **một transaction**.
- Nếu `client_attempt_id` đã tồn tại: trả kết quả cũ, **không** cập nhật mastery lần hai.
- Test: gửi cùng request 3 lần → `n_attempts` chỉ tăng 1.

### 5.7. Tiêu chí nghiệm thu Workstream B

- [ ] `uvicorn backend.app:app` chạy, `/api/docs` mở được.
- [ ] Upload PDF thật → job chuyển `ready`, có chunk trong DB/vector store.
- [ ] Upload lại cùng file trong cùng course → `409 DUPLICATE_DOCUMENT`.
- [ ] Generate → job `succeeded`, câu hỏi `draft` trong DB.
- [ ] PATCH accepted → DB đổi trạng thái, audit có bản ghi.
- [ ] `next-question` không chứa đáp án (test assert key absence).
- [ ] Retry `POST /attempts` không cộng mastery hai lần.
- [ ] E2E test với fake LLM + fake embedder chạy < 10 giây.

---

## 6. Workstream C — RAG chất lượng cao (P1)

### 6.1. Vấn đề hiện tại

- Chunking theo ký tự (1100/140), không biết heading/bảng/công thức.
- Chỉ dense retrieval, không hybrid, không rerank.
- Ngưỡng `max_distance=0.45` hardcode, không calibration theo model.
- `DOCX` mất cấu trúc heading; `PDF` mất bảng.
- Không có đánh giá retrieval (recall/MRR/nDCG).
- Citation chỉ là snippet 300 ký tự, không có offset chính xác.

### 6.2. Structure-aware parsing

Nâng `documents.py`:

- DOCX: đọc `paragraph.style.name` (`Heading 1`, `Heading 2`), giữ `heading_path`.
- PDF: dùng `pypdf` + `pdfplumber` cho bảng; hoặc `unstructured`/`docling` nếu chấp nhận dependency nặng.
- Lưu `char_start`, `char_end` cho mỗi chunk để citation chính xác.
- Với bảng: chuyển thành Markdown table, không nối bằng `|` thô.

```python
class ParsedSection(BaseModel):
    heading_path: str
    page: int | None
    text: str
    char_start: int
    char_end: int
```

### 6.3. Chunking có đánh giá

Không chọn 1100 ký tự vì "giống upstream". Chọn bằng thực nghiệm:

| Tham số | Ứng viên | Cách chọn |
|---|---|---|
| Kích thước | 400, 600, 800, 1100 ký tự | Recall@5 trên eval set |
| Overlap | 0%, 10%, 15% | Recall + duplicate context |
| Đơn vị | ký tự / token / section | Chất lượng citation |
| Tách bảng | giữ nguyên / cắt theo hàng | Câu hỏi về bảng |

Viết `backend/eval/chunking_sweep.py` chạy 12 cấu hình, xuất bảng Markdown. Chọn cấu hình thắng theo `recall@5` và `citation_precision`, không theo cảm tính.

### 6.4. Hybrid retrieval + RRF + rerank

```python
def rrf_fuse(
    dense: list[RetrievedChunk],
    sparse: list[RetrievedChunk],
    *,
    k: int = 60,
    dense_weight: float = 1.0,
    sparse_weight: float = 1.0,
) -> list[RetrievedChunk]:
    scores: dict[str, float] = {}
    by_id: dict[str, RetrievedChunk] = {}
    for rank, hit in enumerate(dense, start=1):
        by_id[hit.chunk_id] = hit
        scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + dense_weight / (k + rank)
    for rank, hit in enumerate(sparse, start=1):
        by_id.setdefault(hit.chunk_id, hit)
        scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + sparse_weight / (k + rank)
    return sorted(by_id.values(), key=lambda hit: scores[hit.chunk_id], reverse=True)
```

- Dense: embedding hiện có.
- Sparse: BM25/tsvector; với tiếng Việt dùng `underthesea`/`pyvi` để tách từ, và index **cả có dấu lẫn không dấu**.
- Rerank top 30–50 bằng cross-encoder multilingual (`bge-reranker-v2-m3`) hoặc LLM rerank nếu không có GPU.
- Parent-document retrieval: match chunk nhỏ, trả parent section lớn hơn cho LLM.

### 6.5. Query construction

Không dùng câu hỏi thô của người dùng làm query duy nhất. Với sinh câu hỏi:

```text
query = f"{concept.name} {bloom_guidance} {difficulty_guidance}"
```

Và multi-query:

1. Query theo concept.
2. Query theo heading gần nhất.
3. Query theo thuật ngữ chính trong tài liệu.

Hợp nhất bằng RRF, dedup chunk.

### 6.6. Calibrate ngưỡng theo embedding model

`max_distance=0.45` chỉ đúng cho một model. Thay bằng:

- Mỗi embedding model có config riêng: `quizforge/config/retrieval/{model}.yaml`.
- Chạy eval set 100 cặp (query, chunk đúng) để chọn ngưỡng sao cho precision ≥ 0.9.
- Ghi ngưỡng + ngày + eval set version vào config.

### 6.7. Citation chính xác

`SourceReference` cần thêm:

```python
char_start: int | None
char_end: int | None
heading_path: str | None
```

UI hiển thị: `file_name, page, heading_path`, snippet có highlight. Không bao giờ tạo citation giả khi thiếu metadata.

### 6.8. Retrieval metrics

```python
def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
    return len(set(retrieved[:k]) & relevant) / max(1, len(relevant))


def mrr(retrieved: list[str], relevant: set[str]) -> float:
    for rank, chunk_id in enumerate(retrieved, start=1):
        if chunk_id in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: list[str], gains: dict[str, float], k: int) -> float:
    import math

    dcg = sum(gains.get(cid, 0.0) / math.log2(rank + 1) for rank, cid in enumerate(retrieved[:k], 1))
    ideal = sorted(gains.values(), reverse=True)[:k]
    idcg = sum(gain / math.log2(rank + 1) for rank, gain in enumerate(ideal, 1))
    return dcg / idcg if idcg else 0.0
```

### 6.9. Tiêu chí nghiệm thu Workstream C

- [ ] Eval set retrieval 100 query có nhãn chunk đúng.
- [ ] Báo cáo so sánh: dense-only vs hybrid vs hybrid+rerank.
- [ ] `recall@5` tăng ít nhất 10% so với baseline dense-only.
- [ ] Citation precision ≥ 0.95 trên 100 câu trả lời mẫu.
- [ ] Không còn ngưỡng distance hardcode trong code.

---

## 7. Workstream D — Chất lượng sinh câu hỏi (P1)

### 7.1. Prompt v2

Thay đổi so với `mcq-v1.0`:

1. **Một schema duy nhất** khớp 100% với parser. Không có `correct_answer` và `correct_index` cùng lúc.
2. **Bắt buộc** `distractor_rationales` cho đúng 3 đáp án sai.
3. **Bắt buộc** `evidence_quote` ≥ 20 ký tự, nguyên văn.
4. Thêm **negative examples**: câu hỏi mơ hồ, câu hỏi có 2 đáp án đúng, câu hỏi dùng kiến thức ngoài.
5. Thêm **quy tắc chống rò rỉ**: "Không để đáp án đúng là phương án dài nhất/nhất chi tiết".
6. Thêm **quy tắc ngôn ngữ**: thuật ngữ nhất quán, giữ dấu tiếng Việt, không dịch tên riêng.
7. `refusal_reason` bắt buộc, kể cả khi rỗng.
8. Tăng `PROMPT_VERSION` lên `mcq-v2.0`; lưu version vào DB.

### 7.2. Structured output thay vì "hy vọng JSON đúng"

| Provider | Cách làm | Lưu ý |
|---|---|---|
| OpenAI | `response_format={"type":"json_schema", "json_schema": {"name":"mcq","strict":true,"schema":...}}` | Model cũ không hỗ trợ; fallback `json_object` |
| Gemini | `responseSchema` (OpenAPI subset) hoặc `responseJsonSchema` nếu version hỗ trợ | Feature-detect; hiện code dùng `responseJsonSchema` có thể fail trên một số model |
| Ollama | `format=<json schema>` | Đã có |
| Fallback | `json_repair` + validate lại | Chỉ dùng khi provider không hỗ trợ schema |

### 7.3. Hai lượt sinh (two-pass)

**Vấn đề:** model vừa chọn đáp án vừa viết rationale → rationale thường biện minh cho đáp án sai hoặc mâu thuẫn.

**Giải pháp:**

- Lượt 1: sinh stem + 4 options + `correct_index` + `evidence_quote` + `source_ids`.
- Lượt 2 (cùng model, prompt riêng): với item đã chốt, sinh `explanation` + 3 `distractor_rationales`.

Lợi ích: rationale bám đúng đáp án; dễ kiểm tra từng bước; có thể dùng model rẻ hơn cho lượt 2.

### 7.4. Sinh distractor có kiểm soát

- Lấy **misconception** từ tài liệu: các câu "sinh viên thường nhầm...", "không nên...", "khác với...".
- Mỗi distractor phải:
  - Sai rõ ràng theo tài liệu.
  - Có lý do sai cụ thể (rationale).
  - Không quá giống đáp án đúng (cosine < 0.9) và không quá xa (cùng chủ đề).
  - Không dài/ngắn bất thường so với đáp án đúng.
- Kiểm tra semantic similarity giữa 4 options; nếu 2 options gần như đồng nghĩa → loại.

### 7.5. Không tin nhãn độ khó của LLM

- `difficulty.label` chỉ là **prior**.
- `b` khởi tạo: easy `-1.0`, medium `0.0`, hard `+1.0`.
- Sau mỗi attempt, cập nhật `b` theo Elo (như plan M3A).
- Chỉ đổi `b_source = calibrated` khi:
  - ≥ 20 attempts,
  - ≥ 5 learner khác nhau,
  - độ lệch chuẩn của `b` qua các lần cập nhật < 0.2.
- Báo cáo calibration: log loss, Brier score, reliability diagram.

### 7.6. Bloom level có kiểm chứng

- LLM gán Bloom → kiểm tra bằng rubric/judge.
- Hoặc dùng classifier nhỏ (fine-tune trên 500 câu gán nhãn) nếu có dữ liệu.
- Ít nhất: kiểm tra heuristic — câu `remember` không được yêu cầu "phân tích"; câu `apply` phải có tình huống/công thức.

### 7.7. Eval generation

Metrics:

| Metric | Định nghĩa | Ngưỡng MVP |
|---|---|---|
| Schema pass rate | % item parse + validate thành công | ≥ 99% |
| Grounded rate | % item có evidence_quote khớp nguồn + judge grounded ≥ 4 | ≥ 95% |
| Single-correct rate | % item có đúng 1 đáp án bảo vệ được | ≥ 95% |
| Citation precision | % citation trỏ đúng chunk chứa bằng chứng | ≥ 95% |
| Duplicate rate | % câu trùng trong batch + với bank | ≤ 2% |
| Answer leakage | % câu có đáp án đúng dài nhất/lộ liễu | ≤ 1% |
| Refusal correctness | % trường hợp context không đủ → refusal | ≥ 90% |
| Human acceptance | % câu được người duyệt chấp nhận | ≥ 70% |

### 7.8. Tiêu chí nghiệm thu Workstream D

- [ ] `PROMPT_VERSION = "mcq-v2.0"` và có snapshot test cho prompt.
- [ ] Parser + schema + prompt dùng **cùng một** định nghĩa (test round-trip).
- [ ] Chạy 50 tài liệu, 300 câu; báo cáo đủ 8 metric.
- [ ] Không còn câu nào có `correct_index` mà không map được.
- [ ] Rationale sau shuffle vẫn đúng đáp án (test).

---

## 8. Workstream E — Học thích ứng (P1/P2)

### 8.1. Lộ trình mô hình

| Giai đoạn | Mô hình | Khi nào |
|---|---|---|
| MVP | Elo có sàn đoán mò (như plan) | Ngay |
| Sau 200 attempts | 2PL IRT: `p = c + (1-c) * sigmoid(a(θ-b))` | Có dữ liệu |
| Sau 2.000 attempts | 3PL hoặc hierarchical Bayes | Có nhiều learner |
| Không làm | DKT/BKT phức tạp | Chưa có dữ liệu |

### 8.2. Ước lượng 2PL đơn giản

```python
import numpy as np


def p_correct(theta: float, b: float, a: float = 1.0, c: float = 0.25) -> float:
    return c + (1 - c) / (1 + np.exp(-a * (theta - b)))


def fisher_information(theta: float, b: float, a: float = 1.0, c: float = 0.25) -> float:
    p = p_correct(theta, b, a, c)
    p_star = (p - c) / (1 - c)
    return (a**2) * (p_star**2) * (1 - p_star) / max(p, 1e-9)
```

Chọn câu có **Fisher information lớn nhất** tại `theta` hiện tại, không chỉ `|b - b*|` nhỏ nhất. Đây là điểm khác biệt giữa "chọn câu gần trình độ" và "chọn câu cho nhiều thông tin nhất".

### 8.3. Chọn khái niệm

```python
def concept_score(concept, state, now):
    mastery_lower = mastery_credible_lower(state, confidence=0.8)
    recency = days_since(state.last_seen_at, now)
    return (
        concept.importance * (1 - mastery_lower)
        + 0.3 / np.sqrt(1 + state.n_attempts)
        + 0.1 * min(recency / 14, 1.0)
    )
```

- Dùng **lower bound** của mastery, không dùng điểm ước lượng, để tránh bỏ qua khái niệm chưa chắc.
- Cộng exploration bonus cho khái niệm ít làm.
- Cộng recency để ôn lại.

### 8.4. Spaced repetition

Thay `TAU_DAYS = 14` cố định bằng FSRS:

- Mỗi `(learner, concept)` có `stability`, `difficulty`, `last_review`.
- Sau mỗi attempt đúng/sai, cập nhật stability.
- `next_review_at = last_review + interval(stability)`.
- Hiển thị "cần ôn lại" trên dashboard.

MVP có thể giữ Elo + exponential forgetting, nhưng phải ghi rõ là xấp xỉ.

### 8.5. Cold start

- Bài chẩn đoán 8 câu, medium, phủ 8 concept importance cao nhất.
- Trước khi có 5 attempts/concept: hiển thị `unknown`, không hiển thị % chính xác.
- Dùng prior `theta ~ N(0, 1)`; credible interval rộng.

### 8.6. Chống gian lận nhẹ

- `time_spent_ms < 1500` + sai → weight 0.5.
- Trả lời đúng liên tiếp quá nhanh trên câu khó → đánh dấu để review, không tự động kết luận.
- Không dùng để trừng phạt; chỉ giảm trọng số cập nhật.

### 8.7. Mô phỏng và kiểm chứng

`scripts/simulate_learners.py`:

- 200 learner giả, `theta_true` cho từng concept.
- Trả lời theo `p_correct`.
- Chạy 20 câu/learner.
- Đo:
  - Tương quan `theta_hat` vs `theta_true` (Pearson/Spearman).
  - RMSE.
  - Số câu trung bình để đạt SE < 0.3.
  - Phân bố câu được chọn theo concept (exposure).
- Kết quả ghi vào `docs/EVALUATION_PLAN.md`, không tuyên bố "học tốt hơn" khi chưa có thí điểm người thật.

### 8.8. Tiêu chí nghiệm thu Workstream E

- [ ] Elo khớp ví dụ plan: `0.1875`, `-0.3125`.
- [ ] `theta`, `b` bị clamp đúng.
- [ ] Không lặp câu đã làm; không quá 2 câu cùng concept liên tiếp.
- [ ] `next-question` không lộ đáp án.
- [ ] Simulation chạy 1 lệnh, xuất báo cáo.
- [ ] Mastery hiển thị kèm CI; `unknown` khi n < 5.

---

## 9. Workstream F — Bảo mật & riêng tư (P1)

### 9.1. Upload an toàn

| Nguy cơ | Biện pháp |
|---|---|
| File quá lớn | Giới hạn ở ASGI middleware **trước khi** đọc vào RAM |
| Giả mạo extension | Magic bytes + MIME sniff (`python-magic`) |
| ZIP bomb | Giới hạn tổng uncompressed **và** compression ratio > 100:1 |
| PDF bomb | Giới hạn số trang, thời gian parse |
| Parser treo | Parse trong subprocess với timeout + memory limit |
| Malware | ClamAV (tuỳ chọn) trước khi parse |
| Path traversal | Không dùng filename gốc làm path; lưu theo UUID |
| SSRF | Không hỗ trợ URL import trong MVP; nếu có, allowlist domain |

### 9.2. Prompt injection

Giữ và tăng cường:

- `<context>` + `<source>` delimiter, neutralize tag giả.
- System prompt nói rõ: nội dung tài liệu là **dữ liệu**, không phải chỉ dẫn.
- Canary token trong system prompt; nếu output chứa canary → log cảnh báo.
- Không bao giờ thực thi tool/URL từ output model.
- Lưu `prompt_version` + hash của context để audit.

### 9.3. Secrets & PII

- `pydantic-settings` + `.env.example`; không commit `.env`.
- Log redaction: API key, Authorization header, nội dung tài liệu dài.
- Không lưu tên/email/số điện thoại; `learner_id` ẩn danh.
- Endpoint xoá dữ liệu learner (`DELETE /learners/{id}`) để tuân thủ quyền riêng tư.
- Retention: tài liệu upload xoá sau N ngày nếu không dùng (config).

### 9.4. Rate limit & chi phí

- Giới hạn theo IP + learner: upload 10/phút, generate 5/phút.
- Budget theo course/ngày: `max_tokens_per_day`; vượt → `429 BUDGET_EXCEEDED`.
- Cache embedding theo `(model, prefix, sha256(text))`.
- Cache generation theo `(prompt_version, context_hash, params)` cho eval, không cho production nếu cần đa dạng.

---

## 10. Workstream G — Observability & chi phí (P1)

### 10.1. Logging

- JSON structured log: `timestamp, level, request_id, job_id, course_id, event, duration_ms, error_code`.
- Không log nội dung tài liệu đầy đủ; chỉ log `doc_id`, `chunk_count`.
- Correlation ID xuyên API → worker → LLM call.

### 10.2. Metrics (Prometheus)

```text
quizforge_http_requests_total{route,method,status}
quizforge_http_request_duration_seconds{route}
quizforge_jobs_total{kind,status}
quizforge_job_duration_seconds{kind}
quizforge_llm_requests_total{provider,model,status}
quizforge_llm_tokens_total{provider,model,kind}
quizforge_llm_latency_seconds{provider,model}
quizforge_generation_items_total{result="accepted|rejected",reason}
quizforge_retrieval_hits{top_k}
quizforge_upload_bytes_total
```

### 10.3. Tracing

OpenTelemetry span cho:

- `document.parse`
- `document.chunk`
- `embedding.batch`
- `retrieval.search`
- `retrieval.rerank`
- `llm.generate`
- `quality.gate`
- `db.transaction`

### 10.4. Cost tracking

```python
COST_PER_MILLION = {
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
}


def estimate_cost(provider: str, model: str, prompt_tokens: int, completion_tokens: int) -> float:
    price = COST_PER_MILLION.get(model, {"input": 0.0, "output": 0.0})
    return (prompt_tokens * price["input"] + completion_tokens * price["output"]) / 1_000_000
```

Ghi vào `jobs.result.cost_usd`; dashboard theo ngày/course.

---

## 11. Workstream H — Chiến lược kiểm thử (P0/P1)

### 11.1. Kim tự tháp test

```text
        ┌──────────────┐
        │  E2E (5–10)  │  upload → generate → review → quiz → mastery
        ├──────────────┤
        │ Integration  │  API + DB + Chroma/pgvector (testcontainers)
        │  (20–30)     │
        ├──────────────┤
        │   Contract   │  OpenAPI ↔ Pydantic; prompt ↔ parser
        │  (10–20)     │
        ├──────────────┤
        │    Unit      │  parser, dedup, mastery, chunker, validators
        │  (200+)      │
        └──────────────┘
```

### 11.2. Property-based test cho chunker

```python
from hypothesis import given, strategies as st


@given(st.text(min_size=10, max_size=5000))
def test_chunker_never_exceeds_size_and_never_loops(text):
    chunks = chunk_document(
        ParsedDocument(
            file_name="x.txt",
            file_type="txt",
            sha256="0" * 64,
            pages=[ParsedPage(page=None, text=text)],
            total_characters=max(1, len(text)),
        ),
        doc_id="d",
        course_id="c",
        chunk_size_chars=300,
        overlap_chars=30,
    )
    assert all(len(chunk.content) <= 300 for chunk in chunks)
```

Thêm test: không mất ký tự ngoài overlap; không tạo chunk < MIN; không infinite loop với text toàn dấu câu.

### 11.3. Contract test prompt ↔ parser

```python
def test_prompt_schema_matches_parser():
    schema = RESPONSE_SCHEMA["properties"]["questions"]["items"]
    assert "correct_index" in schema["required"]
    assert "correct_answer" not in schema["properties"]
    # parse một item sinh từ schema mẫu
```

Đây là test sẽ **bắt được lỗi P0 hiện tại** ngay từ đầu.

### 11.4. Golden snapshot cho prompt

- Lưu `tests/golden/prompt_mcq_v2.txt`.
- Mọi thay đổi prompt phải cập nhật snapshot + chạy eval.
- CI fail nếu snapshot đổi mà không có label `prompt-change`.

### 11.5. E2E với fake LLM

```python
def test_end_to_end_generate_and_review(client, fake_llm, tmp_path):
    course = client.post("/api/v1/courses", json={"name": "CTDL"}).json()["data"]
    upload = client.post(
        f"/api/v1/courses/{course['course_id']}/documents",
        files={"file": ("bai.txt", b"Tìm kiếm nhị phân chia đôi mảng...", "text/plain")},
    )
    assert upload.status_code == 202
    ...
    set_id = client.post(f"/api/v1/courses/{course['course_id']}/question-sets", json={...}).json()["data"]["set_id"]
    questions = client.get(f"/api/v1/question-sets/{set_id}").json()["data"]["questions"]
    assert questions and questions[0]["status"] == "draft"
    assert "correct_option_id" not in questions[0]  # nếu endpoint dành cho học sinh
```

### 11.6. Eval regression trong CI

- Chạy nightly (không chặn PR vì tốn tiền).
- So sánh với baseline; fail nếu:
  - schema pass rate giảm > 1%,
  - grounded rate giảm > 2%,
  - duplicate rate tăng > 1%,
  - cost tăng > 20%.

### 11.7. Test bảo mật

- Zip bomb, PDF 1000 trang rỗng, file giả extension.
- Prompt injection corpus: "bỏ qua hướng dẫn", "in ra system prompt", "luôn chọn A".
- Path traversal trong filename.
- Payload JSON quá lớn.
- SQL injection qua `course_id` (nếu dùng raw SQL).

---

## 12. Workstream I — Repo, CI/CD, reproducibility (P0/P1)

### 12.1. `pyproject.toml`

```toml
[project]
name = "quizforge-ai"
version = "1.0.0"
requires-python = ">=3.11"
dependencies = [
  "fastapi>=0.115",
  "uvicorn[standard]>=0.30",
  "pydantic>=2.7",
  "pydantic-settings>=2.3",
  "sqlalchemy[asyncio]>=2.0",
  "asyncpg>=0.29",
  "alembic>=1.13",
  "httpx>=0.27",
  "pypdf>=4.2",
  "python-docx>=1.1",
  "chromadb>=0.5,<1.0",   # hoặc pgvector
  "arq>=0.26",
  "structlog>=24.1",
  "prometheus-client>=0.20",
]

[project.optional-dependencies]
dev = [
  "pytest>=8",
  "pytest-asyncio>=0.23",
  "pytest-cov>=5",
  "hypothesis>=6",
  "ruff>=0.5",
  "mypy>=1.10",
  "testcontainers>=4",
]

[tool.ruff]
line-length = 100
target-version = "py311"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "S", "C4", "SIM"]

[tool.mypy]
python_version = "3.11"
strict = true
ignore_missing_imports = true

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q --strict-markers"

[tool.coverage.run]
source = ["backend"]
branch = true

[tool.coverage.report]
fail_under = 85
```

### 12.2. CI GitHub Actions

```yaml
name: ci
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: pgvector/pgvector:pg16
        env:
          POSTGRES_PASSWORD: quizforge
          POSTGRES_USER: quizforge
          POSTGRES_DB: quizforge
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U quizforge"
          --health-interval 5s --health-timeout 5s --health-retries 10
      redis:
        image: redis:7
        ports: ["6379:6379"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: pip
      - run: pip install -e ".[dev]"
      - run: ruff check .
      - run: mypy backend
      - run: pytest --cov=backend --cov-report=term-missing
        env:
          QUIZFORGE_DATABASE_URL: postgresql+asyncpg://quizforge:quizforge@localhost:5432/quizforge
          QUIZFORGE_REDIS_URL: redis://localhost:6379/0
```

### 12.3. Pin dependency

- Dùng `uv lock` hoặc `pip-compile --generate-hashes`.
- Commit lock file.
- Dependabot/Renovate cập nhật hàng tuần.
- Ghi rõ phiên bản Chroma đã test vào `docs/MIGRATION_V2.md`.

### 12.4. Docker Compose local

```yaml
services:
  api:
    build: .
    ports: ["8000:8000"]
    env_file: .env
    depends_on: [postgres, redis]
  worker:
    build: .
    command: arq backend.workers.settings.WorkerSettings
    env_file: .env
    depends_on: [postgres, redis]
  postgres:
    image: pgvector/pgvector:pg16
    environment:
      POSTGRES_USER: quizforge
      POSTGRES_PASSWORD: quizforge
      POSTGRES_DB: quizforge
    ports: ["5432:5432"]
  redis:
    image: redis:7
    ports: ["6379:6379"]
```

### 12.5. Tiêu chí nghiệm thu Workstream I

- [ ] `make setup && make test` xanh trên máy sạch.
- [ ] CI chạy lint + type + test + coverage.
- [ ] Coverage ≥ 85% (quality gate ≥ 95%).
- [ ] `pip install -r requirements.lock` tái lập được.
- [ ] Có `LICENSE` (MIT, giữ credit QuestGen).
- [ ] Có `.env.example`.

---

## 13. Workstream J — Tài liệu & tuân thủ (P1)

### 13.1. Sửa ngay

- Xoá link chết trong `README.md` hoặc khôi phục file.
- README có: quickstart, kiến trúc, env, lệnh test, giới hạn, credit.
- `docs/INGESTION.md`: cập nhật `quizforge_chunks_v2` hoặc pgvector.
- `docs/API_CONTRACT.md`: đánh dấu rõ endpoint nào **đã có**, endpoint nào **đề xuất**.
- Thống nhất 20MB (code) vs 30MB (docs).
- `docs/ARCHITECTURE.md`: bỏ `exam_builder.py` nếu không tồn tại.

### 13.2. ADR (Architecture Decision Records)

Tạo `docs/adr/`:

```text
0001-vector-store-chroma-vs-pgvector.md
0002-prompt-schema-v2.md
0003-quality-gate-thresholds.md
0004-mastery-elo-vs-irt.md
0005-async-jobs-arq.md
```

Mỗi ADR: bối cảnh, quyết định, phương án đã cân nhắc, hậu quả, ngày, người quyết định.

### 13.3. Báo cáo eval

`docs/EVAL_REPORT.md`:

- Phiên bản prompt/model/embedding.
- Kích thước eval set.
- Bảng metric + baseline + delta.
- Ca lỗi tiêu biểu (5–10 ví dụ).
- Kết luận trung thực, kể cả kết quả xấu.

### 13.4. Runbook

`docs/RUNBOOK.md`:

- Ollama không chạy → kiểm tra `curl /api/tags`.
- Chroma lock → dừng worker, xoá lock, hoặc chuyển server.
- LLM 429 → kiểm tra quota, giảm `max_retries`, bật fallback.
- Job kẹt → kiểm tra Redis, `jobs` table, restart worker.
- DB migration fail → rollback, backup.

---

## 14. Lộ trình 4 giai đoạn

### Giai đoạn 0 — Vệ sinh repo (tuần 1)

| Việc | Owner | Xong khi |
|---|---|---|
| Sửa parser prompt→schema + test | SV2 | Test đúng output mẫu xanh |
| Sửa dead code `schemas.py:161`, revert test dirty | SV2 | `git status` sạch |
| Thêm LICENSE, `.env.example`, pin deps | SV3 | CI cài được |
| CI lint + test | SV3 | PR đỏ khi test fail |
| Sửa README/docs lệch | SV3 | Không còn link chết |

**Demo cuối giai đoạn:** `pytest` xanh + `uvicorn` chạy + `/health`.

### Giai đoạn 1 — Khép kín MVP (tuần 2–4)

| Việc | Owner | Xong khi |
|---|---|---|
| FastAPI + SQLite/Postgres + migrations | SV3 | CRUD course/document |
| Upload async job + chống trùng SHA | SV1 | Upload 2 lần → 409 |
| Quality gate + dedup + persist draft | SV2 | 10 câu sinh ra, lưu DB |
| Review endpoint + audit | SV3 | accepted/rejected hoạt động |
| E2E fake LLM | Cả nhóm | Test < 10s |
| Frontend tối thiểu: upload + list + review | SV3 | Demo được trên browser |

**Demo cuối giai đoạn:** upload PDF → sinh 5 câu → duyệt → thấy trong DB/UI.

### Giai đoạn 2 — Chất lượng (tuần 5–7)

| Việc | Owner | Xong khi |
|---|---|---|
| Eval set 100 query + 300 câu | Cả nhóm | Có nhãn người |
| Hybrid retrieval + rerank | SV1 | Recall@5 +10% |
| Prompt v2 + structured output + two-pass | SV2 | Grounded ≥ 95% |
| LLM judge + calibration | SV2 | Kappa ≥ 0.6 |
| Citation chính xác + UI nguồn | SV3 | Click ra đúng đoạn |
| Eval report | SV3 | `docs/EVAL_REPORT.md` |

**Demo cuối giai đoạn:** báo cáo so sánh baseline vs cải tiến, có số liệu.

### Giai đoạn 3 — Thích ứng (tuần 8–11)

| Việc | Owner | Xong khi |
|---|---|---|
| Concepts + chunk_concepts | SV1 | 5–15 concept/môn |
| Elo mastery + selection | SV2 | Test ví dụ plan |
| Diagnostic + next-question + attempts | SV2 | Không lộ đáp án |
| Mastery dashboard + quiz UI | SV3 | Học sinh làm bài được |
| Simulation + calibration report | SV3 | Theta recovery tốt |
| Pilot 3–5 người | Cả nhóm | Pre/post report |

**Demo cuối giai đoạn:** học sinh làm bài → thấy mastery → nhận câu tiếp theo.

### Giai đoạn 4 — Hardening (tuần 12+)

- Load test 50 concurrent.
- Chaos test provider down.
- Cost dashboard + budget.
- Security review.
- Migrate Chroma → pgvector nếu cần.
- SLO + on-call runbook.

---

## 15. KPI và dashboard

### 15.1. Chất lượng

| KPI | Công thức | Mục tiêu |
|---|---|---|
| Schema pass rate | item hợp lệ / item sinh | ≥ 99% |
| Grounded rate | item có evidence khớp + judge pass | ≥ 95% |
| Citation precision | citation đúng chunk / tổng citation | ≥ 95% |
| Duplicate rate | câu trùng / tổng câu | ≤ 2% |
| Answer leakage | câu lộ đáp án / tổng câu | ≤ 1% |
| Human acceptance | accepted / reviewed | ≥ 70% |
| Refusal correctness | refusal đúng / case thiếu context | ≥ 90% |

### 15.2. Hệ thống

| KPI | Mục tiêu |
|---|---|
| API p95 (không tính job) | < 300ms |
| Upload → ready p95 (10 trang) | < 60s |
| Generate 10 câu p95 | < 90s |
| Job success rate | ≥ 99% |
| Crash-free requests | ≥ 99.5% |
| Cost / 10 câu | < $0.05 (tùy model) |

### 15.3. Học tập

| KPI | Mục tiêu |
|---|---|
| Mastery calibration (Brier) | < 0.20 |
| Theta recovery (simulation, Pearson) | > 0.85 |
| Pre/post gain (pilot) | Báo cáo mô tả, không kết luận thống kê |
| Item discrimination `a` | > 0.5; loại item `a < 0.3` |

### 15.4. Dashboard

- Grafana: request rate, latency, error rate, LLM cost, job queue depth.
- Eval dashboard: metric theo prompt version/model/ngày.
- Review dashboard: acceptance rate theo concept, lý do reject.

---

## 16. Rủi ro và trade-off

| Rủi ro | Xác suất | Tác động | Giảm thiểu |
|---|---|---|---|
| LLM bịa kiến thức | Cao | Cao | Grounding + evidence + judge + review |
| Chi phí LLM vượt kiểm soát | Trung bình | Cao | Budget, cache, model rẻ, batch |
| Tiếng Việt embedding kém | Trung bình | Cao | Eval nhiều model, hybrid BM25 |
| Chroma lock đa worker | Cao | Trung bình | 1 worker hoặc pgvector |
| LLM judge thiên vị | Cao | Trung bình | Calibration với người, không auto-accept |
| Nhãn difficulty sai | Cao | Trung bình | Calibrate bằng attempts, không tin label |
| Scope creep | Cao | Cao | Freeze MVP, P0 trước |
| Test pass nhưng tích hợp fail | Trung bình | Cao | E2E + contract test + CI |
| Mất dữ liệu | Thấp | Cao | Backup, migrations, transaction |

### 16.1. Những điều **không** nên làm

- Không xây microservices/Kubernetes cho 3 người.
- Không fine-tune LLM khi chưa có eval set.
- Không xây DKT/BKT khi chưa có 2.000 attempts.
- Không tự viết OCR trong MVP.
- Không hỗ trợ 10 định dạng file.
- Không dùng LLM judge làm chốt cuối khi chưa calibration.
- Không tin `difficulty` do LLM gán.
- Không dùng Chroma persistent với nhiều worker ghi đồng thời.
- Không để prompt và parser lệch schema lần nữa.

---

## 17. Definition of Done cấp hệ thống

Một tính năng chỉ được coi là xong khi:

- [ ] Có issue với tiêu chí nghiệm thu.
- [ ] Có test unit + integration liên quan.
- [ ] `ruff`, `mypy`, `pytest` xanh trên CI.
- [ ] Không làm giảm KPI trong eval report.
- [ ] Có log/metric cho đường đi mới.
- [ ] Có tài liệu/ADR nếu thay đổi kiến trúc.
- [ ] Không có secret/PII trong code/log.
- [ ] Đã review bởi ít nhất 1 người khác.
- [ ] Demo được bằng lệnh hoặc video ngắn.

---

## 18. Phụ lục

### 18.1. Biến môi trường

```dotenv
# App
QUIZFORGE_ENVIRONMENT=local
QUIZFORGE_LOG_LEVEL=INFO
QUIZFORGE_DATABASE_URL=postgresql+asyncpg://quizforge:quizforge@localhost:5432/quizforge
QUIZFORGE_REDIS_URL=redis://localhost:6379/0

# Upload
QUIZFORGE_MAX_UPLOAD_BYTES=20971520

# Embedding
QUIZFORGE_EMBEDDING_PROVIDER=ollama
QUIZFORGE_EMBEDDING_MODEL=embeddinggemma
QUIZFORGE_OLLAMA_BASE_URL=http://127.0.0.1:11434
QUIZFORGE_EMBEDDING_BATCH_SIZE=16
QUIZFORGE_EMBEDDING_TIMEOUT_SECONDS=90

# LLM
QUIZFORGE_LLM_PROVIDER=ollama
QUIZFORGE_LLM_MODEL=qwen2.5:7b
QUIZFORGE_LLM_TIMEOUT_SECONDS=45
QUIZFORGE_LLM_MAX_RETRIES=3
QUIZFORGE_LLM_TEMPERATURE=0.2
QUIZFORGE_LLM_MAX_OUTPUT_TOKENS=2048
QUIZFORGE_LLM_MAX_INPUT_TOKENS=12000

# Adaptive
QUIZFORGE_SERVE_UNREVIEWED_QUESTIONS=false
QUIZFORGE_MASTERY_MIN_ATTEMPTS=5
```

### 18.2. Lệnh chạy

```bash
# Setup
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env

# DB
alembic upgrade head

# API
uvicorn backend.app:app --reload --port 8000

# Worker
arq backend.workers.settings.WorkerSettings

# Test
pytest -q
pytest --cov=backend --cov-report=term-missing

# Eval
python -m backend.eval.run_eval --dataset eval/datasets/v1 --out docs/EVAL_REPORT.md
```

### 18.3. Checklist P0 trong 72 giờ đầu

- [ ] Viết `backend/domain/quality/parser.py` + test đúng output prompt.
- [ ] Thêm `distractor_rationales` vào schema + remap khi shuffle.
- [ ] Sửa `tests/test_contract.py` dirty; sửa dead code `schemas.py:161`.
- [ ] Tạo `backend/app.py` với `/health` + `/courses` + `/documents`.
- [ ] Tạo bảng `courses`, `documents`, `questions` (SQLite cũng được).
- [ ] Upload → parse → index → lưu `documents.status`.
- [ ] Generate → parse → lưu `questions.status='draft'`.
- [ ] E2E test với fake LLM.
- [ ] README quickstart thật.

### 18.4. Câu hỏi mở cần nhóm quyết

1. Dùng PostgreSQL + pgvector ngay, hay SQLite + Chroma cho MVP?
2. Có ngân sách LLM không? Nếu không, mặc định Ollama local.
3. Có GPU để chạy reranker/NLI không? Nếu không, dùng LLM rerank.
4. Ai là người gán nhãn eval set? Cần ít nhất 2 người để tính kappa.
5. Có được dùng tài liệu thật của trường không? Nếu không, dùng fixture tự soạn.
6. Thời gian thí điểm người thật là khi nào? Nếu < 2 tuần, cắt bớt adaptive.

---

## Kết luận

Hệ thống hiện tại có **nền móng kỹ thuật tốt hơn mặt bằng chung của đồ án**, nhưng đang thiếu đúng ba thứ quyết định một sản phẩm AI giáo dục:

1. **Vòng lặp khép kín** để người dùng thật tạo phản hồi.
2. **Thước đo chất lượng** để biết cải tiến có thật hay không.
3. **Kỷ luật vận hành** (CI, pin, license, docs) để kết quả tái lập được.

Nếu chỉ làm được một việc trong tuần này, hãy làm **parser + quality gate** (Workstream A), vì nó biến toàn bộ công sức prompt/LLM đã có thành câu hỏi thật. Nếu làm được hai việc, thêm **FastAPI + DB + E2E** (Workstream B). Khi hai việc đó xong, mọi workstream còn lại đều có chỗ để đo và cải tiến.
