"""
Pydantic Schemas and Contract Adapters for QuizForge-AI.
Milestone: M1 (API Contract & Schema Mapping - Enhanced with Bloom's Taxonomy)

This module defines:
1. Target Question Schema: Standard MCQ schema used by QuizForge-AI,
   incorporating Bloom's Cognitive Taxonomy and Difficulty Levels.
2. Adapter functions between QuestGen-AI-Agent format and the target format
   (``questgen_to_target_schema`` and the lossy reverse ``target_to_questgen``).
3. Hand-off schemas between ingestion, retrieval and generation.
4. Learner-model schemas (attempts, concept mastery) for adaptive quizzes.

Pure parsing rules live in ``backend.mcq_parsing`` so they can be tested
without Pydantic.
"""

import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from backend.mcq_parsing import (
    OPTION_LABELS,
    canon_text,
    has_positional_option,
    make_snippet,
    resolve_correct_index,
    shuffled_order,
    strip_option_labels,
)

logger = logging.getLogger(__name__)

MIN_QUESTION_CHARS = 10
MIN_EXPLANATION_CHARS = 10

# One prompt asks for at most this many questions (see backend.prompts).
# Kept in the contract module so request schemas and the prompt agree.
MAX_QUESTIONS_PER_REQUEST = 10


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_option_id(value: Any) -> Any:
    """Normalize " b " -> "B" *at parse time* so stored values are canonical.

    Non-strings are returned untouched so Pydantic reports a clear type error.
    """
    if isinstance(value, str):
        return value.strip().upper()
    return value


# "A" | "B" | "C" | "D", normalized before validation.
OptionId = Annotated[Literal["A", "B", "C", "D"], BeforeValidator(_normalize_option_id)]

def _normalize_correct_option_id(value: Any) -> Any:
    """Normalize and validate the answer key with a domain-specific message.

    Keeping the underlying ``Literal`` preserves the A-D enum in the generated
    JSON schema; the pre-validator only improves the error text for callers that
    pass an unknown ID (for example an LLM writing ``"E"``).
    """
    normalized = _normalize_option_id(value)
    if isinstance(normalized, str) and normalized not in OPTION_LABELS:
        raise ValueError(
            f"correct_option_id '{normalized}' does not match any option ID {list(OPTION_LABELS)}"
        )
    return normalized


# Same JSON-schema contract as `OptionId`, but with a clearer error message.
CorrectOptionId = Annotated[
    Literal["A", "B", "C", "D"],
    BeforeValidator(_normalize_correct_option_id),
]


class QuestionStatus(str, Enum):
    DRAFT = "draft"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class BloomLevel(str, Enum):
    REMEMBER = "remember"       # Nhận biết / Ghi nhớ
    UNDERSTAND = "understand"   # Thông hiểu
    APPLY = "apply"             # Vận dụng
    ANALYZE = "analyze"         # Phân tích
    EVALUATE = "evaluate"       # Đánh giá
    CREATE = "create"           # Sáng tạo


class DifficultyLevel(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class OptionItem(BaseModel):
    id: OptionId = Field(description="Option identifier: 'A', 'B', 'C' or 'D' (normalized)")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = Field(
        description="Option display text"
    )


class DistractorRationale(BaseModel):
    """Why a learner might choose a specific wrong option, and why it is wrong.

    Keyed by option ID (not list position) so ``shuffle_options`` can remap it
    together with ``correct_option_id`` without mixing up rationales.
    """

    option_id: OptionId = Field(description="ID of the wrong option this rationale explains")
    rationale: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1)
    ] = Field(description="Misconception behind this distractor and why it is incorrect")


class SourceReference(BaseModel):
    doc_id: str = Field(description="Associated document ID")
    file_name: str = Field(description="Original file name")
    page: Optional[int] = Field(default=None, description="Page number if available, otherwise null")
    snippet: str = Field(description="Relevant extracted text segment")
    chunk_id: Optional[str] = Field(
        default=None,
        description="ID of the DocumentChunk this reference was taken from, if known",
    )


class TargetMCQuestion(BaseModel):
    # Re-run validators on assignment so `q.status = ACCEPTED` cannot bypass
    # the "accepted questions need a source" rule.
    model_config = ConfigDict(validate_assignment=True)

    id: str = Field(description="Unique question identifier")
    course_id: str = Field(description="Target course ID")
    type: Literal["mcq"] = Field(default="mcq", description="Question type, always 'mcq'")
    difficulty: DifficultyLevel = Field(
        default=DifficultyLevel.MEDIUM,
        description="Difficulty level of the question ('easy', 'medium', 'hard')",
    )
    bloom_level: BloomLevel = Field(
        default=BloomLevel.UNDERSTAND,
        description="Bloom's cognitive taxonomy level: remember, understand, apply, analyze, evaluate, create",
    )
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=MIN_QUESTION_CHARS)
    ] = Field(description="The main question prompt (stem)")
    options: list[OptionItem] = Field(
        min_length=4,
        max_length=4,
        description="Exactly 4 unique options (A, B, C, D)",
    )
    correct_option_id: CorrectOptionId = Field(
        description="ID of the correct option: 'A', 'B', 'C' or 'D'"
    )
    explanation: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=MIN_EXPLANATION_CHARS)
    ] = Field(description="Clear rationale explaining the correct answer")
    distractor_rationales: list[DistractorRationale] = Field(
        default_factory=list,
        description=(
            "Optional per-distractor rationales; when present, exactly one for "
            "each of the three wrong options"
        ),
    )
    evidence_quote: Optional[str] = Field(
        default=None,
        description="Verbatim quote from a cited source that supports the answer",
    )
    source_refs: list[SourceReference] = Field(
        default_factory=list,
        description="Evidence excerpts supporting the question (required once ACCEPTED)",
    )
    status: QuestionStatus = Field(
        default=QuestionStatus.DRAFT,
        description="Review status of the question",
    )
    # --- provenance / adaptivity metadata (all optional) ---
    concept_ids: list[str] = Field(
        default_factory=list, description="Concepts this question assesses"
    )
    generator_model: Optional[str] = Field(default=None, description="Model that wrote the question")
    prompt_version: Optional[str] = Field(default=None, description="Prompt template version")
    created_at: datetime = Field(default_factory=_utcnow)

    @model_validator(mode="after")
    def validate_mcq_integrity(self):
        # 1. Exactly 4 unique option IDs (IDs are already limited to A-D).
        option_ids = [opt.id for opt in self.options]
        if len(set(option_ids)) != 4:
            raise ValueError("MCQ must have exactly 4 unique option IDs (A, B, C, D)")

        # 2. Option texts must be unique (NFC + whitespace + case insensitive).
        option_texts = [canon_text(opt.text) for opt in self.options]
        if len(set(option_texts)) != 4:
            raise ValueError("All 4 option texts must be unique")

        # 3. correct_option_id must reference one of the options.
        if self.correct_option_id not in option_ids:
            raise ValueError(
                f"correct_option_id '{self.correct_option_id}' does not match any option ID {option_ids}"
            )

        # 4. Distractor rationales, when present, must cover every wrong option
        #    exactly once. Keying them by option ID (instead of list position)
        #    lets `shuffle_options` remap them atomically with the answer key.
        rationale_ids = [item.option_id for item in self.distractor_rationales]
        if len(set(rationale_ids)) != len(rationale_ids):
            raise ValueError("distractor_rationales must not repeat an option ID")
        if self.correct_option_id in rationale_ids:
            raise ValueError("distractor_rationales must not target the correct option")
        if rationale_ids:
            expected = {
                option_id for option_id in option_ids if option_id != self.correct_option_id
            }
            if set(rationale_ids) != expected:
                raise ValueError(
                    "distractor_rationales must cover every wrong option exactly once: "
                    f"expected {sorted(expected)}, got {sorted(set(rationale_ids))}"
                )

        # 5. A question can only be accepted if it cites real evidence.
        if self.status == QuestionStatus.ACCEPTED and not any(
            ref.snippet.strip() for ref in self.source_refs
        ):
            raise ValueError(
                "An ACCEPTED question needs at least one source_ref with a non-empty snippet"
            )
        return self


# ==============================================================================
# Adapter Functions: QuestGen <--> Target Schema
# ==============================================================================

_BLOOM_ALIASES: dict[str, BloomLevel] = {
    "analyse": BloomLevel.ANALYZE,
    "nhận biết": BloomLevel.REMEMBER,
    "ghi nhớ": BloomLevel.REMEMBER,
    "thông hiểu": BloomLevel.UNDERSTAND,
    "vận dụng": BloomLevel.APPLY,
    "phân tích": BloomLevel.ANALYZE,
    "đánh giá": BloomLevel.EVALUATE,
    "sáng tạo": BloomLevel.CREATE,
}

_DIFFICULTY_ALIASES: dict[str, DifficultyLevel] = {
    "moderate": DifficultyLevel.MEDIUM,
    "complex": DifficultyLevel.HARD,
    "dễ": DifficultyLevel.EASY,
    "trung bình": DifficultyLevel.MEDIUM,
    "khó": DifficultyLevel.HARD,
}

_STATUS_ALIASES: dict[str, QuestionStatus] = {
    "pending": QuestionStatus.DRAFT,
    "draft": QuestionStatus.DRAFT,
    "approved": QuestionStatus.ACCEPTED,
    "accepted": QuestionStatus.ACCEPTED,
    "rejected": QuestionStatus.REJECTED,
}


def _coerce_label(
    value: Any,
    enum_cls: type[Enum],
    aliases: dict[str, Enum],
    default: Enum,
    field_name: str,
    strict: bool,
) -> Enum:
    """Map a raw label to an enum member.

    Unknown labels fall back to ``default`` *with a warning* (or raise when
    ``strict``) instead of silently skewing adaptive selection.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    if isinstance(value, enum_cls):
        return value
    key = canon_text(str(value))
    try:
        return enum_cls(key)
    except ValueError:
        pass
    if key in aliases:
        return aliases[key]
    message = f"Unknown {field_name} {value!r}; expected one of {[m.value for m in enum_cls]}"
    if strict:
        raise ValueError(message)
    logger.warning("%s. Falling back to %r.", message, default.value)
    return default


def _coerce_option_id(value: Any, field_name: str) -> str:
    """Normalize an option letter and reject anything outside A-D."""
    label = str(value).strip().upper()
    if label not in OPTION_LABELS:
        raise ValueError(f"{field_name} must be one of {list(OPTION_LABELS)}, got {value!r}")
    return label


def _coerce_option_index(value: Any, field_name: str) -> int:
    """Accept a JSON integer or digit string in 0-3; reject bools and floats."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be an integer between 0 and 3, got {value!r}")
    if isinstance(value, int):
        index = value
    elif isinstance(value, str) and value.strip().isdigit():
        index = int(value.strip())
    else:
        raise ValueError(f"{field_name} must be an integer between 0 and 3, got {value!r}")
    if not 0 <= index < len(OPTION_LABELS):
        raise ValueError(f"{field_name} must be between 0 and 3, got {value!r}")
    return index


def _resolve_correct_index(questgen_data: dict[str, Any], option_texts: list[str]) -> int:
    """Resolve the answer key from the prompt contract or the legacy QuestGen shape.

    Accepts ``correct_option_id`` (the M3.P prompt), ``correct_index`` (older
    prompt revisions), and ``correct_answer`` (QuestGen's letter/text form).
    If more than one is supplied, they must agree; guessing would hide a broken
    generation contract.
    """
    candidates: list[tuple[str, int]] = []

    raw_id = questgen_data.get("correct_option_id")
    if raw_id is not None and str(raw_id).strip():
        candidates.append(
            ("correct_option_id", OPTION_LABELS.index(_coerce_option_id(raw_id, "correct_option_id")))
        )

    raw_index = questgen_data.get("correct_index")
    if raw_index is not None:
        candidates.append(("correct_index", _coerce_option_index(raw_index, "correct_index")))

    raw_answer = questgen_data.get("correct_answer")
    if raw_answer is not None and str(raw_answer).strip():
        answer_index = resolve_correct_index(raw_answer, option_texts)
        if answer_index is None:
            raise ValueError(
                f"correct_answer {raw_answer!r} not found in options: {option_texts}"
            )
        candidates.append(("correct_answer", answer_index))

    if not candidates:
        raise ValueError(
            "QuestGen data must include 'correct_option_id', 'correct_index' or 'correct_answer'"
        )

    values = {index for _, index in candidates}
    if len(values) > 1:
        detail = ", ".join(f"{name}={index}" for name, index in candidates)
        raise ValueError(f"Conflicting correct-answer fields: {detail}")
    return candidates[0][1]


def _coerce_distractor_rationales(
    raw_rationales: Any, correct_index: int
) -> list[DistractorRationale]:
    """Parse prompt/legacy rationales into ID-keyed objects.

    Prompt output uses ``option_id``; older data may use ``option_index``. When
    rationales are present they must cover all three wrong options exactly once,
    otherwise a downstream UI cannot explain every distractor.
    """
    if raw_rationales is None:
        return []
    if not isinstance(raw_rationales, (list, tuple)):
        raise ValueError("distractor_rationales must be a list")

    parsed: list[DistractorRationale] = []
    seen: set[str] = set()
    for item in raw_rationales:
        if not isinstance(item, dict):
            raise ValueError(f"Each distractor rationale must be an object, got {item!r}")

        raw_id = item.get("option_id")
        raw_index = item.get("option_index")
        if raw_id is not None and str(raw_id).strip():
            option_id = _coerce_option_id(raw_id, "distractor option_id")
        elif raw_index is not None:
            option_id = OPTION_LABELS[_coerce_option_index(raw_index, "distractor option_index")]
        else:
            raise ValueError("Each distractor rationale needs 'option_id' or 'option_index'")

        if option_id == OPTION_LABELS[correct_index]:
            raise ValueError(f"Distractor rationale cannot target the correct option {option_id}")
        if option_id in seen:
            raise ValueError(f"Duplicate distractor rationale for option {option_id}")

        rationale = str(item.get("rationale") or "").strip()
        if not rationale:
            raise ValueError(f"Distractor rationale for option {option_id} cannot be empty")

        seen.add(option_id)
        parsed.append(DistractorRationale(option_id=option_id, rationale=rationale))

    if parsed and len(parsed) != 3:
        raise ValueError(f"distractor_rationales must have exactly 3 entries, got {len(parsed)}")
    expected = {OPTION_LABELS[i] for i in range(len(OPTION_LABELS)) if i != correct_index}
    if parsed and seen != expected:
        raise ValueError(
            f"distractor_rationales must cover {sorted(expected)}, got {sorted(seen)}"
        )
    return parsed


def questgen_to_target_schema(
    questgen_data: dict[str, Any],
    question_id: str,
    course_id: str,
    source_lookup: Optional[dict[str, dict]] = None,
    status: str = "draft",
    bloom_level: Optional[str] = None,
    difficulty: Optional[str] = None,
    *,
    strict_sources: bool = True,
    strict_labels: bool = False,
    shuffle: bool = True,
    concept_ids: Optional[list[str]] = None,
    generator_model: Optional[str] = None,
    prompt_version: Optional[str] = None,
) -> TargetMCQuestion:
    """Transform QuestGen/LLM output into a ``TargetMCQuestion``.

    - The answer key may be ``correct_option_id`` (M3.P prompt), ``correct_index``
      (older prompt revisions), or ``correct_answer`` (QuestGen's letter/text
      form). If several are supplied they must agree.
    - ``distractor_rationales`` may use ``option_id`` (M3.P prompt) or the legacy
      ``option_index``; when present they must cover all three wrong options.
    - Option texts that all start with "A. ", "B. " ... are stripped of them.
    - Unknown ``source_ids`` raise when ``strict_sources`` (default); otherwise
      they are logged and skipped.
    - Unknown Bloom/difficulty labels log a warning (raise when ``strict_labels``).
    - Options are shuffled deterministically (seeded by ``question_id``) unless
      an option refers to other options ("Cả A và B", "Tất cả các đáp án trên").
      Shuffling remaps ``correct_option_id`` and every rationale key together.
    """
    stem = questgen_data.get("stem") or questgen_data.get("question") or ""
    raw_options = questgen_data.get("options") or []
    explanation = questgen_data.get("explanation") or ""
    evidence_quote = str(questgen_data.get("evidence_quote") or "").strip() or None
    source_ids = list(questgen_data.get("source_ids") or [])

    mapped_bloom = _coerce_label(
        bloom_level or questgen_data.get("bloom_level") or questgen_data.get("bloom"),
        BloomLevel, _BLOOM_ALIASES, BloomLevel.UNDERSTAND, "bloom_level", strict_labels,
    )
    mapped_diff = _coerce_label(
        difficulty or questgen_data.get("difficulty"),
        DifficultyLevel, _DIFFICULTY_ALIASES, DifficultyLevel.MEDIUM, "difficulty", strict_labels,
    )

    if not isinstance(raw_options, (list, tuple)) or len(raw_options) != 4:
        count = len(raw_options) if isinstance(raw_options, (list, tuple)) else "invalid"
        raise ValueError(f"QuestGen data must have exactly 4 options, got {count}")

    option_texts = strip_option_labels([str(option) for option in raw_options])
    formatted_options = [
        OptionItem(id=OPTION_LABELS[i], text=option_texts[i]) for i in range(4)
    ]

    correct_index = _resolve_correct_index(questgen_data, option_texts)
    correct_option_id = OPTION_LABELS[correct_index]
    distractor_rationales = _coerce_distractor_rationales(
        questgen_data.get("distractor_rationales"), correct_index
    )

    # Source references.
    source_refs: list[SourceReference] = []
    unresolved: list[str] = []
    for sid in source_ids:
        info = (source_lookup or {}).get(sid)
        if info is None:
            unresolved.append(str(sid))
            continue
        source_refs.append(
            SourceReference(
                doc_id=info.get("doc_id", "doc_unknown"),
                file_name=info.get("file_name", "Unknown File"),
                page=info.get("page"),
                snippet=info.get("snippet", ""),
                chunk_id=info.get("chunk_id"),
            )
        )
    if unresolved:
        message = f"source_ids {unresolved} were not found in source_lookup"
        if strict_sources:
            raise ValueError(message)
        logger.warning("%s; skipping them.", message)

    status_key = canon_text(status)
    if status_key not in _STATUS_ALIASES:
        logger.warning("Unknown status %r; using 'draft'.", status)
    mapped_status = _STATUS_ALIASES.get(status_key, QuestionStatus.DRAFT)

    question = TargetMCQuestion(
        id=question_id,
        course_id=course_id,
        type="mcq",
        difficulty=mapped_diff,
        bloom_level=mapped_bloom,
        question=stem,
        options=formatted_options,
        correct_option_id=correct_option_id,
        explanation=explanation,
        distractor_rationales=distractor_rationales,
        evidence_quote=evidence_quote,
        source_refs=source_refs,
        status=mapped_status,
        concept_ids=list(concept_ids or []),
        generator_model=generator_model,
        prompt_version=prompt_version,
    )
    return shuffle_options(question) if shuffle else question


def shuffle_options(
    question: TargetMCQuestion, seed: Optional[Union[int, str]] = None
) -> TargetMCQuestion:
    """Return a copy with options permuted, relabeled A-D, keys remapped.

    Deterministic: the default seed is ``question.id``. Questions whose options
    reference each other ("Cả A và B đều đúng") are returned unchanged.

    The option-ID mapping is applied to both ``correct_option_id`` and every
    ``distractor_rationales[].option_id`` in one pass, so a rationale never
    drifts to a different option after a shuffle.
    """
    if has_positional_option([opt.text for opt in question.options]):
        logger.info("Question %s has position-dependent options; not shuffling.", question.id)
        return question

    order = shuffled_order(4, question.id if seed is None else seed)
    new_options: list[OptionItem] = []
    id_map: dict[str, str] = {}
    for new_index, old_index in enumerate(order):
        old = question.options[old_index]
        label = OPTION_LABELS[new_index]
        id_map[old.id] = label
        new_options.append(OptionItem(id=label, text=old.text))

    new_correct = id_map[question.correct_option_id]
    new_rationales = [
        DistractorRationale(option_id=id_map[item.option_id], rationale=item.rationale)
        for item in question.distractor_rationales
    ]
    return question.model_copy(
        update={
            "options": new_options,
            "correct_option_id": new_correct,
            "distractor_rationales": new_rationales,
        }
    )


def target_to_questgen(question: TargetMCQuestion) -> dict[str, Any]:
    """Reverse adapter. Lossy for source refs; answer key and rationales survive.

    Options are emitted in A-D order because the string-list QuestGen/prompt
    contract maps option IDs to positions. This keeps ``correct_option_id`` and
    ``correct_index`` consistent even if the source question stored its options
    in another order.
    """
    ordered_options = sorted(
        question.options, key=lambda option: OPTION_LABELS.index(option.id)
    )
    correct_index = next(
        index
        for index, option in enumerate(ordered_options)
        if option.id == question.correct_option_id
    )
    correct = ordered_options[correct_index]
    return {
        "stem": question.question,
        "options": [opt.text for opt in ordered_options],
        "correct_answer": correct.text,
        "correct_option_id": correct.id,
        "correct_index": correct_index,
        "distractor_rationales": [
            {"option_id": item.option_id, "rationale": item.rationale}
            for item in question.distractor_rationales
        ],
        "explanation": question.explanation,
        "evidence_quote": question.evidence_quote or "",
        "source_ids": [ref.chunk_id for ref in question.source_refs if ref.chunk_id],
        "bloom_level": question.bloom_level.value,
        "difficulty": question.difficulty.value,
    }


# ==============================================================================
# Milestone M2 Inter-Module Hand-off Schemas (SV1 -> SV2 -> SV3)
# ==============================================================================

class ParsedPage(BaseModel):
    page: Optional[int] = Field(default=None, description="Page number for PDF (1-based), None for DOCX/TXT")
    text: str = Field(description="Extracted clean text content of the page or section")


class ParsedDocument(BaseModel):
    """Output of SV1 (Parsing & Validation) -> Input to SV2 (Chunking)"""
    file_name: str = Field(description="Name of the uploaded file")
    file_type: str = Field(description="File extension: 'pdf', 'docx', or 'txt'")
    sha256: str = Field(description="SHA-256 checksum to detect duplicates")
    pages: list[ParsedPage] = Field(description="List of extracted pages/sections")
    total_characters: int = Field(ge=1, description="Total non-whitespace characters extracted")


class DocumentChunk(BaseModel):
    """Output of SV2 (Chunking & Indexing) -> Input to Vector Store & SV3 (Retrieval)"""
    chunk_id: str = Field(description="Unique identifier for this chunk")
    doc_id: str = Field(description="Parent document identifier")
    course_id: str = Field(description="Course identifier for partition isolation")
    file_name: str = Field(description="Source file name")
    page: Optional[int] = Field(default=None, description="Page number if applicable")
    content: str = Field(min_length=10, description="Chunk text content")
    chunk_index: int = Field(ge=0, description="Ordinal index of the chunk in the document")


class RetrievedChunk(BaseModel):
    """A chunk returned by the vector store, with ranking info.

    Used as LLM context. Keeps ``chunk_id``/``chunk_index`` so callers can
    expand to neighbouring chunks, dedupe, filter by score, and record which
    chunk a question was generated from.
    """
    chunk_id: str
    doc_id: str
    course_id: str
    file_name: str
    page: Optional[int] = None
    chunk_index: int = Field(ge=0)
    content: str
    distance: Optional[float] = Field(
        default=None, description="Cosine distance from the query (0 = identical); None if not a similarity hit"
    )
    score: Optional[float] = Field(
        default=None, description="Cosine similarity = 1 - distance; None if not a similarity hit"
    )

    def to_source_reference(self, max_snippet_chars: int = 300) -> SourceReference:
        return SourceReference(
            doc_id=self.doc_id,
            file_name=self.file_name,
            page=self.page,
            snippet=make_snippet(self.content, max_snippet_chars),
            chunk_id=self.chunk_id,
        )


class RetrievalResult(BaseModel):
    """Output of SV3 (Course-Scoped Retrieval) -> Input to M3 (Question Generation)"""
    course_id: str = Field(description="Course scope of the retrieval")
    query: str = Field(description="Search prompt or query")
    matches: list[SourceReference] = Field(description="Relevant chunks formatted as SourceReferences")
    chunks: list[RetrievedChunk] = Field(
        default_factory=list,
        description="Full retrieved chunks (hits first, then optional neighbours), aligned with `matches`",
    )
    total_chunks: Optional[int] = Field(
        default=None,
        ge=0,
        description=(
            "How many chunks the course had before sampling. ``None`` when the "
            "caller did not report it (for example a similarity query)."
        ),
    )

    @classmethod
    def from_chunks(
        cls,
        *,
        course_id: str,
        query: str,
        chunks: list[RetrievedChunk],
        max_snippet_chars: int = 300,
        total_chunks: Optional[int] = None,
    ) -> "RetrievalResult":
        return cls(
            course_id=course_id,
            query=query,
            chunks=list(chunks),
            matches=[chunk.to_source_reference(max_snippet_chars) for chunk in chunks],
            total_chunks=total_chunks,
        )


# ==============================================================================
# Learner model (adaptive quizzes)
# ==============================================================================

class Concept(BaseModel):
    concept_id: str
    course_id: str
    name: str = Field(min_length=1)


class QuizRequest(BaseModel):
    course_id: str
    learner_id: str
    num_questions: int = Field(
        ge=1,
        le=MAX_QUESTIONS_PER_REQUEST,
        description="One prompt generates at most this many questions; batch larger requests.",
    )
    concept_ids: Optional[list[str]] = Field(
        default=None, description="None = let the system choose from the learner's weakest concepts"
    )
    target_difficulty: Optional[DifficultyLevel] = None


class AttemptRecord(BaseModel):
    learner_id: str
    question_id: str
    concept_ids: list[str] = Field(default_factory=list)
    selected_option_id: Optional[OptionId] = Field(
        default=None,
        description="Chosen option; None when the learner explicitly answers 'don't know'",
    )
    is_correct: bool
    difficulty: DifficultyLevel
    bloom_level: BloomLevel
    time_spent_seconds: Optional[float] = Field(default=None, ge=0)
    # --- measurement signals (all optional; useful for mastery/IRT later) ---
    confidence: Optional[float] = Field(
        default=None,
        ge=0,
        le=1,
        description="Self-reported confidence, 0..1, collected before or after answering",
    )
    dont_know: bool = Field(
        default=False,
        description="Learner explicitly skipped instead of guessing",
    )
    thinking: Optional[str] = Field(
        default=None,
        max_length=4000,
        description="Optional self-explanation / reasoning trace",
    )
    served_at: Optional[datetime] = Field(
        default=None,
        description="When the question was served; answered_at records submission time",
    )
    first_attempt: bool = Field(
        default=True,
        description="False when this is a retry of the same question",
    )
    hint_rung: int = Field(
        default=0,
        ge=0,
        description="Number of hints revealed before answering (0 = no hint)",
    )
    miss_class: Optional[str] = Field(
        default=None,
        max_length=64,
        description="Optional error taxonomy label assigned by the quality gate or reviewer",
    )
    answered_at: datetime = Field(default_factory=_utcnow)

    @model_validator(mode="after")
    def validate_attempt_consistency(self):
        if self.dont_know:
            if self.selected_option_id is not None:
                raise ValueError("selected_option_id must be None when dont_know is True")
            if self.is_correct:
                raise ValueError("is_correct must be False when dont_know is True")
        elif self.selected_option_id is None:
            raise ValueError("selected_option_id is required unless dont_know is True")
        return self


class ConceptMastery(BaseModel):
    learner_id: str
    concept_id: str
    mastery: float = Field(ge=0, le=1)
    attempts: int = Field(ge=0)
    updated_at: datetime = Field(default_factory=_utcnow)


# --------------------------------------------------------------------------- #
# Adaptive diagnostic (entry test) and learner profile
# --------------------------------------------------------------------------- #


class LearnerLevel(str, Enum):
    """Coarse ability band shown to the learner.

    ``UNKNOWN`` means "chưa đủ dữ liệu"; the other bands are ordered from
    needs support to advanced so the frontend can render them consistently.
    """

    UNKNOWN = "unknown"
    NEEDS_SUPPORT = "needs_support"
    FOUNDATIONAL = "foundational"
    PROFICIENT = "proficient"
    ADVANCED = "advanced"


class RecommendationAction(str, Enum):
    START_DIAGNOSTIC = "start_diagnostic"
    PRACTICE_TOPIC = "practice_topic"
    REVIEW = "review"
    ADVANCE = "advance"


class DiagnosticQuestion(BaseModel):
    """Question served during a diagnostic, with the answer key withheld.

    The learner must not see ``correct_option_id``/``explanation`` until after
    answering, otherwise the diagnostic measures nothing. The full
    ``TargetMCQuestion`` is only revealed through ``DiagnosticFeedback``.
    """

    id: str
    course_id: str
    type: Literal["mcq"] = "mcq"
    difficulty: DifficultyLevel
    bloom_level: BloomLevel
    question: str
    options: list[OptionItem] = Field(min_length=4, max_length=4)
    concept_ids: list[str] = Field(default_factory=list)


class DiagnosticProgress(BaseModel):
    answered: int = Field(ge=0)
    total_planned: int = Field(ge=1)
    min_questions: int = Field(ge=1)


class DiagnosticFeedback(BaseModel):
    """Post-answer revelation: correctness, answer key and explanation."""

    question_id: str
    is_correct: bool
    selected_option_id: Optional[OptionId] = None
    correct_option_id: CorrectOptionId
    correct_option_text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1)
    ] = Field(
        description=(
            "Display text of the correct option. Kept in the feedback so the "
            "final answer remains readable after ``question`` becomes null."
        )
    )
    selected_option_text: Optional[str] = Field(
        default=None,
        description=(
            "Display text of the learner's selected option; null when the "
            "question was skipped."
        ),
    )
    explanation: str
    evidence_quote: Optional[str] = None
    difficulty: DifficultyLevel
    bloom_level: BloomLevel
    topic_id: str
    topic_name: str


class TopicMastery(BaseModel):
    topic_id: str
    name: str
    mastery: float = Field(ge=0, le=1)
    attempts: int = Field(ge=0)
    correct: int = Field(ge=0)
    level: LearnerLevel
    last_practiced_at: Optional[datetime] = None


class Recommendation(BaseModel):
    action: RecommendationAction
    title: str
    reason: str
    topic_id: Optional[str] = None
    topic_name: Optional[str] = None
    question_ids: list[str] = Field(default_factory=list)


class CognitiveMastery(BaseModel):
    """Per-Bloom performance for one exam or the cumulative profile.

    ``mastery`` is the share of correct answers at that cognitive tier, while
    ``level`` applies the same thresholds as topic mastery so the UI can label
    each tier consistently.
    """

    bloom_level: BloomLevel
    name: str
    attempts: int = Field(ge=0)
    correct: int = Field(ge=0)
    mastery: float = Field(ge=0, le=1)
    level: LearnerLevel


class BloomGate(BaseModel):
    """How far the learner has unlocked the Bloom ladder.

    The three foundation tiers (remember/understand/apply) are always open.
    The next tier opens when the learner answers at least ``min_attempts``
    questions at the current unlocked tier with ``threshold`` cumulative
    accuracy or better. Unlocks are permanent: a later weak exam does not
    close a tier again.
    """

    unlocked_level: BloomLevel = BloomLevel.APPLY
    next_level: Optional[BloomLevel] = None
    threshold: float = Field(default=0.6, ge=0, le=1)
    min_attempts: int = Field(default=3, ge=1)
    current_attempts: int = Field(default=0, ge=0)
    current_correct: int = Field(default=0, ge=0)
    current_mastery: float = Field(default=0.0, ge=0, le=1)
    newly_unlocked: list[BloomLevel] = Field(default_factory=list)
    message: str = ""

    @model_validator(mode="after")
    def validate_current_answers(self):
        if self.current_correct > self.current_attempts:
            raise ValueError("current_correct cannot exceed current_attempts")
        return self


class DiagnosticResult(BaseModel):
    session_id: str
    course_id: str
    learner_id: str
    status: Literal["completed"] = "completed"
    ability: float = Field(ge=0, le=1)
    confidence: float = Field(ge=0, le=1)
    answered: int = Field(ge=0)
    correct: int = Field(ge=0)
    level: LearnerLevel
    topics: list[TopicMastery] = Field(default_factory=list)
    cognitive: list[CognitiveMastery] = Field(default_factory=list)
    cognitive_level: Optional[BloomLevel] = Field(
        default=None,
        description="Highest Bloom tier performed at a proficient level in this exam",
    )
    bloom_gate: BloomGate = Field(default_factory=BloomGate)
    weakest_topic: Optional[TopicMastery] = None
    recommendation: Recommendation
    completed_at: datetime


class DiagnosticSession(BaseModel):
    session_id: str
    course_id: str
    learner_id: str
    status: Literal["in_progress", "completed"]
    question: Optional[DiagnosticQuestion] = None
    feedback: Optional[DiagnosticFeedback] = None
    progress: DiagnosticProgress
    result: Optional[DiagnosticResult] = None


class LearnerProfile(BaseModel):
    course_id: str
    learner_id: str
    assessed: bool
    overall_mastery: float = Field(ge=0, le=1)
    level: LearnerLevel
    confidence: float = Field(ge=0, le=1)
    sessions: int = Field(ge=0)
    answered: int = Field(ge=0)
    topics: list[TopicMastery] = Field(default_factory=list)
    cognitive: list[CognitiveMastery] = Field(default_factory=list)
    cognitive_level: Optional[BloomLevel] = None
    bloom_gate: BloomGate = Field(default_factory=BloomGate)
    weakest_topic: Optional[TopicMastery] = None
    recommendation: Recommendation
    updated_at: Optional[datetime] = None
