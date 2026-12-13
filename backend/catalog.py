"""Course and document catalogues used by the HTTP layer.

Like ``backend.question_bank``, this is an in-memory reference implementation
so the MVP can run end-to-end before the team settles on a database. The
catalogue is the only place that decides whether an upload is a duplicate: two
files with the same SHA-256 in the same course are rejected, while the same
content uploaded to another course is allowed.

Identifiers are stable where it matters: a document ID is derived from the
course and the file hash, so re-indexing the same content maps to the same row
instead of creating a second copy. Course IDs include the creation timestamp so
two courses with the same name remain distinct.

* ``doc_id`` = ``doc_`` + SHA-256(course_id, file sha256)[:16]
* ``course_id`` = ``course_`` + SHA-256(name, description, created_at)[:12]
"""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _digest(*parts: str, length: int) -> str:
    payload = "\x1f".join(parts).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:length]


def make_document_id(course_id: str, sha256: str) -> str:
    """Deterministic document ID shared by the indexer and the catalogue."""
    return "doc_" + _digest(course_id, sha256.strip().lower(), length=16)


def make_course_id(name: str, description: str, created_at: datetime) -> str:
    """Deterministic course ID; the timestamp keeps same-name courses distinct."""
    return "course_" + _digest(name, description, created_at.isoformat(), length=12)


@dataclass(frozen=True)
class Course:
    id: str
    name: str
    description: str = ""
    created_at: datetime = field(default_factory=_utcnow)


@dataclass(frozen=True)
class DocumentRecord:
    doc_id: str
    course_id: str
    file_name: str
    sha256: str
    page_count: int
    chunk_count: int
    created_at: datetime = field(default_factory=_utcnow)


class CatalogError(RuntimeError):
    """Base class for catalogue errors."""


class CourseNotFoundError(CatalogError):
    """The requested course does not exist."""


class DuplicateDocumentError(CatalogError):
    """This course already contains a document with the same SHA-256."""

    def __init__(self, existing: DocumentRecord) -> None:
        super().__init__(
            f"course {existing.course_id!r} already contains "
            f"{existing.file_name!r} (doc_id {existing.doc_id!r})"
        )
        self.existing = existing


class DocumentNotFoundInCatalogError(CatalogError):
    """No registered document with this ID exists in the course."""


class CourseCatalog:
    """Thread-safe in-memory course/document catalogue."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._courses: dict[str, Course] = {}
        self._documents: dict[str, DocumentRecord] = {}
        self._documents_by_hash: dict[tuple[str, str], DocumentRecord] = {}

    # --------------------------------------------------------------- courses

    def create_course(self, name: str, description: str = "") -> Course:
        clean_name = (name or "").strip()
        if not clean_name:
            raise CatalogError("course name must not be empty")
        clean_description = (description or "").strip()
        with self._lock:
            created_at = _utcnow()
            course = Course(
                id=make_course_id(clean_name, clean_description, created_at),
                name=clean_name,
                description=clean_description,
                created_at=created_at,
            )
            self._courses[course.id] = course
            return course

    def get_course(self, course_id: str) -> Course:
        with self._lock:
            course = self._courses.get(course_id)
            if course is None:
                raise CourseNotFoundError(f"course {course_id!r} was not found")
            return course

    def list_courses(self) -> list[Course]:
        with self._lock:
            courses = list(self._courses.values())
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
        """Record an indexed document, rejecting a same-course duplicate hash."""
        if not sha256.strip():
            raise CatalogError("sha256 must not be empty")
        with self._lock:
            self.get_course(course_id)
            key = (course_id, sha256.strip().lower())
            existing = self._documents_by_hash.get(key)
            if existing is not None:
                raise DuplicateDocumentError(existing)
            record = DocumentRecord(
                doc_id=make_document_id(course_id, key[1]),
                course_id=course_id,
                file_name=file_name,
                sha256=key[1],
                page_count=page_count,
                chunk_count=chunk_count,
            )
            self._documents[record.doc_id] = record
            self._documents_by_hash[key] = record
            return record

    def list_documents(self, course_id: str) -> list[DocumentRecord]:
        with self._lock:
            self.get_course(course_id)
            documents = [
                record
                for record in self._documents.values()
                if record.course_id == course_id
            ]
        documents.sort(key=lambda record: (record.created_at, record.doc_id))
        return documents

    def get_document(self, doc_id: str) -> Optional[DocumentRecord]:
        with self._lock:
            return self._documents.get(doc_id)

    def find_document_by_hash(
        self, course_id: str, sha256: str
    ) -> Optional[DocumentRecord]:
        with self._lock:
            return self._documents_by_hash.get(
                (course_id, sha256.strip().lower())
            )

    def delete_document(self, course_id: str, doc_id: str) -> DocumentRecord:
        """Remove one document registration from a course.

        The caller deletes the indexed vectors first; this only forgets the
        catalogue row (and its hash), so re-uploading the same file is allowed
        again afterwards.
        """
        with self._lock:
            self.get_course(course_id)
            record = self._documents.get(doc_id)
            if record is None or record.course_id != course_id:
                raise DocumentNotFoundInCatalogError(
                    f"document {doc_id!r} was not found in course {course_id!r}"
                )
            del self._documents[doc_id]
            self._documents_by_hash.pop((course_id, record.sha256), None)
            return record
