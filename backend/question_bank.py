"""In-memory question bank and review workflow.

The MVP needs somewhere to put validated questions and a single place that
enforces review rules. This module is deliberately storage-agnostic: it exposes
a small, thread-safe API that a SQLite/PostgreSQL repository can implement
later without changing the HTTP layer. Until the team picks a database, the
in-memory implementation below is the reference behaviour.

Two invariants are enforced here instead of in the prompt or the UI:

* a question stem is unique **inside a course** (normalized with ``canon_text``),
  so regenerating a batch cannot silently create duplicates;
* an accepted question must still satisfy ``TargetMCQuestion``'s own validator
  (at least one source reference with a non-empty snippet).
"""

from __future__ import annotations

import threading
from typing import Iterable, Optional, Sequence

from backend.mcq_parsing import canon_text
from backend.schemas import QuestionStatus, TargetMCQuestion


class QuestionBankError(RuntimeError):
    """Base class for question-bank errors."""


class DuplicateQuestionError(QuestionBankError):
    """The bank already holds this question ID or an equivalent stem."""


class QuestionNotFoundError(QuestionBankError, KeyError):
    """No question with the requested ID exists."""

    def __str__(self) -> str:  # KeyError renders quotes around the message
        return str(self.args[0]) if self.args else "question not found"


def _coerce_status(value: QuestionStatus | str) -> QuestionStatus:
    if isinstance(value, QuestionStatus):
        return value
    try:
        return QuestionStatus(str(value).strip().lower())
    except ValueError as exc:
        allowed = ", ".join(status.value for status in QuestionStatus)
        raise QuestionBankError(
            f"Unknown review status {value!r}; expected one of {allowed}"
        ) from exc


class InMemoryQuestionBank:
    """Thread-safe question store with course-scoped duplicate detection."""

    def __init__(self, existing: Iterable[TargetMCQuestion] = ()) -> None:
        self._lock = threading.RLock()
        self._by_id: dict[str, TargetMCQuestion] = {}
        self._stem_index: dict[tuple[str, str], str] = {}
        for question in existing:
            self.add(question)

    # ------------------------------------------------------------------ write

    def add(self, question: TargetMCQuestion) -> TargetMCQuestion:
        """Store one question, rejecting a duplicate ID or course-local stem."""
        with self._lock:
            self._check_new(question)
            stored = question.model_copy(deep=True)
            self._by_id[stored.id] = stored
            self._stem_index[(stored.course_id, canon_text(stored.question))] = stored.id
            return stored.model_copy(deep=True)

    def add_many(self, questions: Sequence[TargetMCQuestion]) -> list[TargetMCQuestion]:
        """Store a batch atomically: either every question is added or none is."""
        with self._lock:
            for question in questions:
                self._check_new(question)
            return [self.add(question) for question in questions]

    def review(
        self, question_id: str, status: QuestionStatus | str
    ) -> TargetMCQuestion:
        """Change the review status and return the updated question.

        The transition is validated by ``TargetMCQuestion`` itself, so moving a
        question to ``accepted`` without evidence raises ``ValueError`` and the
        stored copy stays untouched.
        """
        new_status = _coerce_status(status)
        with self._lock:
            current = self._require(question_id)
            if current.status == new_status:
                return current.model_copy(deep=True)
            updated = current.model_copy(deep=True)
            # validate_assignment=True on TargetMCQuestion re-runs integrity rules.
            updated.status = new_status
            self._by_id[question_id] = updated
            return updated.model_copy(deep=True)

    # ------------------------------------------------------------------- read

    def get(self, question_id: str) -> TargetMCQuestion:
        with self._lock:
            return self._require(question_id).model_copy(deep=True)

    def list(
        self,
        course_id: str,
        *,
        status: Optional[QuestionStatus | str] = None,
    ) -> list[TargetMCQuestion]:
        wanted = _coerce_status(status) if status is not None else None
        with self._lock:
            questions = [
                question.model_copy(deep=True)
                for question in self._by_id.values()
                if question.course_id == course_id
                and (wanted is None or question.status == wanted)
            ]
        questions.sort(key=lambda question: (question.created_at, question.id))
        return questions

    def stems(self, course_id: str) -> list[str]:
        """Stems already used in ``course_id``, for generation-time deduplication."""
        with self._lock:
            return [
                question.question
                for question in self._by_id.values()
                if question.course_id == course_id
            ]

    def __len__(self) -> int:
        with self._lock:
            return len(self._by_id)

    # ---------------------------------------------------------------- helpers

    def _require(self, question_id: str) -> TargetMCQuestion:
        question = self._by_id.get(question_id)
        if question is None:
            raise QuestionNotFoundError(f"question {question_id!r} was not found")
        return question

    def _check_new(self, question: TargetMCQuestion) -> None:
        if question.id in self._by_id:
            raise DuplicateQuestionError(
                f"question id {question.id!r} already exists"
            )
        stem_key = (question.course_id, canon_text(question.question))
        existing_id = self._stem_index.get(stem_key)
        if existing_id is not None:
            raise DuplicateQuestionError(
                f"course {question.course_id!r} already has this question stem "
                f"(id {existing_id!r})"
            )
