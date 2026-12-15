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
from typing import Any, Iterable, Optional, Sequence

from backend.mcq_parsing import canon_text
from backend.schemas import QuestionStatus, TargetMCQuestion


class QuestionBankError(RuntimeError):
    """Base class for question-bank errors."""


class DuplicateQuestionError(QuestionBankError):
    """The bank already holds this question ID or an equivalent stem."""


class QuestionNotEditableError(QuestionBankError):
    """Only draft questions may be edited; review decides the rest."""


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


EDITABLE_QUESTION_FIELDS = frozenset(
    {
        "question",
        "options",
        "correct_option_id",
        "explanation",
        "difficulty",
        "bloom_level",
        "evidence_quote",
    }
)


def _consistent_rationales(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep only rationales that still match the (possibly edited) answer key."""
    correct = str(payload.get("correct_option_id"))
    options = payload.get("options") or []
    expected = {
        str(option.get("id"))
        for option in options
        if str(option.get("id")) != correct
    }
    rationales = [
        item
        for item in payload.get("distractor_rationales") or []
        if str(item.get("option_id")) != correct
    ]
    ids = [str(item.get("option_id")) for item in rationales]
    if len(set(ids)) != len(ids) or set(ids) != expected:
        return []
    return rationales


_OPTION_LABELS = ("A", "B", "C", "D")


def _normalize_options(options: Sequence[Any]) -> list[dict[str, Any]]:
    """Accept plain texts (A-D order), dicts or ``OptionItem`` models."""
    normalized: list[dict[str, Any]] = []
    for index, item in enumerate(options):
        label = _OPTION_LABELS[index] if index < len(_OPTION_LABELS) else str(index)
        if isinstance(item, str):
            normalized.append({"id": label, "text": item})
        elif isinstance(item, dict):
            normalized.append(
                {"id": item.get("id") or label, "text": item.get("text", "")}
            )
        else:  # OptionItem (or compatible model)
            normalized.append(item.model_dump())
    return normalized


def apply_question_edits(
    question: TargetMCQuestion, changes: dict[str, Any]
) -> TargetMCQuestion:
    """Apply human edits to a draft question and return the validated copy.

    Shared by the in-memory and SQLite banks so both enforce the same rules:
    identity fields cannot change, omitted fields keep their value, and
    distractor rationales are dropped when the answer key no longer matches.
    """
    payload = question.model_dump()
    prepared = dict(changes)
    if prepared.get("options") is not None:
        prepared["options"] = _normalize_options(prepared["options"])
    payload.update(
        {
            key: value
            for key, value in prepared.items()
            if key in EDITABLE_QUESTION_FIELDS and value is not None
        }
    )
    payload["status"] = QuestionStatus.DRAFT
    if "options" in prepared or "correct_option_id" in prepared:
        payload["distractor_rationales"] = _consistent_rationales(payload)
    return TargetMCQuestion.model_validate(payload)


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
            seen_ids: set[str] = set()
            seen_stems: set[tuple[str, str]] = set()
            for question in questions:
                self._check_new(question)
                stem_key = (question.course_id, canon_text(question.question))
                if question.id in seen_ids or stem_key in seen_stems:
                    raise DuplicateQuestionError(
                        "the batch contains a duplicate question id or stem"
                    )
                seen_ids.add(question.id)
                seen_stems.add(stem_key)
            stored: list[TargetMCQuestion] = []
            for question in questions:
                copy = question.model_copy(deep=True)
                self._by_id[copy.id] = copy
                self._stem_index[
                    (copy.course_id, canon_text(copy.question))
                ] = copy.id
                stored.append(copy.model_copy(deep=True))
            return stored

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

    def update(
        self, question_id: str, changes: dict[str, Any]
    ) -> TargetMCQuestion:
        """Apply human edits to a draft question and re-validate it.

        ``changes`` may contain ``question``, ``options``, ``correct_option_id``,
        ``explanation``, ``difficulty``, ``bloom_level`` and ``evidence_quote``.
        Identity fields (``id``, ``course_id``, ``status``, timestamps) cannot
        be changed here; use :meth:`review` for the review workflow.
        """
        with self._lock:
            current = self._require(question_id)
            if current.status != QuestionStatus.DRAFT:
                raise QuestionNotEditableError(
                    f"question {question_id!r} is {current.status.value}; "
                    "only draft questions can be edited"
                )
            updated = apply_question_edits(current, changes)

            new_key = (updated.course_id, canon_text(updated.question))
            existing_id = self._stem_index.get(new_key)
            if existing_id is not None and existing_id != question_id:
                raise DuplicateQuestionError(
                    f"course {updated.course_id!r} already has this question stem "
                    f"(id {existing_id!r})"
                )
            old_key = (current.course_id, canon_text(current.question))
            if old_key != new_key:
                self._stem_index.pop(old_key, None)
            self._stem_index[new_key] = question_id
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

    def delete_document(self, course_id: str, doc_id: str) -> int:
        """Remove every question in ``course_id`` that cites ``doc_id``.

        Questions are grounded in document chunks, so one that references a
        deleted document would later reuse evidence that no longer exists.
        Drafts and accepted questions are both removed; other courses and
        questions citing a different document stay untouched.
        """
        with self._lock:
            doomed = [
                question.id
                for question in self._by_id.values()
                if question.course_id == course_id
                and any(ref.doc_id == doc_id for ref in question.source_refs)
            ]
            for question_id in doomed:
                stored = self._by_id.pop(question_id)
                self._stem_index.pop(
                    (stored.course_id, canon_text(stored.question)), None
                )
        return len(doomed)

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
