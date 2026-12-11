"""Minimal FastAPI application for the QuizForge-AI MVP.

This is the integration layer the README and ``docs/API_CONTRACT.md`` already
promise: it wires the existing parsing, indexing, retrieval, generation and
quality-gate modules behind the endpoints the frontend needs.

Storage is intentionally abstracted behind ``backend.catalog.CourseCatalog`` and
``backend.question_bank.InMemoryQuestionBank``. Both are in-memory reference
implementations, so the API can be exercised end-to-end before the team picks a
database. ``create_app(services=...)`` accepts replacements, which keeps tests
offline and lets a future SQL repository drop in without touching the routes.

Run locally::

    uvicorn backend.app:app --reload --port 8000

Every response follows the wrapper in ``docs/API_CONTRACT.md`` section 6:

    {"success": true, "data": ..., "message": "..."}
    {"success": false, "error": {"code": ..., "message": ..., "details": {}}}
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Sequence

from fastapi import FastAPI, File, Query, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

load_dotenv()
load_dotenv(Path(__file__).parent / ".env")
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.catalog import (
    CatalogError,
    Course,
    CourseCatalog,
    CourseNotFoundError,
    DocumentRecord,
    DuplicateDocumentError,
    make_document_id,
)
from backend.concepts import (
    ConceptCatalog,
    ConceptConflictError,
    ConceptNotFoundError,
    ConceptRecord,
    make_concept_id,
    tag_questions,
)
from backend.documents import (
    MAX_FILE_SIZE_BYTES,
    SUPPORTED_EXTENSIONS,
    CorruptedFileError,
    DocumentError,
    DocumentNotFoundError,
    EmptyFileError,
    EncryptedFileError,
    FileSizeLimitExceededError,
    ScannedDocumentError,
    UnsupportedFileTypeError,
    ZipBombError,
    parse_document as default_parse_document,
)
from backend.embeddings import EmbeddingError
from backend.generation import generate_validated_questions
from backend.ingestion import index_document as default_index_document
from backend.learning import (
    DEFAULT_DIAGNOSTIC_QUESTIONS,
    MAX_DIAGNOSTIC_QUESTIONS,
    DiagnosticCompletedError,
    DiagnosticNotFoundError,
    DiagnosticNotReadyError,
    DiagnosticQuestionMismatchError,
    LearningError,
    LearningService,
)
from backend.llm_client import (
    LLMClient,
    LLMConfigurationError,
    LLMError,
    LLMInputTooLargeError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTransientError,
)
from backend.prompts import MAX_QUESTIONS_PER_REQUEST, PROMPT_VERSION
from backend.question_bank import (
    DuplicateQuestionError,
    InMemoryQuestionBank,
    QuestionBankError,
    QuestionNotFoundError,
)
from backend.quality_gate import QualityGateError
from backend.retrieval import (
    DEFAULT_KEYWORD_WEIGHT,
    CourseRetriever,
    RetrievalError,
)
from backend.schemas import (
    BloomLevel,
    DifficultyLevel,
    DocumentChunk,
    OptionId,
    ParsedDocument,
    QuestionStatus,
    TargetMCQuestion,
)

DEFAULT_TOP_K = 5
MAX_TOP_K = 20
MAX_AUTO_CONCEPTS = 8

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Services and request models
# --------------------------------------------------------------------------- #


@dataclass
class AppServices:
    """Dependencies injected into the routes (all replaceable in tests)."""

    courses: CourseCatalog = field(default_factory=CourseCatalog)
    questions: InMemoryQuestionBank = field(default_factory=InMemoryQuestionBank)
    concepts: ConceptCatalog = field(default_factory=ConceptCatalog)
    parse_document: Callable[[Path], ParsedDocument] = default_parse_document
    index_document: Callable[..., Sequence[DocumentChunk]] = default_index_document
    retriever: Optional[CourseRetriever] = None
    llm_client: Optional[LLMClient] = None
    learning: LearningService = field(default_factory=LearningService)
    max_upload_bytes: int = MAX_FILE_SIZE_BYTES
    default_top_k: int = DEFAULT_TOP_K
    neighbor_window: int = 1
    # Blend of lexical overlap into retrieval scores. 0.0 disables it; the
    # default keeps vector similarity dominant while rewarding exact terms.
    keyword_weight: Optional[float] = DEFAULT_KEYWORD_WEIGHT


class CreateCourseRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2_000)


class GenerateQuestionsRequest(BaseModel):
    count: int = Field(default=1, ge=1, le=MAX_QUESTIONS_PER_REQUEST)
    bloom_level: BloomLevel = BloomLevel.UNDERSTAND
    difficulty: DifficultyLevel = DifficultyLevel.MEDIUM
    concept: Optional[str] = Field(default=None, max_length=200)
    query: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Retrieval query; defaults to the concept or the course name",
    )
    concept_ids: list[str] = Field(default_factory=list, max_length=20)
    language: Literal["vi", "en"] = "vi"


class ReviewRequest(BaseModel):
    status: Literal["accepted", "rejected"]


class UpdateConceptRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    aliases: Optional[list[str]] = Field(default=None, max_length=10)


class StartDiagnosticRequest(BaseModel):
    learner_id: str = Field(default="local-learner", min_length=1, max_length=100)
    question_count: int = Field(
        default=DEFAULT_DIAGNOSTIC_QUESTIONS, ge=4, le=MAX_DIAGNOSTIC_QUESTIONS
    )


class AnswerDiagnosticRequest(BaseModel):
    question_id: str = Field(min_length=1)
    selected_option_id: Optional[OptionId] = Field(
        default=None,
        description="None means the learner explicitly skipped (tính là sai).",
    )


# --------------------------------------------------------------------------- #
# Error handling
# --------------------------------------------------------------------------- #


class ApiError(Exception):
    """An error with an HTTP status and the contract's ``error.code``."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}


def _error_response(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
            },
        },
    )


def _ok(data: Any, message: str = "Thành công", status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"success": True, "data": data, "message": message},
    )


def _course_data(course: Course) -> dict[str, Any]:
    return {
        "id": course.id,
        "name": course.name,
        "description": course.description,
        "created_at": course.created_at.isoformat(),
    }


def _document_data(record: DocumentRecord) -> dict[str, Any]:
    return {
        "doc_id": record.doc_id,
        "course_id": record.course_id,
        "file_name": record.file_name,
        "sha256": record.sha256,
        "page_count": record.page_count,
        "chunk_count": record.chunk_count,
        "created_at": record.created_at.isoformat(),
    }


def _question_data(question: TargetMCQuestion) -> dict[str, Any]:
    return question.model_dump(mode="json")


def _concept_data(concept: ConceptRecord) -> dict[str, Any]:
    return {
        "concept_id": concept.concept_id,
        "course_id": concept.course_id,
        "name": concept.name,
        "aliases": list(concept.aliases),
        "importance": concept.importance,
        "source_doc_ids": list(concept.source_doc_ids),
    }


# --------------------------------------------------------------------------- #
# Application factory
# --------------------------------------------------------------------------- #


def create_app(services: Optional[AppServices] = None) -> FastAPI:
    """Build the app around an explicit ``AppServices`` bundle."""
    services = services or AppServices()
    if services.learning.concept_name_resolver is None:
        # Concept ids are opaque hashes; bind a resolver so diagnostic feedback
        # and the learner profile show "Mạng cảm biến không dây" instead of
        # "70e96605c689".
        def _resolve_concept_name(concept_id: str) -> Optional[str]:
            try:
                return services.concepts.get(concept_id).name
            except ConceptNotFoundError:
                return None

        services.learning.concept_name_resolver = _resolve_concept_name
    app = FastAPI(
        title="QuizForge-AI",
        version="0.1.0",
        description="Sinh câu hỏi trắc nghiệm có trích dẫn nguồn từ tài liệu môn học.",
    )
    app.state.services = services
    app.state.retriever_cache = None
    app.state.retriever_lock = threading.Lock()
    app.state.upload_lock = None

    _register_error_handlers(app)
    _register_cors(app)

    # ------------------------------------------------------------- health

    @app.get("/api/health")
    async def health() -> JSONResponse:
        return _ok(
            {
                "status": "ok",
                "prompt_version": PROMPT_VERSION,
                "question_count": len(services.questions),
            }
        )

    # ------------------------------------------------------------ courses

    @app.get("/api/courses")
    async def list_courses() -> JSONResponse:
        return _ok([_course_data(course) for course in services.courses.list_courses()])

    @app.post("/api/courses", status_code=201)
    async def create_course(payload: CreateCourseRequest) -> JSONResponse:
        try:
            course = services.courses.create_course(payload.name, payload.description)
        except CatalogError as exc:
            raise ApiError(422, "INVALID_COURSE", str(exc)) from exc
        return _ok(_course_data(course), "Đã tạo môn học", status_code=201)

    # ---------------------------------------------------------- documents

    @app.post("/api/courses/{course_id}/documents", status_code=201)
    async def upload_document(
        course_id: str, file: UploadFile = File(...)
    ) -> JSONResponse:
        course = services.courses.get_course(course_id)
        file_name = Path(file.filename or "upload").name
        suffix = Path(file_name).suffix.lower().lstrip(".")
        if suffix not in SUPPORTED_EXTENSIONS:
            raise ApiError(
                422,
                "UNSUPPORTED_FILE_TYPE",
                "Chỉ hỗ trợ file .pdf, .docx, .txt",
                {"file_name": file_name},
            )

        # Serialize uploads so the duplicate-hash check and the index write
        # cannot interleave for the same course.
        async with _upload_lock(app):
            with tempfile.TemporaryDirectory(prefix="quizforge_upload_") as tmp:
                target = Path(tmp) / file_name
                size = await _write_upload(file, target, services.max_upload_bytes)
                parsed = await run_in_threadpool(services.parse_document, target)

                duplicate = services.courses.find_document_by_hash(
                    course_id, parsed.sha256
                )
                if duplicate is not None:
                    raise ApiError(
                        409,
                        "DUPLICATE_DOCUMENT",
                        "Tài liệu này đã được tải lên môn học",
                        {"doc_id": duplicate.doc_id, "file_name": duplicate.file_name},
                    )

                doc_id = make_document_id(course_id, parsed.sha256)
                try:
                    chunks = await run_in_threadpool(
                        services.index_document,
                        parsed,
                        doc_id=doc_id,
                        course_id=course_id,
                    )
                except (RuntimeError, ValueError) as exc:
                    raise ApiError(
                        503,
                        "SERVICE_UNAVAILABLE",
                        "Chưa cấu hình được embedding/vector store",
                        {"reason": str(exc)},
                    ) from exc
                record = services.courses.register_document(
                    course_id=course_id,
                    file_name=parsed.file_name,
                    sha256=parsed.sha256,
                    page_count=len(parsed.pages),
                    chunk_count=len(chunks),
                )

                # Concept extraction is best-effort: a document that indexed
                # successfully must not fail because the tagger found nothing.
                try:
                    await run_in_threadpool(
                        services.concepts.add_extracted, course_id, chunks
                    )
                except Exception:  # pragma: no cover - defensive boundary
                    logger.warning(
                        "concept extraction failed for course %s", course_id, exc_info=True
                    )

        return _ok(
            {**_document_data(record), "upload_bytes": size},
            "Đã xử lý và lập chỉ mục tài liệu",
            status_code=201,
        )

    @app.get("/api/courses/{course_id}/documents")
    async def list_documents(course_id: str) -> JSONResponse:
        services.courses.get_course(course_id)
        return _ok(
            [
                _document_data(record)
                for record in services.courses.list_documents(course_id)
            ]
        )

    # ------------------------------------------------------------- search

    @app.get("/api/courses/{course_id}/search")
    async def search(
        course_id: str,
        q: str = Query(min_length=1, max_length=500),
        top_k: int = Query(default=DEFAULT_TOP_K, ge=1, le=MAX_TOP_K),
        keyword_weight: Optional[float] = Query(default=None, ge=0.0, le=1.0),
        neighbor_window: int = Query(default=0, ge=0, le=2),
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        retriever = _get_retriever(app, services)
        result = await run_in_threadpool(
            retriever.retrieve,
            query=q,
            course_id=course_id,
            top_k=top_k,
            keyword_weight=(
                keyword_weight
                if keyword_weight is not None
                else services.keyword_weight
            ),
            neighbor_window=neighbor_window,
        )
        return _ok(result.model_dump(mode="json"))

    # ------------------------------------------------------------ concepts

    @app.get("/api/courses/{course_id}/concepts")
    async def list_concepts(course_id: str) -> JSONResponse:
        services.courses.get_course(course_id)
        return _ok(
            [
                _concept_data(concept)
                for concept in services.concepts.list(course_id)
            ]
        )

    @app.post("/api/courses/{course_id}/concepts/extract")
    async def extract_course_concepts(course_id: str) -> JSONResponse:
        services.courses.get_course(course_id)
        retriever = _get_retriever(app, services)
        vector_store = getattr(retriever, "vector_store", None)
        getter = getattr(vector_store, "get_chunks", None)
        if not callable(getter):
            raise ApiError(
                503,
                "SERVICE_UNAVAILABLE",
                "Vector store không hỗ trợ liệt kê chunk để trích xuất khái niệm",
            )
        chunks = await run_in_threadpool(getter, course_id=course_id)
        if not chunks:
            raise ApiError(
                422,
                "NO_CONTEXT",
                "Chưa có đoạn tài liệu để trích xuất khái niệm",
                {"course_id": course_id},
            )
        concepts = await run_in_threadpool(
            services.concepts.extract, course_id, chunks
        )
        return _ok(
            {
                "concepts": [_concept_data(concept) for concept in concepts],
                "extracted": len(concepts),
            },
            f"Đã trích xuất {len(concepts)} khái niệm",
        )

    @app.patch("/api/concepts/{concept_id}")
    async def update_concept(
        concept_id: str, payload: UpdateConceptRequest
    ) -> JSONResponse:
        try:
            concept = services.concepts.update(
                concept_id, name=payload.name, aliases=payload.aliases
            )
        except ConceptNotFoundError as exc:
            raise ApiError(404, "CONCEPT_NOT_FOUND", str(exc)) from exc
        except ConceptConflictError as exc:
            raise ApiError(409, "CONCEPT_CONFLICT", str(exc)) from exc
        return _ok(_concept_data(concept), "Đã cập nhật khái niệm")

    # ---------------------------------------------------------- questions

    @app.post("/api/courses/{course_id}/questions/generate")
    async def generate(course_id: str, payload: GenerateQuestionsRequest) -> JSONResponse:
        course = services.courses.get_course(course_id)
        retriever = _get_retriever(app, services)

        course_concepts = services.concepts.list(course_id)
        by_id = {concept.concept_id: concept for concept in course_concepts}

        requested: list[ConceptRecord] = []
        if payload.concept_ids:
            unknown = [
                concept_id
                for concept_id in payload.concept_ids
                if concept_id not in by_id
            ]
            if unknown:
                raise ApiError(
                    422,
                    "UNKNOWN_CONCEPT",
                    "Một số concept_id không thuộc môn học này",
                    {"concept_ids": unknown},
                )
            requested = [by_id[concept_id] for concept_id in payload.concept_ids]
        elif course_concepts and not payload.query and not payload.concept:
            # No explicit target: cover the most important concepts, one
            # question per concept where the requested count allows it.
            requested = course_concepts[: min(payload.count, MAX_AUTO_CONCEPTS)]

        tagging_concepts = list(course_concepts)
        concept_names = [concept.name for concept in requested]

        if payload.concept:
            cleaned = " ".join(payload.concept.split())
            if cleaned:
                matched = next(
                    (
                        concept
                        for concept in course_concepts
                        if concept.name.casefold() == cleaned.casefold()
                    ),
                    None,
                )
                if matched is None:
                    matched = ConceptRecord(
                        concept_id=make_concept_id(course_id, cleaned),
                        course_id=course_id,
                        name=cleaned,
                        importance=1.0,
                    )
                    tagging_concepts.append(matched)
                if matched not in requested:
                    requested.insert(0, matched)
                if cleaned.casefold() not in {name.casefold() for name in concept_names}:
                    concept_names.insert(0, cleaned)
        concept_names = concept_names[:MAX_AUTO_CONCEPTS]

        explicit_query = (payload.query or payload.concept or "").strip()
        chunks = []
        if explicit_query:
            query = explicit_query
            retrieval = await run_in_threadpool(
                retriever.retrieve,
                query=query,
                course_id=course_id,
                top_k=services.default_top_k,
                keyword_weight=services.keyword_weight,
                neighbor_window=services.neighbor_window,
            )
            chunks = list(retrieval.chunks)
        elif concept_names:
            query = ", ".join(concept_names)
            per_concept = max(
                1,
                services.default_top_k // max(1, min(len(concept_names), 4)),
            )
            seen: set[str] = set()
            for concept_name in concept_names:
                retrieval = await run_in_threadpool(
                    retriever.retrieve,
                    query=concept_name,
                    course_id=course_id,
                    top_k=per_concept,
                    keyword_weight=services.keyword_weight,
                    neighbor_window=services.neighbor_window,
                )
                for chunk in retrieval.chunks:
                    key = chunk.chunk_id or f"{chunk.doc_id}:{chunk.chunk_index}"
                    if key not in seen:
                        seen.add(key)
                        chunks.append(chunk)
        else:
            query = course.name.strip()
            retrieval = await run_in_threadpool(
                retriever.retrieve,
                query=query,
                course_id=course_id,
                top_k=services.default_top_k,
                keyword_weight=services.keyword_weight,
                neighbor_window=services.neighbor_window,
            )
            chunks = list(retrieval.chunks)

        if not chunks:
            # The retrieval query is often just the course name, which may not
            # appear in the material at all. Fall back to evenly sampled course
            # chunks instead of failing the very first action after upload.
            retrieval = await run_in_threadpool(
                retriever.retrieve_fallback,
                course_id=course_id,
                top_k=services.default_top_k,
            )
            chunks = list(retrieval.chunks)
        if not chunks:
            raise ApiError(
                422,
                "NO_CONTEXT",
                "Không tìm thấy đoạn tài liệu phù hợp để sinh câu hỏi",
                {"query": query},
            )

        existing_stems = services.questions.stems(course_id)

        async def _run_generation(llm_client: LLMClient):
            return await generate_validated_questions(
                chunks,
                course_name=course.name,
                course_id=course_id,
                bloom_level=payload.bloom_level,
                difficulty=payload.difficulty,
                llm_client=llm_client,
                count=payload.count,
                concept=payload.concept,
                concepts=concept_names,
                language=payload.language,
                existing_stems=existing_stems,
            )

        if services.llm_client is not None:
            outcome = await _run_generation(services.llm_client)
        else:
            async with LLMClient.from_env() as llm_client:
                outcome = await _run_generation(llm_client)

        # The model writes questions; the deterministic tagger assigns the
        # concept IDs, then balances so requested concepts are represented.
        tag_questions(
            outcome.quality.questions,
            tagging_concepts,
            requested_ids=[concept.concept_id for concept in requested],
        )

        questions = services.questions.add_many(outcome.quality.questions)
        return _ok(
            {
                "questions": [_question_data(question) for question in questions],
                "rejected": [
                    {"index": item.index, "reason": item.reason}
                    for item in outcome.quality.rejected
                ],
                "refusal_reason": outcome.quality.refusal_reason,
                "generation": {
                    "provider": outcome.generation.provider,
                    "model": outcome.generation.model,
                    "prompt_version": outcome.generation.prompt_version,
                    "source_count": len(outcome.generation.source_refs),
                },
            },
            "Đã sinh câu hỏi",
        )

    @app.get("/api/courses/{course_id}/questions")
    async def list_questions(
        course_id: str,
        status: Optional[QuestionStatus] = Query(default=None),
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        questions = services.questions.list(course_id, status=status)
        return _ok([_question_data(question) for question in questions])

    @app.get("/api/questions/{question_id}")
    async def get_question(question_id: str) -> JSONResponse:
        return _ok(_question_data(services.questions.get(question_id)))

    @app.patch("/api/questions/{question_id}/review")
    async def review_question(question_id: str, payload: ReviewRequest) -> JSONResponse:
        question = services.questions.review(question_id, payload.status)
        return _ok(_question_data(question), "Đã cập nhật trạng thái câu hỏi")

    # --------------------------------------------------- adaptive diagnostic

    @app.post("/api/courses/{course_id}/diagnostics", status_code=201)
    async def start_diagnostic(
        course_id: str, payload: StartDiagnosticRequest
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        session = services.learning.start_diagnostic(
            course_id=course_id,
            learner_id=payload.learner_id,
            questions=services.questions.list(course_id),
            question_count=payload.question_count,
        )
        return _ok(
            session.model_dump(mode="json"),
            "Đã tạo bài kiểm tra đầu vào",
            status_code=201,
        )

    @app.get("/api/diagnostics/{session_id}")
    async def get_diagnostic(session_id: str) -> JSONResponse:
        session = services.learning.get_session(session_id)
        return _ok(session.model_dump(mode="json"))

    @app.post("/api/diagnostics/{session_id}/answers")
    async def answer_diagnostic(
        session_id: str, payload: AnswerDiagnosticRequest
    ) -> JSONResponse:
        session = services.learning.answer(
            session_id=session_id,
            question_id=payload.question_id,
            selected_option_id=payload.selected_option_id,
        )
        message = (
            "Đã hoàn thành bài kiểm tra"
            if session.status == "completed"
            else "Đã ghi nhận câu trả lời"
        )
        return _ok(session.model_dump(mode="json"), message)

    @app.get("/api/courses/{course_id}/profile")
    async def get_learner_profile(
        course_id: str,
        learner_id: str = Query(
            default="local-learner", min_length=1, max_length=100
        ),
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        profile = services.learning.profile(
            course_id=course_id,
            learner_id=learner_id,
            questions=services.questions.list(course_id),
        )
        return _ok(profile.model_dump(mode="json"))

    return app


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


async def _write_upload(file: UploadFile, target: Path, max_bytes: int) -> int:
    """Stream an upload to disk while enforcing the size limit."""
    size = 0
    try:
        with target.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise ApiError(
                        413,
                        "FILE_TOO_LARGE",
                        f"File vượt quá giới hạn {max_bytes // (1024 * 1024)}MB",
                    )
                out.write(chunk)
    finally:
        await file.close()
    return size


def _upload_lock(app: FastAPI) -> asyncio.Lock:
    """Return an upload lock bound to the current event loop.

    ``asyncio.Lock`` binds to a loop on first contention. Creating it at app
    construction breaks test clients (and reloads) that run requests on more
    than one loop, so bind lazily and replace it when the loop changes.
    """
    loop = asyncio.get_running_loop()
    current = getattr(app.state, "upload_lock", None)
    if current is None or current[0] is not loop:
        current = (loop, asyncio.Lock())
        app.state.upload_lock = current
    return current[1]


def _get_retriever(app: FastAPI, services: AppServices) -> CourseRetriever:
    """Return the injected retriever or lazily build the configured one."""
    if services.retriever is not None:
        return services.retriever
    with app.state.retriever_lock:
        if app.state.retriever_cache is None:
            try:
                from backend.embeddings import create_embedding_provider
                from backend.vector_store import get_vector_store

                embedder = create_embedding_provider()
                store = get_vector_store(embedder.model_name)
            except (RuntimeError, ValueError) as exc:
                raise ApiError(
                    503,
                    "SERVICE_UNAVAILABLE",
                    "Chưa cấu hình được embedding/vector store",
                    {"reason": str(exc)},
                ) from exc
            app.state.retriever_cache = CourseRetriever(
                embedder=embedder, vector_store=store
            )
        return app.state.retriever_cache


def _register_cors(app: FastAPI) -> None:
    import os

    origins = [
        origin.strip()
        for origin in os.getenv(
            "QUIZFORGE_CORS_ORIGINS", "http://localhost:3000"
        ).split(",")
        if origin.strip()
    ]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(request, exc: ApiError) -> JSONResponse:
        return _error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request, exc: RequestValidationError) -> JSONResponse:
        return _error_response(
            422,
            "VALIDATION_ERROR",
            "Dữ liệu gửi lên không hợp lệ",
            {"errors": exc.errors()},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request, exc: StarletteHTTPException) -> JSONResponse:
        return _error_response(
            exc.status_code, "HTTP_ERROR", str(exc.detail), {}
        )

    @app.exception_handler(CourseNotFoundError)
    async def handle_course_not_found(request, exc: CourseNotFoundError) -> JSONResponse:
        return _error_response(404, "COURSE_NOT_FOUND", str(exc))

    @app.exception_handler(DuplicateDocumentError)
    async def handle_duplicate_document(request, exc: DuplicateDocumentError) -> JSONResponse:
        return _error_response(
            409,
            "DUPLICATE_DOCUMENT",
            str(exc),
            {"doc_id": exc.existing.doc_id, "file_name": exc.existing.file_name},
        )

    @app.exception_handler(CatalogError)
    async def handle_catalog_error(request, exc: CatalogError) -> JSONResponse:
        return _error_response(422, "CATALOG_ERROR", str(exc))

    @app.exception_handler(QuestionNotFoundError)
    async def handle_question_not_found(request, exc: QuestionNotFoundError) -> JSONResponse:
        return _error_response(404, "QUESTION_NOT_FOUND", str(exc))

    @app.exception_handler(DuplicateQuestionError)
    async def handle_duplicate_question(request, exc: DuplicateQuestionError) -> JSONResponse:
        return _error_response(409, "DUPLICATE_QUESTION", str(exc))

    @app.exception_handler(QuestionBankError)
    async def handle_question_bank_error(request, exc: QuestionBankError) -> JSONResponse:
        return _error_response(422, "QUESTION_BANK_ERROR", str(exc))

    @app.exception_handler(DocumentNotFoundError)
    async def handle_document_not_found(request, exc: DocumentNotFoundError) -> JSONResponse:
        return _error_response(404, "DOCUMENT_NOT_FOUND", str(exc))

    @app.exception_handler(UnsupportedFileTypeError)
    async def handle_unsupported_file(request, exc: UnsupportedFileTypeError) -> JSONResponse:
        return _error_response(422, "UNSUPPORTED_FILE_TYPE", str(exc))

    @app.exception_handler(EmptyFileError)
    async def handle_empty_file(request, exc: EmptyFileError) -> JSONResponse:
        return _error_response(422, "EMPTY_DOCUMENT", str(exc))

    @app.exception_handler(ScannedDocumentError)
    async def handle_scanned_document(request, exc: ScannedDocumentError) -> JSONResponse:
        return _error_response(422, "EMPTY_DOCUMENT", str(exc))

    @app.exception_handler(EncryptedFileError)
    async def handle_encrypted_file(request, exc: EncryptedFileError) -> JSONResponse:
        return _error_response(422, "ENCRYPTED_DOCUMENT", str(exc))

    @app.exception_handler(FileSizeLimitExceededError)
    async def handle_file_size(request, exc: FileSizeLimitExceededError) -> JSONResponse:
        return _error_response(413, "FILE_TOO_LARGE", str(exc))

    @app.exception_handler(ZipBombError)
    async def handle_zip_bomb(request, exc: ZipBombError) -> JSONResponse:
        return _error_response(422, "CORRUPTED_DOCUMENT", str(exc))

    @app.exception_handler(CorruptedFileError)
    async def handle_corrupted_file(request, exc: CorruptedFileError) -> JSONResponse:
        return _error_response(422, "CORRUPTED_DOCUMENT", str(exc))

    @app.exception_handler(DocumentError)
    async def handle_document_error(request, exc: DocumentError) -> JSONResponse:
        return _error_response(422, "DOCUMENT_ERROR", str(exc))

    @app.exception_handler(QualityGateError)
    async def handle_quality_gate(request, exc: QualityGateError) -> JSONResponse:
        return _error_response(502, "SCHEMA_VALIDATION_ERROR", str(exc))

    @app.exception_handler(LLMConfigurationError)
    async def handle_llm_configuration(request, exc: LLMConfigurationError) -> JSONResponse:
        return _error_response(500, "MODEL_NOT_CONFIGURED", str(exc))

    @app.exception_handler(LLMInputTooLargeError)
    async def handle_llm_input(request, exc: LLMInputTooLargeError) -> JSONResponse:
        return _error_response(422, "INPUT_TOO_LARGE", str(exc))

    @app.exception_handler(LLMRateLimitError)
    async def handle_llm_rate_limit(request, exc: LLMRateLimitError) -> JSONResponse:
        return _error_response(429, "MODEL_RATE_LIMIT", str(exc))

    @app.exception_handler(LLMTransientError)
    async def handle_llm_transient(request, exc: LLMTransientError) -> JSONResponse:
        return _error_response(504, "MODEL_TIMEOUT", str(exc))

    @app.exception_handler(LLMProviderError)
    async def handle_llm_provider(request, exc: LLMProviderError) -> JSONResponse:
        return _error_response(502, "MODEL_ERROR", str(exc))

    @app.exception_handler(LLMError)
    async def handle_llm_error(request, exc: LLMError) -> JSONResponse:
        return _error_response(502, "MODEL_ERROR", str(exc))

    @app.exception_handler(RetrievalError)
    async def handle_retrieval_error(request, exc: RetrievalError) -> JSONResponse:
        return _error_response(502, "RETRIEVAL_ERROR", str(exc))

    @app.exception_handler(EmbeddingError)
    async def handle_embedding_error(request, exc: EmbeddingError) -> JSONResponse:
        return _error_response(502, "EMBEDDING_ERROR", str(exc))

    @app.exception_handler(DiagnosticNotReadyError)
    async def handle_diagnostic_not_ready(
        request, exc: DiagnosticNotReadyError
    ) -> JSONResponse:
        return _error_response(
            422,
            "DIAGNOSTIC_NOT_READY",
            str(exc),
            {"available": exc.available, "required": exc.required},
        )

    @app.exception_handler(DiagnosticNotFoundError)
    async def handle_diagnostic_not_found(
        request, exc: DiagnosticNotFoundError
    ) -> JSONResponse:
        return _error_response(404, "DIAGNOSTIC_NOT_FOUND", str(exc))

    @app.exception_handler(DiagnosticCompletedError)
    async def handle_diagnostic_completed(
        request, exc: DiagnosticCompletedError
    ) -> JSONResponse:
        return _error_response(409, "DIAGNOSTIC_COMPLETED", str(exc))

    @app.exception_handler(DiagnosticQuestionMismatchError)
    async def handle_diagnostic_mismatch(
        request, exc: DiagnosticQuestionMismatchError
    ) -> JSONResponse:
        return _error_response(409, "DIAGNOSTIC_QUESTION_MISMATCH", str(exc))

    @app.exception_handler(LearningError)
    async def handle_learning_error(request, exc: LearningError) -> JSONResponse:
        return _error_response(422, "DIAGNOSTIC_ERROR", str(exc))

    @app.exception_handler(ValueError)
    async def handle_value_error(request, exc: ValueError) -> JSONResponse:
        return _error_response(422, "INVALID_QUESTION", str(exc))


app = create_app()
