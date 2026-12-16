"""SQLite persistence for the stores that used to live only in RAM.

``backend.catalog``, ``backend.question_bank``, ``backend.concepts`` and
``backend.learning`` shipped thread-safe in-memory reference implementations so
the MVP could run before a database was chosen. This module is that database:
it implements the same small APIs on top of one SQLite connection, so
``create_app`` can swap the storage layer without touching any route.

Design notes:

* Models stay the source of truth. Rows carry the model as JSON in a
  ``payload`` column, while a few scalar columns (``course_id``, ``sha256``,
  ``status``, ``stem_key``) exist only to index and enforce uniqueness.
* All repositories share one :class:`SqliteDatabase`, which makes ``:memory:``
  databases and cross-repository transactions work, and keeps SQLite's
  single-writer behaviour behind one lock.
* The schema is applied idempotently on open and tracked in
  ``schema_version``; an existing database file without the current version is
  copied aside (``<name>.bak-<timestamp>``) before the schema is applied.

Typical use::

    db = SqliteDatabase("backend/data/quizforge.db")
    services = AppServices(
        courses=SqliteCourseCatalog(db),
        questions=SqliteQuestionBank(db),
        concepts=SqliteConceptCatalog(db),
        learning=LearningService(profile_store=SqliteProfileStore(db)),
        storage_backend=f"sqlite:{db.path}",
    )
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

from backend.catalog import (
    CatalogError,
    Course,
    CourseNotFoundError,
    DocumentNotFoundInCatalogError,
    DocumentRecord,
    DuplicateDocumentError,
    make_course_id,
    make_document_id,
)
from backend.concepts import (
    DEFAULT_MAX_CONCEPTS,
    DEFAULT_MIN_FREQUENCY,
    ConceptConflictError,
    ConceptNotFoundError,
    ConceptRecord,
    extract_concepts,
    fold_text,
)
from backend.mcq_parsing import canon_text
from backend.question_bank import (
    DuplicateQuestionError,
    QuestionNotEditableError,
    QuestionNotFoundError,
    apply_question_edits,
)
from backend.schemas import DocumentChunk, QuestionStatus, RetrievedChunk, TargetMCQuestion
from backend.tutor import AssistantConversation, AssistantMessage

DEFAULT_DB_FILENAME = "quizforge.db"
SCHEMA_VERSION = 2

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS courses (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    doc_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (course_id, sha256)
);
CREATE INDEX IF NOT EXISTS idx_documents_course ON documents (course_id);

CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    status TEXT NOT NULL,
    stem_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (course_id, stem_key)
);
CREATE INDEX IF NOT EXISTS idx_questions_course_status
    ON questions (course_id, status);

CREATE TABLE IF NOT EXISTS concepts (
    concept_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_concepts_course ON concepts (course_id);

CREATE TABLE IF NOT EXISTS learner_profiles (
    course_id TEXT NOT NULL,
    learner_id TEXT NOT NULL,
    updated_at TEXT,
    payload TEXT NOT NULL,
    PRIMARY KEY (course_id, learner_id)
);

CREATE TABLE IF NOT EXISTS diagnostic_sessions (
    session_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    learner_id TEXT NOT NULL,
    status TEXT NOT NULL,
    payload TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    expires_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_sessions_course_learner
    ON diagnostic_sessions (course_id, learner_id);

CREATE TABLE IF NOT EXISTS assistant_conversations (
    conversation_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL,
    learner_id TEXT NOT NULL,
    document_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assistant_conv_course_learner
    ON assistant_conversations (course_id, learner_id);

CREATE TABLE IF NOT EXISTS assistant_messages (
    message_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assistant_msg_conv
    ON assistant_messages (conversation_id, created_at);
"""


def default_db_path() -> Path:
    """Default database location, next to the Chroma files (gitignored)."""
    return Path(__file__).resolve().parent / "data" / DEFAULT_DB_FILENAME


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_datetime(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _iso(value: datetime) -> str:
    return value.isoformat()


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


class SqliteDatabase:
    """One SQLite connection shared by the repositories in this module."""

    def __init__(self, path: str | Path = "") -> None:
        raw = str(path).strip()
        if raw.lower() in {"", "memory", ":memory:"}:
            self.path = ":memory:"
        else:
            resolved = Path(raw).expanduser()
            resolved.parent.mkdir(parents=True, exist_ok=True)
            self.path = str(resolved.resolve())
        self._lock = threading.RLock()
        if self.path != ":memory:":
            self._backup_before_upgrade()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        if self.path != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        self._apply_schema()

    def _backup_before_upgrade(self) -> None:
        """Copy an existing older database before applying schema changes."""
        path = Path(self.path)
        if not path.exists() or path.stat().st_size == 0:
            return
        current: Optional[int] = None
        has_tables = False
        try:
            probe = sqlite3.connect(self.path)
            try:
                tables = {
                    row[0]
                    for row in probe.execute(
                        "SELECT name FROM sqlite_master "
                        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall()
                }
                has_tables = bool(tables)
                if "schema_version" in tables:
                    row = probe.execute(
                        "SELECT MAX(version) FROM schema_version"
                    ).fetchone()
                    if row is not None and row[0] is not None:
                        current = int(row[0])
            finally:
                probe.close()
        except sqlite3.DatabaseError:
            # Let the main connection surface a clear error instead of
            # silently pretending the file was migrated.
            return
        if not has_tables or (current is not None and current >= SCHEMA_VERSION):
            return
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = path.with_name(f"{path.name}.bak-{stamp}")
        shutil.copy2(path, backup)
        logger.info("backed up %s to %s before schema migration", path, backup)

    def _apply_schema(self) -> None:
        """Apply the idempotent schema and record the schema version."""
        self._conn.executescript(_SCHEMA)
        self._conn.execute(
            "INSERT OR IGNORE INTO schema_version (version, applied_at) "
            "VALUES (?, ?)",
            (SCHEMA_VERSION, _iso(_utcnow())),
        )
        self._conn.commit()

    @property
    def schema_version(self) -> int:
        row = self.query_one("SELECT MAX(version) AS version FROM schema_version")
        return int(row["version"]) if row is not None and row["version"] is not None else 0

    @property
    def connection(self) -> sqlite3.Connection:
        return self._conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Serialise a read-modify-write block and commit it atomically."""
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def query_all(
        self, sql: str, params: Sequence[Any] = ()
    ) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def query_one(
        self, sql: str, params: Sequence[Any] = ()
    ) -> Optional[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        with self.transaction() as conn:
            conn.execute(sql, params)

    def close(self) -> None:
        with self._lock:
            self._conn.close()


# --------------------------------------------------------------------------- #
# Courses and documents
# --------------------------------------------------------------------------- #


def _course_payload(course: Course) -> str:
    return _json(
        {
            "id": course.id,
            "name": course.name,
            "description": course.description,
            "created_at": _iso(course.created_at),
        }
    )


def _course_from_payload(raw: str) -> Course:
    data = json.loads(raw)
    created_at = _parse_datetime(data.get("created_at"))
    if created_at is None:
        raise ValueError("stored course has no valid created_at")
    return Course(
        id=str(data["id"]),
        name=str(data["name"]),
        description=str(data.get("description") or ""),
        created_at=created_at,
    )


def _document_payload(record: DocumentRecord) -> str:
    return _json(
        {
            "doc_id": record.doc_id,
            "course_id": record.course_id,
            "file_name": record.file_name,
            "sha256": record.sha256,
            "page_count": record.page_count,
            "chunk_count": record.chunk_count,
            "created_at": _iso(record.created_at),
        }
    )


def _document_from_payload(raw: str) -> DocumentRecord:
    data = json.loads(raw)
    created_at = _parse_datetime(data.get("created_at"))
    if created_at is None:
        raise ValueError("stored document has no valid created_at")
    return DocumentRecord(
        doc_id=str(data["doc_id"]),
        course_id=str(data["course_id"]),
        file_name=str(data["file_name"]),
        sha256=str(data["sha256"]),
        page_count=int(data.get("page_count") or 0),
        chunk_count=int(data.get("chunk_count") or 0),
        created_at=created_at,
    )


class SqliteCourseCatalog:
    """SQLite implementation of the ``CourseCatalog`` API."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    # --------------------------------------------------------------- courses

    def create_course(self, name: str, description: str = "") -> Course:
        clean_name = (name or "").strip()
        if not clean_name:
            raise CatalogError("course name must not be empty")
        clean_description = (description or "").strip()
        created_at = _utcnow()
        course = Course(
            id=make_course_id(clean_name, clean_description, created_at),
            name=clean_name,
            description=clean_description,
            created_at=created_at,
        )
        self._db.execute(
            "INSERT INTO courses (id, created_at, payload) VALUES (?, ?, ?)",
            (course.id, _iso(course.created_at), _course_payload(course)),
        )
        return course

    def get_course(self, course_id: str) -> Course:
        row = self._db.query_one(
            "SELECT payload FROM courses WHERE id = ?", (course_id,)
        )
        if row is None:
            raise CourseNotFoundError(f"course {course_id!r} was not found")
        return _course_from_payload(row["payload"])

    def list_courses(self) -> list[Course]:
        courses = [
            _course_from_payload(row["payload"])
            for row in self._db.query_all(
                "SELECT payload FROM courses ORDER BY created_at, id"
            )
        ]
        courses.sort(key=lambda course: (course.created_at, course.id))
        return courses

    # ------------------------------------------------------------- documents

    def register_document(
        self,
        *,
        course_id: str,
        file_name: str,
        sha256: str,
        page_count: int,
        chunk_count: int,
    ) -> DocumentRecord:
        if not sha256.strip():
            raise CatalogError("sha256 must not be empty")
        normalized = sha256.strip().lower()
        with self._db.transaction() as conn:
            if (
                conn.execute(
                    "SELECT 1 FROM courses WHERE id = ?", (course_id,)
                ).fetchone()
                is None
            ):
                raise CourseNotFoundError(f"course {course_id!r} was not found")
            existing = conn.execute(
                "SELECT payload FROM documents WHERE course_id = ? AND sha256 = ?",
                (course_id, normalized),
            ).fetchone()
            if existing is not None:
                raise DuplicateDocumentError(
                    _document_from_payload(existing["payload"])
                )
            record = DocumentRecord(
                doc_id=make_document_id(course_id, normalized),
                course_id=course_id,
                file_name=file_name,
                sha256=normalized,
                page_count=page_count,
                chunk_count=chunk_count,
            )
            try:
                conn.execute(
                    "INSERT INTO documents "
                    "(doc_id, course_id, sha256, created_at, payload) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        record.doc_id,
                        course_id,
                        normalized,
                        _iso(record.created_at),
                        _document_payload(record),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                row = conn.execute(
                    "SELECT payload FROM documents "
                    "WHERE course_id = ? AND sha256 = ?",
                    (course_id, normalized),
                ).fetchone()
                if row is not None:
                    raise DuplicateDocumentError(
                        _document_from_payload(row["payload"])
                    ) from exc
                raise
            return record

    def list_documents(self, course_id: str) -> list[DocumentRecord]:
        self.get_course(course_id)
        documents = [
            _document_from_payload(row["payload"])
            for row in self._db.query_all(
                "SELECT payload FROM documents WHERE course_id = ? "
                "ORDER BY created_at, doc_id",
                (course_id,),
            )
        ]
        documents.sort(key=lambda record: (record.created_at, record.doc_id))
        return documents

    def get_document(self, doc_id: str) -> Optional[DocumentRecord]:
        row = self._db.query_one(
            "SELECT payload FROM documents WHERE doc_id = ?", (doc_id,)
        )
        return None if row is None else _document_from_payload(row["payload"])

    def find_document_by_hash(
        self, course_id: str, sha256: str
    ) -> Optional[DocumentRecord]:
        row = self._db.query_one(
            "SELECT payload FROM documents WHERE course_id = ? AND sha256 = ?",
            (course_id, sha256.strip().lower()),
        )
        return None if row is None else _document_from_payload(row["payload"])

    def delete_document(self, course_id: str, doc_id: str) -> DocumentRecord:
        with self._db.transaction() as conn:
            if (
                conn.execute(
                    "SELECT 1 FROM courses WHERE id = ?", (course_id,)
                ).fetchone()
                is None
            ):
                raise CourseNotFoundError(f"course {course_id!r} was not found")
            row = conn.execute(
                "SELECT payload FROM documents WHERE doc_id = ? AND course_id = ?",
                (doc_id, course_id),
            ).fetchone()
            if row is None:
                raise DocumentNotFoundInCatalogError(
                    f"document {doc_id!r} was not found in course {course_id!r}"
                )
            record = _document_from_payload(row["payload"])
            conn.execute(
                "DELETE FROM documents WHERE doc_id = ? AND course_id = ?",
                (doc_id, course_id),
            )
            return record


# --------------------------------------------------------------------------- #
# Question bank
# --------------------------------------------------------------------------- #


def _question_payload(question: TargetMCQuestion) -> str:
    return _json(question.model_dump(mode="json"))


def _question_from_payload(raw: str) -> TargetMCQuestion:
    return TargetMCQuestion.model_validate_json(raw)


def _coerce_status(value: QuestionStatus | str) -> QuestionStatus:
    if isinstance(value, QuestionStatus):
        return value
    try:
        return QuestionStatus(str(value).strip().lower())
    except ValueError as exc:
        allowed = ", ".join(status.value for status in QuestionStatus)
        raise ValueError(f"unknown review status {value!r}: {allowed}") from exc


class SqliteQuestionBank:
    """SQLite implementation of the ``InMemoryQuestionBank`` API."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    # ------------------------------------------------------------------ write

    def add(self, question: TargetMCQuestion) -> TargetMCQuestion:
        with self._db.transaction() as conn:
            self._check_new(conn, question)
            self._insert(conn, question)
        return question.model_copy(deep=True)

    def add_many(
        self, questions: Sequence[TargetMCQuestion]
    ) -> list[TargetMCQuestion]:
        """Store a batch atomically: either every question is added or none is."""
        with self._db.transaction() as conn:
            seen_ids: set[str] = set()
            seen_stems: set[tuple[str, str]] = set()
            for question in questions:
                self._check_new(conn, question)
                stem_key = (question.course_id, canon_text(question.question))
                if question.id in seen_ids or stem_key in seen_stems:
                    raise DuplicateQuestionError(
                        "the batch contains a duplicate question id or stem"
                    )
                seen_ids.add(question.id)
                seen_stems.add(stem_key)
            for question in questions:
                self._insert(conn, question)
        return [question.model_copy(deep=True) for question in questions]

    def review(
        self, question_id: str, status: QuestionStatus | str
    ) -> TargetMCQuestion:
        new_status = _coerce_status(status)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT payload FROM questions WHERE id = ?", (question_id,)
            ).fetchone()
            if row is None:
                raise QuestionNotFoundError(
                    f"question {question_id!r} was not found"
                )
            current = _question_from_payload(row["payload"])
            if current.status == new_status:
                return current.model_copy(deep=True)
            updated = current.model_copy(deep=True)
            # validate_assignment=True re-runs the integrity rules (for example
            # an accepted question must still cite evidence).
            updated.status = new_status
            conn.execute(
                "UPDATE questions SET status = ?, payload = ? WHERE id = ?",
                (updated.status.value, _question_payload(updated), question_id),
            )
            return updated.model_copy(deep=True)

    def update(
        self, question_id: str, changes: dict[str, Any]
    ) -> TargetMCQuestion:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT payload FROM questions WHERE id = ?", (question_id,)
            ).fetchone()
            if row is None:
                raise QuestionNotFoundError(
                    f"question {question_id!r} was not found"
                )
            current = _question_from_payload(row["payload"])
            if current.status != QuestionStatus.DRAFT:
                raise QuestionNotEditableError(
                    f"question {question_id!r} is {current.status.value}; "
                    "only draft questions can be edited"
                )
            updated = apply_question_edits(current, changes)

            new_key = (updated.course_id, canon_text(updated.question))
            duplicate = conn.execute(
                "SELECT id FROM questions "
                "WHERE course_id = ? AND stem_key = ? AND id <> ?",
                (updated.course_id, new_key[1], question_id),
            ).fetchone()
            if duplicate is not None:
                raise DuplicateQuestionError(
                    f"course {updated.course_id!r} already has this question stem "
                    f"(id {duplicate['id']!r})"
                )
            conn.execute(
                "UPDATE questions SET stem_key = ?, payload = ? WHERE id = ?",
                (new_key[1], _question_payload(updated), question_id),
            )
            return updated.model_copy(deep=True)

    # ------------------------------------------------------------------- read

    def get(self, question_id: str) -> TargetMCQuestion:
        row = self._db.query_one(
            "SELECT payload FROM questions WHERE id = ?", (question_id,)
        )
        if row is None:
            raise QuestionNotFoundError(
                f"question {question_id!r} was not found"
            )
        return _question_from_payload(row["payload"])

    def list(
        self,
        course_id: str,
        *,
        status: Optional[QuestionStatus | str] = None,
    ) -> list[TargetMCQuestion]:
        wanted = None if status is None else _coerce_status(status)
        rows = self._db.query_all(
            "SELECT payload FROM questions WHERE course_id = ? "
            "ORDER BY created_at, id",
            (course_id,),
        )
        questions = [_question_from_payload(row["payload"]) for row in rows]
        if wanted is not None:
            questions = [
                question for question in questions if question.status == wanted
            ]
        questions.sort(key=lambda question: (question.created_at, question.id))
        return questions

    def stems(self, course_id: str) -> list[str]:
        questions = [
            _question_from_payload(row["payload"])
            for row in self._db.query_all(
                "SELECT payload FROM questions WHERE course_id = ? "
                "ORDER BY created_at, id",
                (course_id,),
            )
        ]
        return [question.question for question in questions]

    def delete_document(self, course_id: str, doc_id: str) -> int:
        """Remove every question in ``course_id`` that cites ``doc_id``.

        Questions are grounded in document chunks, so one that references a
        deleted document would later reuse evidence that no longer exists.
        Drafts and accepted questions are both removed; other courses and
        questions citing a different document stay untouched.
        """
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT id, payload FROM questions WHERE course_id = ?",
                (course_id,),
            ).fetchall()
            doomed = [
                row["id"]
                for row in rows
                if any(
                    ref.doc_id == doc_id
                    for ref in _question_from_payload(row["payload"]).source_refs
                )
            ]
            for question_id in doomed:
                conn.execute("DELETE FROM questions WHERE id = ?", (question_id,))
        return len(doomed)

    def __len__(self) -> int:
        row = self._db.query_one("SELECT COUNT(*) AS total FROM questions")
        return int(row["total"]) if row is not None else 0

    # ---------------------------------------------------------------- helpers

    def _check_new(self, conn: sqlite3.Connection, question: TargetMCQuestion) -> None:
        if (
            conn.execute(
                "SELECT 1 FROM questions WHERE id = ?", (question.id,)
            ).fetchone()
            is not None
        ):
            raise DuplicateQuestionError(
                f"question id {question.id!r} already exists"
            )
        existing = conn.execute(
            "SELECT id FROM questions WHERE course_id = ? AND stem_key = ?",
            (question.course_id, canon_text(question.question)),
        ).fetchone()
        if existing is not None:
            raise DuplicateQuestionError(
                f"course {question.course_id!r} already has this question stem "
                f"(id {existing['id']!r})"
            )

    def _insert(
        self, conn: sqlite3.Connection, question: TargetMCQuestion
    ) -> None:
        conn.execute(
            "INSERT INTO questions "
            "(id, course_id, status, stem_key, created_at, payload) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                question.id,
                question.course_id,
                question.status.value,
                canon_text(question.question),
                _iso(question.created_at),
                _question_payload(question),
            ),
        )


# --------------------------------------------------------------------------- #
# Concepts
# --------------------------------------------------------------------------- #


def _concept_payload(record: ConceptRecord) -> str:
    return _json(
        {
            "concept_id": record.concept_id,
            "course_id": record.course_id,
            "name": record.name,
            "aliases": list(record.aliases),
            "importance": record.importance,
            "source_doc_ids": list(record.source_doc_ids),
        }
    )


def _concept_from_payload(raw: str) -> ConceptRecord:
    data = json.loads(raw)
    return ConceptRecord(
        concept_id=str(data["concept_id"]),
        course_id=str(data["course_id"]),
        name=str(data["name"]),
        aliases=tuple(str(alias) for alias in data.get("aliases") or ()),
        importance=float(data.get("importance") or 0.0),
        source_doc_ids=tuple(
            str(doc_id) for doc_id in data.get("source_doc_ids") or ()
        ),
    )


class SqliteConceptCatalog:
    """SQLite implementation of the ``ConceptCatalog`` API."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def extract(
        self,
        course_id: str,
        chunks: Sequence[DocumentChunk | RetrievedChunk],
        *,
        max_concepts: int = DEFAULT_MAX_CONCEPTS,
        min_frequency: int = DEFAULT_MIN_FREQUENCY,
    ) -> list[ConceptRecord]:
        records = extract_concepts(
            course_id,
            chunks,
            max_concepts=max_concepts,
            min_frequency=min_frequency,
        )
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM concepts WHERE course_id = ?", (course_id,))
            for record in records:
                self._upsert(conn, record)
        return self.list(course_id)

    def add_extracted(
        self,
        course_id: str,
        chunks: Sequence[DocumentChunk | RetrievedChunk],
        *,
        max_concepts: int = DEFAULT_MAX_CONCEPTS,
        min_frequency: int = DEFAULT_MIN_FREQUENCY,
    ) -> list[ConceptRecord]:
        records = extract_concepts(
            course_id,
            chunks,
            max_concepts=max_concepts,
            min_frequency=min_frequency,
        )
        with self._db.transaction() as conn:
            current = {
                record.concept_id: record
                for record in self._list_rows(
                    conn.execute(
                        "SELECT payload FROM concepts WHERE course_id = ?",
                        (course_id,),
                    ).fetchall()
                )
            }
            for record in records:
                existing = current.get(record.concept_id)
                if existing is None:
                    current[record.concept_id] = record
                    continue
                current[record.concept_id] = ConceptRecord(
                    concept_id=existing.concept_id,
                    course_id=existing.course_id,
                    name=existing.name,
                    aliases=tuple(
                        sorted(set(existing.aliases) | set(record.aliases))
                    ),
                    importance=max(existing.importance, record.importance),
                    source_doc_ids=tuple(
                        sorted(
                            set(existing.source_doc_ids)
                            | set(record.source_doc_ids)
                        )
                    ),
                )
            for record in current.values():
                self._upsert(conn, record)
        return self.list(course_id)

    def list(self, course_id: str) -> list[ConceptRecord]:
        records = self._list_rows(
            self._db.query_all(
                "SELECT payload FROM concepts WHERE course_id = ?", (course_id,)
            )
        )
        records.sort(key=lambda record: (-record.importance, record.name.casefold()))
        return records

    def get(self, concept_id: str) -> ConceptRecord:
        row = self._db.query_one(
            "SELECT payload FROM concepts WHERE concept_id = ?", (concept_id,)
        )
        if row is None:
            raise ConceptNotFoundError(concept_id)
        return _concept_from_payload(row["payload"])

    def update(
        self,
        concept_id: str,
        *,
        name: str | None = None,
        aliases: Sequence[str] | None = None,
    ) -> ConceptRecord:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT payload FROM concepts WHERE concept_id = ?",
                (concept_id,),
            ).fetchone()
            if row is None:
                raise ConceptNotFoundError(concept_id)
            current = _concept_from_payload(row["payload"])

            new_name = current.name if name is None else " ".join(name.split())
            if not new_name:
                raise ValueError("concept name must not be empty")
            if name is not None and name != current.name:
                wanted = fold_text(new_name)
                for other in self._list_rows(
                    conn.execute(
                        "SELECT payload FROM concepts WHERE course_id = ?",
                        (current.course_id,),
                    ).fetchall()
                ):
                    if (
                        other.concept_id != concept_id
                        and fold_text(other.name) == wanted
                    ):
                        raise ConceptConflictError(
                            f"concept name already exists: {new_name}"
                        )

            cleaned_aliases = tuple(
                sorted(
                    {
                        " ".join(alias.split())
                        for alias in (
                            aliases if aliases is not None else current.aliases
                        )
                        if alias and alias.strip()
                    }
                )
            )
            updated = ConceptRecord(
                concept_id=current.concept_id,
                course_id=current.course_id,
                name=new_name,
                aliases=cleaned_aliases,
                importance=current.importance,
                source_doc_ids=current.source_doc_ids,
            )
            self._upsert(conn, updated)
            return updated

    def clear(self, course_id: str) -> None:
        self._db.execute("DELETE FROM concepts WHERE course_id = ?", (course_id,))

    def remove_document(self, course_id: str, doc_id: str) -> None:
        with self._db.transaction() as conn:
            records = self._list_rows(
                conn.execute(
                    "SELECT payload FROM concepts WHERE course_id = ?",
                    (course_id,),
                ).fetchall()
            )
            for record in records:
                if doc_id not in record.source_doc_ids:
                    continue
                remaining = tuple(
                    source
                    for source in record.source_doc_ids
                    if source != doc_id
                )
                if not remaining:
                    conn.execute(
                        "DELETE FROM concepts WHERE concept_id = ?",
                        (record.concept_id,),
                    )
                    continue
                self._upsert(
                    conn,
                    ConceptRecord(
                        concept_id=record.concept_id,
                        course_id=record.course_id,
                        name=record.name,
                        aliases=record.aliases,
                        importance=record.importance,
                        source_doc_ids=remaining,
                    ),
                )

    def count(self, course_id: str) -> int:
        row = self._db.query_one(
            "SELECT COUNT(*) AS total FROM concepts WHERE course_id = ?",
            (course_id,),
        )
        return int(row["total"]) if row is not None else 0

    @staticmethod
    def _list_rows(rows: Sequence[sqlite3.Row]) -> list[ConceptRecord]:
        return [_concept_from_payload(row["payload"]) for row in rows]

    @staticmethod
    def _upsert(conn: sqlite3.Connection, record: ConceptRecord) -> None:
        conn.execute(
            "INSERT INTO concepts (concept_id, course_id, payload) "
            "VALUES (?, ?, ?) "
            "ON CONFLICT(concept_id) DO UPDATE SET "
            "course_id = excluded.course_id, payload = excluded.payload",
            (record.concept_id, record.course_id, _concept_payload(record)),
        )


# --------------------------------------------------------------------------- #
# Learner profiles
# --------------------------------------------------------------------------- #


class SqliteProfileStore:
    """SQLite implementation of ``backend.learning.ProfileStore``."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def load(
        self, course_id: str, learner_id: str
    ) -> Optional[dict[str, Any]]:
        row = self._db.query_one(
            "SELECT payload FROM learner_profiles "
            "WHERE course_id = ? AND learner_id = ?",
            (course_id, learner_id),
        )
        if row is None:
            return None
        try:
            payload = json.loads(row["payload"])
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None

    def save(
        self, course_id: str, learner_id: str, payload: dict[str, Any]
    ) -> None:
        updated_at = payload.get("updated_at") or _iso(_utcnow())
        self._db.execute(
            "INSERT INTO learner_profiles "
            "(course_id, learner_id, updated_at, payload) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(course_id, learner_id) DO UPDATE SET "
            "updated_at = excluded.updated_at, payload = excluded.payload",
            (
                course_id,
                learner_id,
                str(updated_at),
                _json(payload),
            ),
        )


# --------------------------------------------------------------------------- #
# Diagnostic sessions
# --------------------------------------------------------------------------- #


class SqliteSessionStore:
    """SQLite implementation of ``backend.learning.SessionStore``.

    Sessions are stored as JSON payloads keyed by ``session_id``. Expired rows
    are filtered on load and can be removed in bulk by ``cleanup_expired``.
    """

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def load(self, session_id: str) -> Optional[dict[str, Any]]:
        row = self._db.query_one(
            "SELECT payload, expires_at FROM diagnostic_sessions "
            "WHERE session_id = ?",
            (session_id,),
        )
        if row is None:
            return None
        expires_at = _parse_datetime(row["expires_at"])
        if expires_at is not None and expires_at <= _utcnow():
            return None
        try:
            payload = json.loads(row["payload"])
        except json.JSONDecodeError:
            logger.warning("stored session %s has invalid JSON payload", session_id)
            return None
        return payload if isinstance(payload, dict) else None

    def save(
        self,
        session_id: str,
        *,
        course_id: str,
        learner_id: str,
        status: str,
        payload: dict[str, Any],
        updated_at: datetime,
        expires_at: Optional[datetime] = None,
    ) -> None:
        self._db.execute(
            "INSERT INTO diagnostic_sessions "
            "(session_id, course_id, learner_id, status, payload, updated_at, "
            "expires_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(session_id) DO UPDATE SET "
            "course_id = excluded.course_id, "
            "learner_id = excluded.learner_id, "
            "status = excluded.status, "
            "payload = excluded.payload, "
            "updated_at = excluded.updated_at, "
            "expires_at = excluded.expires_at",
            (
                session_id,
                course_id,
                learner_id,
                status,
                _json(payload),
                _iso(updated_at),
                _iso(expires_at) if expires_at is not None else None,
            ),
        )

    def delete(self, session_id: str) -> None:
        self._db.execute(
            "DELETE FROM diagnostic_sessions WHERE session_id = ?",
            (session_id,),
        )

    def cleanup_expired(self, *, now: Optional[datetime] = None) -> int:
        cutoff = _iso(now or _utcnow())
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM diagnostic_sessions "
                "WHERE expires_at IS NOT NULL AND expires_at <= ?",
                (cutoff,),
            )
            return int(cursor.rowcount or 0)


# --------------------------------------------------------------------------- #
# Assistant conversations
# --------------------------------------------------------------------------- #


def _assistant_conversation_from_row(
    row: sqlite3.Row, *, message_count: int = 0
) -> AssistantConversation:
    return AssistantConversation(
        conversation_id=str(row["conversation_id"]),
        course_id=str(row["course_id"]),
        learner_id=str(row["learner_id"]),
        document_id=row["document_id"],
        created_at=_parse_datetime(row["created_at"]) or _utcnow(),
        updated_at=_parse_datetime(row["updated_at"]) or _utcnow(),
        message_count=message_count,
    )


def _assistant_message_from_row(row: sqlite3.Row) -> AssistantMessage:
    try:
        raw_citations = json.loads(row["citations_json"] or "[]")
    except (TypeError, json.JSONDecodeError):
        raw_citations = []
    citations = (
        tuple(item for item in raw_citations if isinstance(item, dict))
        if isinstance(raw_citations, list)
        else ()
    )
    return AssistantMessage(
        message_id=str(row["message_id"]),
        conversation_id=str(row["conversation_id"]),
        role="assistant" if str(row["role"]) == "assistant" else "user",
        content=str(row["content"]),
        citations=citations,
        created_at=_parse_datetime(row["created_at"]) or _utcnow(),
    )


class SqliteAssistantStore:
    """SQLite-backed tutor conversations and messages."""

    def __init__(self, db: SqliteDatabase) -> None:
        self._db = db

    def create_conversation(
        self,
        *,
        course_id: str,
        learner_id: str,
        document_id: Optional[str],
        conversation_id: Optional[str] = None,
    ) -> AssistantConversation:
        now = _utcnow()
        resolved_id = conversation_id or f"conv_{uuid.uuid4().hex[:16]}"
        self._db.execute(
            "INSERT INTO assistant_conversations "
            "(conversation_id, course_id, learner_id, document_id, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                resolved_id,
                course_id,
                learner_id,
                document_id,
                _iso(now),
                _iso(now),
            ),
        )
        return AssistantConversation(
            conversation_id=resolved_id,
            course_id=course_id,
            learner_id=learner_id,
            document_id=document_id,
            created_at=now,
            updated_at=now,
            message_count=0,
        )

    def get_conversation(
        self, conversation_id: str
    ) -> Optional[AssistantConversation]:
        row = self._db.query_one(
            "SELECT * FROM assistant_conversations WHERE conversation_id = ?",
            (conversation_id,),
        )
        if row is None:
            return None
        count_row = self._db.query_one(
            "SELECT COUNT(*) AS count FROM assistant_messages "
            "WHERE conversation_id = ?",
            (conversation_id,),
        )
        count = int(count_row["count"]) if count_row is not None else 0
        return _assistant_conversation_from_row(row, message_count=count)

    def list_conversations(
        self, *, course_id: str, learner_id: str, limit: int = 50
    ) -> list[AssistantConversation]:
        rows = self._db.query_all(
            "SELECT c.*, "
            "(SELECT COUNT(*) FROM assistant_messages m "
            " WHERE m.conversation_id = c.conversation_id) AS message_count "
            "FROM assistant_conversations c "
            "WHERE c.course_id = ? AND c.learner_id = ? "
            "ORDER BY c.updated_at DESC, c.conversation_id DESC LIMIT ?",
            (course_id, learner_id, max(0, int(limit))),
        )
        return [
            _assistant_conversation_from_row(
                row, message_count=int(row["message_count"] or 0)
            )
            for row in rows
        ]

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT 1 FROM assistant_conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if row is None:
                return False
            conn.execute(
                "DELETE FROM assistant_messages WHERE conversation_id = ?",
                (conversation_id,),
            )
            conn.execute(
                "DELETE FROM assistant_conversations WHERE conversation_id = ?",
                (conversation_id,),
            )
            return True

    def list_messages(
        self, conversation_id: str, *, limit: Optional[int] = None
    ) -> list[AssistantMessage]:
        if limit is None:
            rows = self._db.query_all(
                "SELECT * FROM assistant_messages WHERE conversation_id = ? "
                "ORDER BY created_at ASC, rowid ASC",
                (conversation_id,),
            )
        else:
            rows = self._db.query_all(
                "SELECT * FROM ("
                " SELECT * FROM assistant_messages WHERE conversation_id = ? "
                " ORDER BY created_at DESC, rowid DESC LIMIT ?"
                ") ORDER BY created_at ASC, rowid ASC",
                (conversation_id, max(0, int(limit))),
            )
        return [_assistant_message_from_row(row) for row in rows]

    def append_exchange(
        self,
        *,
        conversation_id: str,
        user_content: str,
        assistant_content: str,
        citations: Sequence[dict[str, Any]],
        created_at: Optional[datetime] = None,
    ) -> tuple[AssistantMessage, AssistantMessage]:
        now = created_at or _utcnow()
        user_message = AssistantMessage(
            message_id=f"msg_{uuid.uuid4().hex[:16]}",
            conversation_id=conversation_id,
            role="user",
            content=user_content,
            citations=(),
            created_at=now,
        )
        assistant_message = AssistantMessage(
            message_id=f"msg_{uuid.uuid4().hex[:16]}",
            conversation_id=conversation_id,
            role="assistant",
            content=assistant_content,
            citations=tuple(dict(item) for item in citations),
            created_at=now,
        )
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT 1 FROM assistant_conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"conversation {conversation_id!r} was not found")
            conn.execute(
                "INSERT INTO assistant_messages "
                "(message_id, conversation_id, role, content, citations_json, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    user_message.message_id,
                    conversation_id,
                    "user",
                    user_content,
                    "[]",
                    _iso(now),
                ),
            )
            conn.execute(
                "INSERT INTO assistant_messages "
                "(message_id, conversation_id, role, content, citations_json, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    assistant_message.message_id,
                    conversation_id,
                    "assistant",
                    assistant_content,
                    _json(list(assistant_message.citations)),
                    _iso(now),
                ),
            )
            conn.execute(
                "UPDATE assistant_conversations SET updated_at = ? "
                "WHERE conversation_id = ?",
                (_iso(now), conversation_id),
            )
        return user_message, assistant_message
