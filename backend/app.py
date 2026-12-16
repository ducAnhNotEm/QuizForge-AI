"""Minimal FastAPI application for the QuizForge-AI MVP.

This is the integration layer the README and ``docs/API_CONTRACT.md`` already
promise: it wires the existing parsing, indexing, retrieval, generation and
quality-gate modules behind the endpoints the frontend needs.

Storage is abstracted behind ``CourseCatalog``, ``QuestionBank`` and
``ConceptCatalog``, with SQLite implementations used by default through
``AppServices.from_environment()``. ``create_app(services=...)`` accepts
replacements, which keeps tests offline and lets alternative repositories drop
in without touching the routes.

Run locally::

    uvicorn backend.app:app --reload --port 8000

Every response follows the wrapper in ``docs/API_CONTRACT.md`` section 6:

    {"success": true, "data": ..., "message": "..."}
    {"success": false, "error": {"code": ..., "message": ..., "details": {}}}
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import logging
import math
import os
import re
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Sequence

from fastapi import FastAPI, File, Query, Request, UploadFile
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
    DocumentNotFoundInCatalogError,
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
from backend.exam_context import assemble_context
from backend.exam_plan import (
    MAX_EXAM_QUESTIONS,
    MAX_QUESTIONS_PER_BATCH,
    MIN_EXAM_QUESTIONS,
    ExamSlot,
    build_exam_blueprint,
)
from backend.generation import generate_validated_questions
from backend.ingestion import index_document as default_index_document
from backend.learning import (
    DEFAULT_DIAGNOSTIC_QUESTIONS,
    LINEAR_STRATEGY,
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
    QuestionNotEditableError,
    QuestionNotFoundError,
)
from backend.quality_gate import QualityGateError
from backend.rate_limit import SlidingWindowRateLimiter
from backend.redaction import redact_exception, redact_secrets, redact_value
from backend.retrieval import (
    DEFAULT_KEYWORD_WEIGHT,
    DEFAULT_MAX_DISTANCE,
    CourseRetriever,
    RetrievalError,
)
from backend.schemas import (
    BloomLevel,
    CorrectOptionId,
    DifficultyLevel,
    DocumentChunk,
    MIN_EXPLANATION_CHARS,
    MIN_QUESTION_CHARS,
    OptionId,
    ParsedDocument,
    QuestionStatus,
    TargetMCQuestion,
)
from backend.tutor import (
    AssistantStore,
    ConversationLocks,
    InMemoryAssistantStore,
    TutorError,
    TutorLimits,
    TutorService,
    assistant_enabled_from_env,
)

DEFAULT_TOP_K = 5
MAX_TOP_K = 20
MAX_AUTO_CONCEPTS = 8
DEFAULT_SESSION_TTL_DAYS = 7.0
DEFAULT_RATE_LIMIT_PER_MINUTE = 30

logger = logging.getLogger(__name__)


def _parse_non_negative_float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        logger.warning(
            "invalid %s=%r; using %s",
            name,
            raw,
            default,
        )
        return default
    if not math.isfinite(value) or value < 0:
        logger.warning(
            "out-of-range %s=%r; using %s",
            name,
            raw,
            default,
        )
        return default
    return value


def _session_ttl_days() -> float:
    return _parse_non_negative_float_env(
        "QUIZFORGE_SESSION_TTL_DAYS", DEFAULT_SESSION_TTL_DAYS
    )


def _rate_limit_per_minute() -> int:
    raw = os.getenv("QUIZFORGE_RATE_LIMIT_PER_MINUTE", "").strip()
    if not raw:
        return DEFAULT_RATE_LIMIT_PER_MINUTE
    try:
        value = int(raw)
    except ValueError:
        logger.warning(
            "invalid QUIZFORGE_RATE_LIMIT_PER_MINUTE=%r; using %s",
            raw,
            DEFAULT_RATE_LIMIT_PER_MINUTE,
        )
        return DEFAULT_RATE_LIMIT_PER_MINUTE
    if value < 0:
        logger.warning(
            "out-of-range QUIZFORGE_RATE_LIMIT_PER_MINUTE=%r; using %s",
            raw,
            DEFAULT_RATE_LIMIT_PER_MINUTE,
        )
        return DEFAULT_RATE_LIMIT_PER_MINUTE
    return value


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
    assistant_store: AssistantStore = field(default_factory=InMemoryAssistantStore)
    assistant_locks: ConversationLocks = field(default_factory=ConversationLocks)
    rate_limiter: Optional[SlidingWindowRateLimiter] = None
    max_upload_bytes: int = MAX_FILE_SIZE_BYTES
    default_top_k: int = DEFAULT_TOP_K
    neighbor_window: int = 1
    # Blend of lexical overlap into retrieval scores. 0.0 disables it; the
    # default keeps vector similarity dominant while rewarding exact terms.
    keyword_weight: Optional[float] = DEFAULT_KEYWORD_WEIGHT
    # Human-readable description of where courses/questions live. Shown by
    # /api/health so a deployment can tell memory from SQLite at a glance.
    storage_backend: str = "memory"

    @classmethod
    def from_environment(cls) -> "AppServices":
        """Build the default bundle, using SQLite unless told otherwise.

        ``QUIZFORGE_DB_PATH`` selects the database file. The special values
        ``memory``/``:memory:`` keep everything ephemeral (tests, throwaway
        demos). An empty value uses ``backend/data/quizforge.db``.
        """
        configured = os.getenv("QUIZFORGE_DB_PATH", "").strip()
        if configured.lower() in {"memory", ":memory:", "off", "none"}:
            return cls()
        try:
            from backend.storage import (
                SqliteAssistantStore,
                SqliteConceptCatalog,
                SqliteCourseCatalog,
                SqliteDatabase,
                SqliteProfileStore,
                SqliteQuestionBank,
                SqliteSessionStore,
                default_db_path,
            )

            path = Path(configured).expanduser() if configured else default_db_path()
            database = SqliteDatabase(path)
        except Exception:  # pragma: no cover - disk/permission failures
            logger.warning(
                "could not open the SQLite database; falling back to in-memory "
                "storage (data will not survive a restart)",
                exc_info=True,
            )
            return cls()
        session_store = SqliteSessionStore(database)
        try:
            removed = session_store.cleanup_expired()
            if removed:
                logger.info("removed %d expired diagnostic session(s)", removed)
        except Exception:  # pragma: no cover - disk failure at startup
            logger.warning("could not clean up expired sessions", exc_info=True)
        return cls(
            courses=SqliteCourseCatalog(database),
            questions=SqliteQuestionBank(database),
            concepts=SqliteConceptCatalog(database),
            learning=LearningService(
                profile_store=SqliteProfileStore(database),
                session_store=session_store,
                session_ttl_days=_session_ttl_days(),
            ),
            assistant_store=SqliteAssistantStore(database),
            storage_backend=f"sqlite:{database.path}",
        )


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


class UpdateQuestionRequest(BaseModel):
    """Editable fields of a draft question.

    Options are plain texts in A-D order; send ``correct_option_id`` in the
    same request when you reorder them. Omitted (or ``null``) fields stay as-is.
    """

    question: Optional[str] = Field(
        default=None, min_length=MIN_QUESTION_CHARS, max_length=2_000
    )
    options: Optional[list[str]] = Field(
        default=None, min_length=4, max_length=4
    )
    correct_option_id: Optional[CorrectOptionId] = None
    explanation: Optional[str] = Field(
        default=None, min_length=MIN_EXPLANATION_CHARS, max_length=4_000
    )
    difficulty: Optional[DifficultyLevel] = None
    bloom_level: Optional[BloomLevel] = None
    evidence_quote: Optional[str] = Field(default=None, max_length=2_000)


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


class CreateExamRequest(BaseModel):
    """Generate one full-coverage exam and open its linear session."""

    learner_id: str = Field(default="local-learner", min_length=1, max_length=100)
    question_count: Optional[int] = Field(
        default=None,
        ge=MIN_EXAM_QUESTIONS,
        le=MAX_EXAM_QUESTIONS,
        description="Bỏ trống để số câu co giãn theo lượng tài liệu.",
    )
    language: Literal["vi", "en"] = "vi"


class AssistantChatRequest(BaseModel):
    """One tutor turn. Length is checked in the service so the limit can be
    configured by environment while still returning the contract error code."""

    learner_id: str = Field(default="local-learner", min_length=1, max_length=100)
    document_id: Optional[str] = Field(default=None, max_length=100)
    conversation_id: Optional[str] = Field(default=None, max_length=100)
    message: str = Field(min_length=1, max_length=10_000)
    mode: Literal["qa", "explain", "summary"] = "qa"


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
        *,
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        self.headers = headers or {}


_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{7,127}$")
_REQUEST_ID_VAR: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "quizforge_request_id", default=None
)


def _normalize_request_id(raw: Optional[str]) -> str:
    if raw:
        candidate = raw.strip()
        if _REQUEST_ID_PATTERN.fullmatch(candidate):
            return candidate
    return uuid.uuid4().hex


def _current_request_id() -> Optional[str]:
    return _REQUEST_ID_VAR.get()


def _log_json(level: int, payload: dict[str, Any], *, extra_text: str = "") -> None:
    message = json.dumps(payload, ensure_ascii=False)
    if extra_text:
        message = f"{message}\n{extra_text}"
    logger.log(level, message, extra={"request_id": payload.get("request_id")})


def _log_unexpected_error(
    exc: BaseException,
    *,
    request_id: Optional[str],
    method: str,
    path: str,
) -> None:
    from logging import ERROR

    _log_json(
        ERROR,
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "ERROR",
            "event": "unhandled_error",
            "request_id": request_id,
            "method": method,
            "path": path,
        },
        extra_text=redact_exception(exc),
    )


class RequestIdMiddleware:
    """Attach a safe request id, structured request logging, and JSON 500 fallback."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        raw_request_id = None
        for key, value in scope.get("headers") or []:
            if key.lower() == b"x-request-id":
                raw_request_id = value.decode("latin-1", errors="ignore")
                break
        request_id = _normalize_request_id(raw_request_id)
        scope.setdefault("state", {})["request_id"] = request_id
        token = _REQUEST_ID_VAR.set(request_id)
        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_with_request_id(message):
            nonlocal status_code, response_started
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status", 500))
                response_started = True
                headers = [
                    (key, value)
                    for key, value in message.get("headers") or []
                    if key.lower() != b"x-request-id"
                ]
                headers.append(
                    (b"x-request-id", request_id.encode("latin-1", errors="ignore"))
                )
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception as exc:
            if response_started:
                raise
            status_code = 500
            _log_unexpected_error(
                exc,
                request_id=request_id,
                method=str(scope.get("method", "")),
                path=str(scope.get("path", "")),
            )
            response = _error_response(
                500,
                "INTERNAL_ERROR",
                "Máy chủ gặp lỗi không mong muốn. Vui lòng thử lại.",
                request_id=request_id,
            )
            await response(scope, receive, send_with_request_id)
        finally:
            _REQUEST_ID_VAR.reset(token)
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            _log_json(
                logging.INFO,
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "level": "INFO",
                    "event": "http_request",
                    "request_id": request_id,
                    "method": str(scope.get("method", "")),
                    "path": str(scope.get("path", "")),
                    "status": status_code,
                    "duration_ms": duration_ms,
                },
            )


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details=None,
    *,
    request_id: Optional[str] = None,
    headers: Optional[dict[str, str]] = None,
) -> JSONResponse:
    safe_details = redact_value(dict(details or {}))
    resolved_request_id = request_id or _current_request_id()
    if resolved_request_id:
        safe_details.setdefault("request_id", resolved_request_id)
    response = JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": {
                "code": code,
                "message": redact_secrets(message),
                "details": safe_details,
            },
        },
        headers=headers,
    )
    if resolved_request_id:
        response.headers["X-Request-ID"] = resolved_request_id
    return response


def _rate_limit_identity(request: Request, learner_id: Optional[str] = None) -> str:
    if learner_id and learner_id.strip():
        return f"learner:{learner_id.strip()[:100]}"
    host = request.client.host if request.client is not None else None
    return f"ip:{host or 'unknown'}"


def _enforce_rate_limit(
    request: Request,
    app: FastAPI,
    endpoint: str,
    *,
    learner_id: Optional[str] = None,
) -> None:
    limiter = getattr(app.state, "rate_limiter", None)
    if limiter is None:
        return
    result = limiter.check(endpoint, _rate_limit_identity(request, learner_id))
    if result.allowed:
        return
    retry_after = max(1, math.ceil(result.retry_after_seconds))
    raise ApiError(
        429,
        "RATE_LIMITED",
        "Thao tác quá nhanh. Vui lòng thử lại sau ít giây.",
        {
            "scope": endpoint,
            "limit_per_minute": limiter.limit_per_minute,
            "retry_after_seconds": retry_after,
        },
        headers={"Retry-After": str(retry_after)},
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


def _ensure_assistant_enabled() -> None:
    if not assistant_enabled_from_env():
        raise ApiError(
            503,
            "ASSISTANT_DISABLED",
            "Trợ lý học tập đang tạm tắt.",
            {"enabled": False},
        )


def _tutor_service(
    app: FastAPI,
    services: AppServices,
    *,
    retriever: Optional[CourseRetriever] = None,
) -> TutorService:
    return TutorService(
        store=services.assistant_store,
        courses=services.courses,
        retriever=retriever,
        learning=services.learning,
        llm_client=services.llm_client,
        limits=TutorLimits.from_env(),
        keyword_weight=services.keyword_weight,
        neighbor_window=services.neighbor_window,
        locks=services.assistant_locks,
    )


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
    services = services or AppServices.from_environment()
    try:
        services.learning.cleanup_expired_sessions()
    except Exception:  # pragma: no cover - disk failure at startup
        logger.warning("could not clean up expired sessions", exc_info=True)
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
    app.state.upload_locks = None
    app.state.exam_locks = None
    app.state.rate_limiter = services.rate_limiter or SlidingWindowRateLimiter(
        limit_per_minute=_rate_limit_per_minute()
    )

    _register_error_handlers(app)
    _register_cors(app)
    app.add_middleware(RequestIdMiddleware)

    # ------------------------------------------------------------- health

    @app.get("/api/health")
    async def health() -> JSONResponse:
        return _ok(
            {
                "status": "ok",
                "prompt_version": PROMPT_VERSION,
                "question_count": len(services.questions),
                "storage": services.storage_backend,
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
        services.courses.get_course(course_id)
        file_name = Path(file.filename or "upload").name
        suffix = Path(file_name).suffix.lower().lstrip(".")
        if suffix not in SUPPORTED_EXTENSIONS:
            raise ApiError(
                422,
                "UNSUPPORTED_FILE_TYPE",
                "Chỉ hỗ trợ file .pdf, .docx, .txt",
                {"file_name": file_name},
            )

        # Serialize uploads per course so the duplicate-hash check and the
        # index write cannot interleave for the same course, while uploads to
        # different courses can still run concurrently.
        async with _resource_lock(app, "upload_locks", course_id):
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

    @app.delete("/api/courses/{course_id}/documents/{doc_id}")
    async def delete_course_document(
        course_id: str, doc_id: str
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        record = services.courses.get_document(doc_id)
        if record is None or record.course_id != course_id:
            raise ApiError(
                404,
                "DOCUMENT_NOT_FOUND",
                "Không tìm thấy tài liệu trong môn học",
                {"course_id": course_id, "doc_id": doc_id},
            )

        # Remove the searchable chunks first so a deleted document can never
        # surface as a citation. A missing vector store (for example tests or
        # an unconfigured embedding provider) is not fatal.
        vectors_deleted = False
        try:
            retriever = _get_retriever(app, services)
        except ApiError:
            retriever = None
            logger.warning(
                "deleting document %s without cleaning vectors: "
                "vector store is unavailable",
                doc_id,
                exc_info=True,
            )
        store = getattr(retriever, "vector_store", None)
        delete_vectors = getattr(store, "delete_document", None)
        if callable(delete_vectors):
            await run_in_threadpool(
                delete_vectors, course_id=course_id, doc_id=doc_id
            )
            vectors_deleted = True

        services.courses.delete_document(course_id, doc_id)
        services.concepts.remove_document(course_id, doc_id)
        # Grounded questions cite the deleted document; keeping them would let
        # a later exam reuse evidence that no longer exists.
        questions_deleted = services.questions.delete_document(course_id, doc_id)
        return _ok(
            {
                **_document_data(record),
                "vectors_deleted": vectors_deleted,
                "questions_deleted": questions_deleted,
            },
            "Đã xóa tài liệu",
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

    # ------------------------------------------------------ assistant tutor

    @app.post("/api/courses/{course_id}/assistant/chat")
    async def assistant_chat(
        course_id: str,
        payload: AssistantChatRequest,
        request: Request,
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        _ensure_assistant_enabled()
        _enforce_rate_limit(
            request, app, "assistant.chat", learner_id=payload.learner_id
        )
        retriever = _get_retriever(app, services)
        service = _tutor_service(app, services, retriever=retriever)
        questions = await run_in_threadpool(
            services.questions.list, course_id
        )
        answer = await service.answer(
            course_id=course_id,
            learner_id=payload.learner_id,
            message=payload.message,
            document_id=payload.document_id,
            conversation_id=payload.conversation_id,
            mode=payload.mode,
            questions=questions,
        )
        return _ok(answer.model_dump(mode="json"))

    @app.get("/api/courses/{course_id}/assistant/conversations")
    async def list_assistant_conversations(
        course_id: str,
        learner_id: str = Query(default="local-learner", min_length=1, max_length=100),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        _ensure_assistant_enabled()
        service = _tutor_service(app, services)
        conversations = await service.list_conversations(
            course_id=course_id,
            learner_id=learner_id,
            limit=limit,
        )
        return _ok(
            [item.model_dump(mode="json") for item in conversations]
        )

    @app.get(
        "/api/courses/{course_id}/assistant/conversations/{conversation_id}"
    )
    async def get_assistant_conversation(
        course_id: str,
        conversation_id: str,
        learner_id: str = Query(default="local-learner", min_length=1, max_length=100),
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        _ensure_assistant_enabled()
        service = _tutor_service(app, services)
        conversation = await service.get_conversation(
            course_id=course_id,
            learner_id=learner_id,
            conversation_id=conversation_id,
        )
        return _ok(conversation.model_dump(mode="json"))

    @app.delete(
        "/api/courses/{course_id}/assistant/conversations/{conversation_id}"
    )
    async def delete_assistant_conversation(
        course_id: str,
        conversation_id: str,
        learner_id: str = Query(default="local-learner", min_length=1, max_length=100),
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        _ensure_assistant_enabled()
        service = _tutor_service(app, services)
        await service.delete_conversation(
            course_id=course_id,
            learner_id=learner_id,
            conversation_id=conversation_id,
        )
        return _ok(
            {"deleted": True, "conversation_id": conversation_id},
            "Đã xóa hội thoại",
        )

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
    async def generate(
        course_id: str,
        payload: GenerateQuestionsRequest,
        request: Request,
    ) -> JSONResponse:
        course = services.courses.get_course(course_id)
        _enforce_rate_limit(request, app, "questions.generate")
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

    @app.patch("/api/questions/{question_id}")
    async def update_question(
        question_id: str, payload: UpdateQuestionRequest
    ) -> JSONResponse:
        changes: dict[str, Any] = {}
        if payload.question is not None:
            changes["question"] = payload.question
        if payload.options is not None:
            changes["options"] = [
                {"id": label, "text": text}
                for label, text in zip(("A", "B", "C", "D"), payload.options)
            ]
        if payload.correct_option_id is not None:
            changes["correct_option_id"] = payload.correct_option_id
        if payload.explanation is not None:
            changes["explanation"] = payload.explanation
        if payload.difficulty is not None:
            changes["difficulty"] = payload.difficulty
        if payload.bloom_level is not None:
            changes["bloom_level"] = payload.bloom_level
        if payload.evidence_quote is not None:
            changes["evidence_quote"] = payload.evidence_quote

        question = services.questions.update(question_id, changes)
        return _ok(_question_data(question), "Đã cập nhật câu hỏi")

    # ------------------------------------------------------------ exam flow

    async def _create_exam_impl(
        course_id: str, payload: CreateExamRequest
    ) -> JSONResponse:
        """Generate a full-coverage exam and open its linear session.

        The old ``/questions/generate`` endpoint remains for compatibility with
        the question-bank flow. This endpoint is what the learner-facing exam
        button calls: it samples the whole course, builds an easy -> hard Bloom
        blueprint, auto-accepts questions that pass the quality gate, and opens
        a session restricted to exactly those questions.
        """
        course = services.courses.get_course(course_id)
        retriever = _get_retriever(app, services)
        documents = services.courses.list_documents(course_id)
        if not documents:
            raise ApiError(
                422,
                "NO_CONTEXT",
                "Hãy tải tài liệu lên môn học trước khi tạo đề kiểm tra",
                {"course_id": course_id},
            )

        retrieval = await run_in_threadpool(
            retriever.retrieve_fallback,
            course_id=course_id,
            top_k=MAX_EXAM_QUESTIONS,
        )
        chunks = list(retrieval.chunks)
        if not chunks:
            raise ApiError(
                422,
                "NO_CONTEXT",
                "Chưa có đoạn tài liệu nào được lập chỉ mục cho môn học này",
                {"course_id": course_id},
            )

        access = services.learning.exam_access(
            course_id=course_id, learner_id=payload.learner_id
        )
        blueprint = build_exam_blueprint(
            chunks,
            question_count=payload.question_count,
            max_bloom_level=access.max_bloom_level,
        )
        bloom_order = {level: index for index, level in enumerate(BloomLevel)}
        allowed_levels = [
            level
            for level in BloomLevel
            if bloom_order[level] <= bloom_order[access.max_bloom_level]
        ]

        existing = services.questions.list(course_id)
        existing_ids = {question.id for question in existing}
        existing_stems = [question.question for question in existing]
        course_concepts = services.concepts.list(course_id)

        accepted: list[TargetMCQuestion] = []
        stored: list[TargetMCQuestion] = []
        reused: list[TargetMCQuestion] = []
        reused_slot_indices: set[int] = set()
        fallback: list[TargetMCQuestion] = []
        rejected_count = 0
        failed_batches: list[dict[str, object]] = []
        generation_meta: dict[str, object] = {}
        retried_slots = 0
        recovered_slots = 0
        # Top-ups are capped: they repair coverage, not replace the main batches.
        max_topup_slots = 20

        async def _generate_batch(
            llm_client: LLMClient,
            batch,
            *,
            target: str = "accepted",
            ignore_bank_stems: bool = False,
        ) -> None:
            nonlocal rejected_count
            batch_chunks = [slot.chunk for slot in batch]
            # Source ids are assigned by ``assemble_context`` after deduping and
            # re-sorting chunks, so the plan must resolve the real id per chunk
            # instead of assuming input order.
            context = assemble_context(batch_chunks)
            source_by_chunk: dict[str, str] = {}
            for source in context.sources:
                source_by_chunk.setdefault(source.chunk_id, source.source_id)
            plan = [
                (
                    slot.bloom_level,
                    slot.difficulty,
                    source_by_chunk.get(slot.chunk.chunk_id),
                )
                for slot in batch
            ]
            # A last-resort fallback may reuse a stem already in the bank: it is
            # served in this exam only, never written back, so a hard-to-cover
            # chunk cannot silently disappear from the exam. It still must not
            # duplicate a question already served in this exam.
            if ignore_bank_stems:
                gate_stems = [
                    question.question
                    for question in [*accepted, *reused, *fallback]
                ]
            else:
                gate_stems = existing_stems
            outcome = await generate_validated_questions(
                context,
                course_name=course.name,
                course_id=course_id,
                bloom_level=batch[0].bloom_level,
                difficulty=batch[0].difficulty,
                llm_client=llm_client,
                count=len(batch),
                language=payload.language,
                plan=plan,
                status=QuestionStatus.ACCEPTED,
                existing_stems=gate_stems,
            )
            tag_questions(outcome.quality.questions, course_concepts)
            if target == "fallback":
                # A fallback may duplicate a bank question on purpose, but it must
                # not duplicate another question already served in this exam.
                blocked_ids = {
                    question.id
                    for question in [*accepted, *reused, *fallback]
                }
            else:
                blocked_ids = existing_ids
            fresh = [
                question
                for question in outcome.quality.questions
                if question.id not in blocked_ids
            ]
            if target == "fallback":
                fallback.extend(fresh)
            else:
                accepted.extend(fresh)
                # Persist each successful batch immediately. A later timeout or
                # provider outage must not throw away questions already produced;
                # they stay in the bank and the next exam can reuse them.
                if fresh:
                    stored.extend(services.questions.add_many(fresh))
                existing_stems.extend(question.question for question in fresh)
            existing_ids.update(question.id for question in fresh)
            rejected_count += len(outcome.quality.rejected)
            if ignore_bank_stems:
                reasons = "; ".join(
                    rejection.reason
                    for rejection in outcome.quality.rejected[:3]
                )
                logger.warning(
                    "exam fallback batch %s: raw=%s accepted=%s rejected=%s%s%s",
                    batch[0].index,
                    outcome.quality.raw_question_count,
                    len(outcome.quality.questions),
                    len(outcome.quality.rejected),
                    f" ({reasons})" if reasons else "",
                    (
                        f" refusal={outcome.quality.refusal_reason[:160]}"
                        if outcome.quality.refusal_reason
                        else ""
                    ),
                )
            if outcome.quality.rejected:
                logger.info(
                    "exam batch %s rejected %s/%s: %s",
                    batch[0].index,
                    len(outcome.quality.rejected),
                    len(batch),
                    "; ".join(
                        rejection.reason
                        for rejection in outcome.quality.rejected[:3]
                    ),
                )
            if not generation_meta:
                generation_meta.update(
                    {
                        "provider": outcome.generation.provider,
                        "model": outcome.generation.model,
                        "prompt_version": outcome.generation.prompt_version,
                    }
                )

        def _covered_chunks() -> set[str]:
            return {
                ref.chunk_id
                for question in [*accepted, *reused, *fallback]
                for ref in question.source_refs
                if ref.chunk_id
            }

        def _covered_tiers() -> set[BloomLevel]:
            return {
                question.bloom_level
                for question in [*accepted, *reused, *fallback]
            }

        def _reuse_existing() -> None:
            """Fill gaps from the course bank before asking the model again.

            The bank already holds grounded questions from earlier exams. Reusing
            one for a chunk/tier the new exam missed is cheaper and more reliable
            than another LLM call, and it keeps every exam covering the material.
            Only unlocked tiers are eligible: a bank question from a locked tier
            must never slip into a gated exam.
            """
            covered = _covered_chunks()
            covered_tiers = _covered_tiers()
            planned_chunk_ids = {slot.chunk.chunk_id for slot in blueprint.slots}
            used_ids = {question.id for question in reused}
            pool = [
                question
                for question in existing
                if question.status == QuestionStatus.ACCEPTED
            ]

            for level in allowed_levels:
                if level in covered_tiers:
                    continue
                for question in pool:
                    if question.id in used_ids or question.bloom_level != level:
                        continue
                    reused.append(question)
                    used_ids.add(question.id)
                    covered_tiers.add(level)
                    covered.update(
                        ref.chunk_id for ref in question.source_refs if ref.chunk_id
                    )
                    break

            for chunk_id in planned_chunk_ids:
                if chunk_id in covered:
                    continue
                for question in pool:
                    if question.id in used_ids:
                        continue
                    if question.bloom_level not in allowed_levels:
                        continue
                    if any(
                        ref.chunk_id == chunk_id for ref in question.source_refs
                    ):
                        reused.append(question)
                        used_ids.add(question.id)
                        covered.add(chunk_id)
                        covered_tiers.add(question.bloom_level)
                        break

        def _prefill_existing() -> None:
            """Reuse accepted bank questions that match planned slots exactly.

            Matching both the chunk and the Bloom tier preserves the blueprint's
            coverage and easy -> hard ramp while skipping paid LLM calls for
            slots the course bank can already fill. Only unlocked tiers are
            eligible, and each question is used at most once per exam.
            """
            pool = [
                question
                for question in existing
                if question.status == QuestionStatus.ACCEPTED
                and question.bloom_level in allowed_levels
            ]
            if not pool:
                return
            used_ids = {question.id for question in reused}
            for slot in blueprint.slots:
                chunk_id = slot.chunk.chunk_id
                match = next(
                    (
                        question
                        for question in pool
                        if question.id not in used_ids
                        and question.bloom_level == slot.bloom_level
                        and any(
                            ref.chunk_id == chunk_id
                            for ref in question.source_refs
                        )
                    ),
                    None,
                )
                if match is None:
                    continue
                reused.append(match)
                used_ids.add(match.id)
                reused_slot_indices.add(slot.index)

        def _pending_batches() -> list[list[ExamSlot]]:
            pending = [
                slot
                for slot in blueprint.slots
                if slot.index not in reused_slot_indices
            ]
            return [
                pending[offset : offset + MAX_QUESTIONS_PER_BATCH]
                for offset in range(0, len(pending), MAX_QUESTIONS_PER_BATCH)
            ]

        def _topup_slots() -> list:
            """Slots that repair a missing Bloom tier or an uncovered chunk."""
            covered = _covered_chunks()
            covered_tiers = _covered_tiers()
            bloom_order = {level: index for index, level in enumerate(BloomLevel)}
            candidates = []

            # First one slot per untested Bloom tier, so "create" is not lost
            # just because its question failed the gate. Locked tiers never get
            # a slot: the blueprint already contains no locked-tier slots.
            for level in allowed_levels:
                if level in covered_tiers:
                    continue
                for slot in blueprint.slots:
                    if slot.bloom_level == level:
                        candidates.append(slot)
                        break

            # Then the easiest slot for every chunk no accepted question cites.
            easiest_by_chunk: dict[str, object] = {}
            for slot in blueprint.slots:
                current = easiest_by_chunk.get(slot.chunk.chunk_id)
                if current is None or (
                    bloom_order[slot.bloom_level]
                    < bloom_order[current.bloom_level]
                ):
                    easiest_by_chunk[slot.chunk.chunk_id] = slot
            for chunk_id, slot in easiest_by_chunk.items():
                if chunk_id not in covered and slot not in candidates:
                    candidates.append(slot)
            return candidates

        def _fallback_slots() -> list:
            """Last-resort repair slots.

            A chunk that still has no question is downgraded to a recall slot:
            re-asking the same hard tier that already failed usually wastes a
            call, while a simple question grounded in the chunk can still cover
            it. Slots that only repair a missing Bloom tier keep their tier.
            """
            covered = _covered_chunks()
            candidates = []
            for slot in _topup_slots():
                if slot.chunk.chunk_id in covered:
                    candidates.append(slot)
                    continue
                candidates.append(
                    ExamSlot(
                        index=slot.index,
                        bloom_level=BloomLevel.REMEMBER,
                        difficulty=DifficultyLevel.EASY,
                        chunk=slot.chunk,
                    )
                )
            return candidates

        async def _run_batches(llm_client: LLMClient) -> None:
            nonlocal retried_slots, recovered_slots
            for batch in _pending_batches():
                try:
                    await _generate_batch(llm_client, batch)
                except LLMConfigurationError:
                    # A broken provider configuration will fail every batch;
                    # surface it instead of returning a misleading partial exam.
                    raise
                except (QualityGateError, LLMError) as exc:
                    failed_batches.append(
                        {"index": batch[0].index, "reason": str(exc)}
                    )

            # Reuse existing bank questions for gaps before spending more calls.
            _reuse_existing()

            # Two repair passes: a batch can recover several missing chunks at
            # once, and one retry is enough to cover the leftovers that failed
            # for a transient formatting reason.
            for _ in range(2):
                candidates = _topup_slots()
                if not candidates or retried_slots >= max_topup_slots:
                    break
                for offset in range(0, len(candidates), MAX_QUESTIONS_PER_BATCH):
                    batch = candidates[offset : offset + MAX_QUESTIONS_PER_BATCH]
                    # Drop slots that an earlier repair batch already covered.
                    covered = _covered_chunks()
                    covered_tiers = _covered_tiers()
                    batch = [
                        slot
                        for slot in batch
                        if slot.chunk.chunk_id not in covered
                        or slot.bloom_level not in covered_tiers
                    ]
                    if not batch or retried_slots >= max_topup_slots:
                        break
                    before = len(accepted)
                    try:
                        await _generate_batch(llm_client, batch)
                    except LLMConfigurationError:
                        raise
                    except (QualityGateError, LLMError) as exc:
                        failed_batches.append(
                            {
                                "index": batch[0].index,
                                "reason": str(exc),
                                "retry": True,
                            }
                        )
                    retried_slots += len(batch)
                    recovered_slots += max(0, len(accepted) - before)

            # Last resort: if a chunk still has no question, generate one that may
            # duplicate a bank stem. It is used in this exam only and is never
            # stored, so coverage wins over the bank's stem-uniqueness rule.
            planned_ids = {slot.chunk.chunk_id for slot in blueprint.slots}
            logger.warning(
                "exam repair start: covered=%s/%s tiers=%s candidates=%s",
                len(_covered_chunks() & planned_ids),
                len(planned_ids),
                sorted(level.value for level in _covered_tiers()),
                len(_fallback_slots()),
            )
            for _ in range(2):
                candidates = _fallback_slots()
                if not candidates:
                    break
                for offset in range(0, len(candidates), MAX_QUESTIONS_PER_BATCH):
                    batch = candidates[offset : offset + MAX_QUESTIONS_PER_BATCH]
                    covered = _covered_chunks()
                    covered_tiers = _covered_tiers()
                    batch = [
                        slot
                        for slot in batch
                        if slot.chunk.chunk_id not in covered
                        or slot.bloom_level not in covered_tiers
                    ]
                    if not batch:
                        continue
                    before = len(accepted) + len(fallback)
                    try:
                        await _generate_batch(
                            llm_client,
                            batch,
                            target="fallback",
                            ignore_bank_stems=True,
                        )
                    except LLMConfigurationError:
                        raise
                    except (QualityGateError, LLMError) as exc:
                        failed_batches.append(
                            {
                                "index": batch[0].index,
                                "reason": str(exc),
                                "retry": True,
                                "fallback": True,
                            }
                        )
                    retried_slots += len(batch)
                    recovered_slots += (
                        len(accepted) + len(fallback) - before
                    )

        _prefill_existing()
        if _pending_batches():
            if services.llm_client is not None:
                await _run_batches(services.llm_client)
            else:
                async with LLMClient.from_env() as llm_client:
                    await _run_batches(llm_client)

        # A plan can have more slots than chunks, and a locked tier can block the
        # only bank question for a chunk. Coverage repair can therefore leave the
        # exam one or two questions short of the blueprint. Fill the count from
        # the bank without exceeding the plan; coverage wins over exact sizing,
        # so this only adds questions, never removes covered ones.
        target_count = len(blueprint.slots)
        current_count = len(stored) + len(reused) + len(fallback)
        if current_count < target_count:
            used_ids = {question.id for question in (*accepted, *reused)}
            allowed = set(allowed_levels)
            for question in existing:
                if current_count >= target_count:
                    break
                if question.status != QuestionStatus.ACCEPTED:
                    continue
                if question.id in used_ids or question.bloom_level not in allowed:
                    continue
                reused.append(question)
                used_ids.add(question.id)
                current_count += 1

        if len(stored) + len(reused) + len(fallback) < MIN_EXAM_QUESTIONS:
            raise ApiError(
                502,
                "EXAM_GENERATION_FAILED",
                (
                    "Không sinh đủ "
                    f"{MIN_EXAM_QUESTIONS} câu hỏi hợp lệ để tạo đề kiểm tra"
                ),
                {
                    "planned": len(blueprint.slots),
                    "stored": len(stored),
                    "accepted": len(accepted),
                    "reused": len(reused),
                    "fallback": len(fallback),
                    "minimum": MIN_EXAM_QUESTIONS,
                    "rejected": rejected_count,
                    "failed_batches": failed_batches,
                },
            )

        # Top-up batches can recover a lower tier after a higher one, so sort the
        # final set: the linear session must stay easy -> hard end to end.
        difficulty_order = {
            DifficultyLevel.EASY: 0,
            DifficultyLevel.MEDIUM: 1,
            DifficultyLevel.HARD: 2,
        }

        def _exam_sort_key(question: TargetMCQuestion) -> tuple[int, int]:
            return (
                bloom_order[question.bloom_level],
                difficulty_order[question.difficulty],
            )

        exam_questions = sorted(
            [*stored, *reused, *fallback], key=_exam_sort_key
        )
        session = services.learning.start_diagnostic(
            course_id=course_id,
            learner_id=payload.learner_id,
            questions=exam_questions,
            question_count=len(exam_questions),
            strategy=LINEAR_STRATEGY,
            question_ids=[question.id for question in exam_questions],
        )

        sampled_chunk_ids = {chunk.chunk_id for chunk in chunks}
        used_chunk_ids = _covered_chunks() & sampled_chunk_ids
        planned_chunk_ids = {slot.chunk.chunk_id for slot in blueprint.slots}
        return _ok(
            {
                "session": session.model_dump(mode="json"),
                "blueprint": blueprint.summary(),
                "access": {
                    "placement": access.placement,
                    "max_bloom_level": access.max_bloom_level.value,
                    "gate": access.gate.model_dump(mode="json"),
                },
                "coverage": {
                    "documents": len(documents),
                    "chunks_total": (
                        retrieval.total_chunks
                        if retrieval.total_chunks is not None
                        else len(chunks)
                    ),
                    "chunks_sampled": len(chunks),
                    "chunks_planned": len(planned_chunk_ids),
                    "chunks_used": len(used_chunk_ids),
                    "questions_planned": len(blueprint.slots),
                    "questions_generated": len(stored),
                    "questions_reused": len(reused),
                    "questions_fallback": len(fallback),
                    "questions_total": len(exam_questions),
                    "rejected": rejected_count,
                    "failed_batches": len(failed_batches),
                    "retried_slots": retried_slots,
                    "recovered_slots": recovered_slots,
                },
                "generation": generation_meta,
            },
            (
                f"Đã tạo đề khảo sát {len(exam_questions)} câu, đủ 6 mức nhận thức"
                if access.placement
                else (
                    f"Đã tạo đề {len(exam_questions)} câu trong "
                    f"{len(allowed_levels)} mức đã mở khóa"
                )
            ),
            status_code=201,
        )

    @app.post("/api/courses/{course_id}/exams", status_code=201)
    async def create_exam(
        course_id: str,
        payload: CreateExamRequest,
        request: Request,
    ) -> JSONResponse:
        services.courses.get_course(course_id)
        _enforce_rate_limit(
            request, app, "exams", learner_id=payload.learner_id
        )
        # One exam generation per course at a time: otherwise two concurrent
        # clicks can both pay for LLM batches, race on unique question stems,
        # and turn the loser into a confusing 409 error.
        async with _resource_lock(app, "exam_locks", course_id):
            return await _create_exam_impl(course_id, payload)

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


def _resource_lock(app: FastAPI, bucket: str, key: str) -> asyncio.Lock:
    """Return a lazily created lock bound to the current event loop.

    ``asyncio.Lock`` binds to a loop on first contention. Creating it at app
    construction breaks test clients (and reloads) that run requests on more
    than one loop, so bind lazily and replace the bucket when the loop changes.
    Locking per resource key keeps unrelated courses from blocking each other.
    """
    loop = asyncio.get_running_loop()
    state = getattr(app.state, bucket, None)
    if state is None or state[0] is not loop:
        state = (loop, {})
        setattr(app.state, bucket, state)
    locks: dict[str, asyncio.Lock] = state[1]
    lock = locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        locks[key] = lock
    return lock


def _retrieval_max_distance() -> float:
    """Largest cosine distance accepted as a search hit.

    The 0.45 default is calibrated for the Ollama ``embeddinggemma`` space.
    Other embedding families (for example OpenAI's ``text-embedding-3-small``)
    spread relevant pairs further apart, so deployments can raise the cutoff
    with ``QUIZFORGE_RETRIEVAL_MAX_DISTANCE`` without editing code.
    """
    raw = os.getenv("QUIZFORGE_RETRIEVAL_MAX_DISTANCE", "").strip()
    if not raw:
        return DEFAULT_MAX_DISTANCE
    try:
        value = float(raw)
    except ValueError as exc:
        raise ApiError(
            503,
            "SERVICE_UNAVAILABLE",
            "QUIZFORGE_RETRIEVAL_MAX_DISTANCE phải là một số không âm",
            {"value": raw},
        ) from exc
    if value < 0 or not math.isfinite(value):
        raise ApiError(
            503,
            "SERVICE_UNAVAILABLE",
            "QUIZFORGE_RETRIEVAL_MAX_DISTANCE phải là một số không âm",
            {"value": raw},
        )
    return value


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
                embedder=embedder,
                vector_store=store,
                default_max_distance=_retrieval_max_distance(),
            )
        return app.state.retriever_cache


def _register_cors(app: FastAPI) -> None:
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
            expose_headers=["X-Request-ID"],
        )


def _register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def handle_api_error(request, exc: ApiError) -> JSONResponse:
        return _error_response(
            exc.status_code,
            exc.code,
            exc.message,
            exc.details,
            headers=exc.headers,
        )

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

    @app.exception_handler(DocumentNotFoundInCatalogError)
    async def handle_catalog_document_not_found(
        request, exc: DocumentNotFoundInCatalogError
    ) -> JSONResponse:
        return _error_response(404, "DOCUMENT_NOT_FOUND", str(exc))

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

    @app.exception_handler(QuestionNotEditableError)
    async def handle_question_not_editable(
        request, exc: QuestionNotEditableError
    ) -> JSONResponse:
        return _error_response(409, "QUESTION_NOT_EDITABLE", str(exc))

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

    @app.exception_handler(TutorError)
    async def handle_tutor_error(request, exc: TutorError) -> JSONResponse:
        return _error_response(
            exc.status_code, exc.code, exc.message, exc.details
        )

    @app.exception_handler(ValueError)
    async def handle_value_error(request, exc: ValueError) -> JSONResponse:
        return _error_response(422, "INVALID_QUESTION", str(exc))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request, exc: Exception) -> JSONResponse:
        # Keep the JSON envelope even for unexpected failures so the UI shows a
        # readable message instead of an "invalid JSON response" parse error.
        # Details stay in server logs; clients only get a correlation hint.
        request_id = getattr(request.state, "request_id", None) or _current_request_id()
        _log_unexpected_error(
            exc,
            request_id=request_id,
            method=request.method,
            path=request.url.path,
        )
        return _error_response(
            500,
            "INTERNAL_ERROR",
            "Máy chủ gặp lỗi không mong muốn. Vui lòng thử lại.",
            request_id=request_id,
        )


app = create_app()
