"""Diagnostic exam and learner-profile service.

The learner-facing flow is: upload material -> create one full-coverage exam
(see ``backend.exam_plan``) -> answer it in easy->hard order -> see a profile
by topic and by the six Bloom tiers. The older adaptive entry test remains as a
second strategy for API compatibility. This module owns session serving,
grading, and the profile. It is deliberately storage-agnostic and in-memory,
like ``backend.catalog`` and ``backend.question_bank``, so the MVP can run
end-to-end and a SQL repository can replace it later.

Design choices (kept intentionally small for an MVP):

* **Two strategies, one grading path.** ``linear`` serves a fixed exam ordered
  easy->hard; ``adaptive`` keeps the original staircase for the legacy entry
  test. Both share feedback, mastery and recommendations.
* **Adaptive staircase.** The first question is medium. Each answer moves an
  ability estimate (a simple one-parameter logistic update), and the next
  question targets the resulting difficulty.
* **Topic coverage first.** The next question comes from the topic with the
  fewest answers so far, so every main topic is sampled before a topic is
  revisited. Difficulty is used to break ties inside that topic.
* **Mastery is a weighted running average**, ``0.7 * old + 0.3 * score``.
  This is not IRT/Elo; it is explainable, testable, and can be replaced once
  real learner data exists.
* **The answer key never leaves the server before an answer.** Questions are
  serialized through ``DiagnosticQuestion``, which has no correct option or
  explanation. ``DiagnosticFeedback`` reveals them after submission.
* **All six Bloom tiers are reported**, even tiers the exam never served, so
  the learner can distinguish "not tested" from "tested and weak".
"""

from __future__ import annotations

import copy
import logging
import math
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional, Protocol, Sequence

from backend.exam_plan import MAX_EXAM_QUESTIONS
from backend.schemas import (
    BloomGate,
    BloomLevel,
    CognitiveMastery,
    DiagnosticFeedback,
    DiagnosticProgress,
    DiagnosticQuestion,
    DiagnosticResult,
    DiagnosticSession,
    DifficultyLevel,
    LearnerLevel,
    LearnerProfile,
    OptionId,
    OptionItem,
    QuestionStatus,
    Recommendation,
    RecommendationAction,
    TargetMCQuestion,
    TopicMastery,
)

# A diagnostic shorter than this cannot say anything useful about a course.
MIN_DIAGNOSTIC_POOL = 4
MIN_DIAGNOSTIC_QUESTIONS = 4
DEFAULT_DIAGNOSTIC_QUESTIONS = 8
MAX_DIAGNOSTIC_QUESTIONS = 12
# A full-coverage exam is intentionally longer than the old 8-question probe:
# it samples every indexed chunk once (up to the cap) so the result reflects the
# whole document instead of a small medium-difficulty slice. The cap is owned
# by ``backend.exam_plan`` so the blueprint and session service cannot drift.
# A tier needs more than one answer before it can describe the learner. A single
# lucky "create" answer must not outrank a tier with real evidence.
MIN_COGNITIVE_TIER_ATTEMPTS = 2
# The three foundation tiers are always available. The next tier unlocks when the
# learner answers at least this many questions at the current frontier tier with
# this cumulative accuracy. Unlocks are permanent and evaluated low -> high, so a
# learner can never skip a tier.
BASE_UNLOCKED_BLOOM = BloomLevel.APPLY
BLOOM_UNLOCK_THRESHOLD = 0.60
BLOOM_UNLOCK_MIN_ATTEMPTS = 3
MAX_RECOMMENDED_QUESTIONS = 5

LINEAR_STRATEGY = "linear"
ADAPTIVE_STRATEGY = "adaptive"

# Numeric positions and logistic centres for the three difficulty levels.
_DIFFICULTY_ORDER = {
    DifficultyLevel.EASY: 0,
    DifficultyLevel.MEDIUM: 1,
    DifficultyLevel.HARD: 2,
}
_DIFFICULTY_CENTER = {
    DifficultyLevel.EASY: 0.25,
    DifficultyLevel.MEDIUM: 0.50,
    DifficultyLevel.HARD: 0.75,
}

# Ability moves by at most 0.25 * 1.0 per answer; eight answers move a learner
# from medium to the right end of the scale without jumping on one lucky hit.
_ABILITY_LEARNING_RATE = 0.25
_MASTERY_OLD_WEIGHT = 0.7
_MASTERY_NEW_WEIGHT = 0.3

_BLOOM_TOPIC_NAMES = {
    BloomLevel.REMEMBER: "Nhận biết",
    BloomLevel.UNDERSTAND: "Thông hiểu",
    BloomLevel.APPLY: "Vận dụng",
    BloomLevel.ANALYZE: "Phân tích",
    BloomLevel.EVALUATE: "Đánh giá",
    BloomLevel.CREATE: "Sáng tạo",
}

_BLOOM_ORDER = {level: index for index, level in enumerate(BloomLevel)}

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _humanize_topic(topic: str) -> str:
    cleaned = re.sub(r"^(?:concept|topic)[:_-]", "", topic, flags=re.IGNORECASE)
    cleaned = re.sub(r"[_\-]+", " ", cleaned).strip()
    if not cleaned:
        return "Chủ đề chung"
    return cleaned[:1].upper() + cleaned[1:]


# Maps an opaque concept id to its display name, or ``None`` when unknown.
ConceptNameResolver = Callable[[str], Optional[str]]


class ProfileStore(Protocol):
    """Minimal persistence interface for learner profiles.

    Implementations receive/return plain JSON-compatible dicts so the learning
    service never depends on a specific database driver.
    """

    def load(self, course_id: str, learner_id: str) -> Optional[dict[str, Any]]:
        """Return a stored profile payload, or ``None`` when never assessed."""

    def save(
        self, course_id: str, learner_id: str, payload: dict[str, Any]
    ) -> None:
        """Insert or replace one learner profile."""


class SessionStore(Protocol):
    """Persistence interface for in-progress and completed diagnostic sessions."""

    def load(self, session_id: str) -> Optional[dict[str, Any]]:
        """Return a JSON payload for a non-expired session, or ``None``."""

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
        """Insert or replace one session."""

    def delete(self, session_id: str) -> None:
        """Remove one session if it exists."""

    def cleanup_expired(self, *, now: Optional[datetime] = None) -> int:
        """Delete expired sessions and return how many rows were removed."""


def _profile_payload(state: "_ProfileState") -> dict[str, Any]:
    return {
        "learner_id": state.learner_id,
        "course_id": state.course_id,
        "ability": state.ability,
        "answered": state.answered,
        "correct": state.correct,
        "sessions": state.sessions,
        "unlocked_bloom_level": state.unlocked_bloom_level.value,
        "topics": {
            topic_id: {
                "name": topic.name,
                "attempts": topic.attempts,
                "correct": topic.correct,
                "mastery": topic.mastery,
                "last_practiced_at": (
                    topic.last_practiced_at.isoformat()
                    if topic.last_practiced_at is not None
                    else None
                ),
            }
            for topic_id, topic in state.topics.items()
        },
        "cognitive": {
            bloom.value: {
                "attempts": stat.attempts,
                "correct": stat.correct,
                "mastery": stat.mastery,
            }
            for bloom, stat in state.bloom.items()
        },
        "updated_at": (
            state.updated_at.isoformat() if state.updated_at is not None else None
        ),
    }


def _profile_from_payload(payload: dict[str, Any]) -> "_ProfileState":
    def _parse_datetime(value: Any) -> Optional[datetime]:
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            return None

    topics: dict[str, _TopicState] = {}
    for topic_id, raw in (payload.get("topics") or {}).items():
        if not isinstance(raw, dict):
            continue
        topics[str(topic_id)] = _TopicState(
            name=str(raw.get("name") or topic_id),
            attempts=int(raw.get("attempts") or 0),
            correct=int(raw.get("correct") or 0),
            mastery=float(raw.get("mastery", 0.5)),
            last_practiced_at=_parse_datetime(raw.get("last_practiced_at")),
        )
    bloom: dict[BloomLevel, _BloomState] = {}
    for raw_level, raw in (payload.get("cognitive") or {}).items():
        try:
            level = BloomLevel(str(raw_level))
        except ValueError:
            continue
        if not isinstance(raw, dict):
            continue
        bloom[level] = _BloomState(
            attempts=int(raw.get("attempts") or 0),
            correct=int(raw.get("correct") or 0),
            mastery=float(raw.get("mastery", 0.5)),
        )

    unlocked = BASE_UNLOCKED_BLOOM
    raw_unlocked = payload.get("unlocked_bloom_level")
    if raw_unlocked:
        try:
            candidate = BloomLevel(str(raw_unlocked))
        except ValueError:
            candidate = BASE_UNLOCKED_BLOOM
        if _BLOOM_ORDER[candidate] >= _BLOOM_ORDER[BASE_UNLOCKED_BLOOM]:
            unlocked = candidate

    return _ProfileState(
        learner_id=str(payload.get("learner_id") or "local-learner"),
        course_id=str(payload.get("course_id") or ""),
        ability=float(payload.get("ability", 0.5)),
        answered=int(payload.get("answered") or 0),
        correct=int(payload.get("correct") or 0),
        sessions=int(payload.get("sessions") or 0),
        unlocked_bloom_level=unlocked,
        topics=topics,
        bloom=bloom,
        updated_at=_parse_datetime(payload.get("updated_at")),
    )


def _topic_for(
    question: TargetMCQuestion,
    concept_name_resolver: Optional[ConceptNameResolver] = None,
) -> tuple[str, str]:
    """Return a stable topic id and a human-readable name for a question."""
    for concept_id in question.concept_ids:
        cleaned = concept_id.strip()
        if not cleaned:
            continue
        name: Optional[str] = None
        if concept_name_resolver is not None:
            name = concept_name_resolver(cleaned)
        return f"concept:{cleaned}", name or _humanize_topic(cleaned)
    return (
        f"bloom:{question.bloom_level.value}",
        _BLOOM_TOPIC_NAMES[question.bloom_level],
    )


def _level_for_mastery(mastery: float, attempts: int) -> LearnerLevel:
    if attempts <= 0:
        return LearnerLevel.UNKNOWN
    if mastery < 0.45:
        return LearnerLevel.NEEDS_SUPPORT
    if mastery < 0.65:
        return LearnerLevel.FOUNDATIONAL
    if mastery < 0.80:
        return LearnerLevel.PROFICIENT
    return LearnerLevel.ADVANCED


def _level_for_ability(ability: float) -> LearnerLevel:
    if ability < 0.35:
        return LearnerLevel.NEEDS_SUPPORT
    if ability < 0.55:
        return LearnerLevel.FOUNDATIONAL
    if ability < 0.75:
        return LearnerLevel.PROFICIENT
    return LearnerLevel.ADVANCED


def _target_difficulty(ability: float) -> DifficultyLevel:
    if ability < 0.38:
        return DifficultyLevel.EASY
    if ability < 0.62:
        return DifficultyLevel.MEDIUM
    return DifficultyLevel.HARD


def _expected_correct(ability: float, difficulty: DifficultyLevel) -> float:
    """Probability of a correct answer under a one-parameter logistic model."""
    centre = _DIFFICULTY_CENTER[difficulty]
    try:
        return 1.0 / (1.0 + math.exp(-4.0 * (ability - centre)))
    except OverflowError:  # pragma: no cover - only for extreme abilities
        return 0.0 if ability < centre else 1.0


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


class LearningError(RuntimeError):
    """Base class for diagnostic/profile errors."""


class DiagnosticNotReadyError(LearningError):
    """The course does not have enough usable questions for a diagnostic."""

    def __init__(self, available: int, required: int) -> None:
        super().__init__(
            f"cần ít nhất {required} câu hỏi để tạo bài kiểm tra, hiện có {available}"
        )
        self.available = available
        self.required = required


class DiagnosticNotFoundError(LearningError):
    """No diagnostic session with this id exists."""


class DiagnosticCompletedError(LearningError):
    """The session already produced a result."""


class DiagnosticQuestionMismatchError(LearningError):
    """The submitted question id is not the question currently being served."""


# --------------------------------------------------------------------------- #
# Internal state
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _PoolQuestion:
    question: TargetMCQuestion
    topic_id: str
    topic_name: str


@dataclass
class _TopicState:
    name: str
    attempts: int = 0
    correct: int = 0
    mastery: float = 0.5
    last_practiced_at: Optional[datetime] = None


@dataclass
class _BloomState:
    attempts: int = 0
    correct: int = 0
    mastery: float = 0.5


@dataclass
class _ProfileState:
    learner_id: str
    course_id: str
    ability: float = 0.5
    answered: int = 0
    correct: int = 0
    sessions: int = 0
    unlocked_bloom_level: BloomLevel = BASE_UNLOCKED_BLOOM
    topics: dict[str, _TopicState] = field(default_factory=dict)
    bloom: dict[BloomLevel, _BloomState] = field(default_factory=dict)
    updated_at: Optional[datetime] = None


@dataclass
class _SessionState:
    session_id: str
    course_id: str
    learner_id: str
    pool: list[_PoolQuestion]
    total_planned: int
    min_questions: int
    ability: float
    strategy: str = ADAPTIVE_STRATEGY
    answered: int = 0
    correct: int = 0
    served: set[str] = field(default_factory=set)
    current: Optional[_PoolQuestion] = None
    topic_answers: dict[str, int] = field(default_factory=dict)
    bloom_answers: dict[BloomLevel, int] = field(default_factory=dict)
    bloom_correct: dict[BloomLevel, int] = field(default_factory=dict)
    started_at: datetime = field(default_factory=_utcnow)
    completed_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    feedback: Optional[DiagnosticFeedback] = None
    result: Optional[DiagnosticResult] = None


def _session_pool_payload(item: _PoolQuestion) -> dict[str, Any]:
    return {
        "question": item.question.model_dump(mode="json"),
        "topic_id": item.topic_id,
        "topic_name": item.topic_name,
    }


def _session_pool_from_payload(raw: Any) -> _PoolQuestion:
    data = raw if isinstance(raw, dict) else {}
    question = TargetMCQuestion.model_validate(data.get("question"))
    return _PoolQuestion(
        question=question,
        topic_id=str(data.get("topic_id") or ""),
        topic_name=str(data.get("topic_name") or "Chủ đề chung"),
    )


def _session_payload(state: _SessionState) -> dict[str, Any]:
    return {
        "session_id": state.session_id,
        "course_id": state.course_id,
        "learner_id": state.learner_id,
        "pool": [_session_pool_payload(item) for item in state.pool],
        "total_planned": state.total_planned,
        "min_questions": state.min_questions,
        "ability": state.ability,
        "strategy": state.strategy,
        "answered": state.answered,
        "correct": state.correct,
        "served": sorted(state.served),
        "current_id": state.current.question.id if state.current is not None else None,
        "topic_answers": dict(state.topic_answers),
        "bloom_answers": {
            level.value: count for level, count in state.bloom_answers.items()
        },
        "bloom_correct": {
            level.value: count for level, count in state.bloom_correct.items()
        },
        "started_at": state.started_at.isoformat(),
        "completed_at": (
            state.completed_at.isoformat() if state.completed_at is not None else None
        ),
        "expires_at": (
            state.expires_at.isoformat() if state.expires_at is not None else None
        ),
        "feedback": (
            state.feedback.model_dump(mode="json")
            if state.feedback is not None
            else None
        ),
        "result": (
            state.result.model_dump(mode="json") if state.result is not None else None
        ),
    }


def _session_from_payload(payload: dict[str, Any]) -> _SessionState:
    pool = [_session_pool_from_payload(item) for item in payload.get("pool") or []]
    by_id = {item.question.id: item for item in pool}
    current_id = str(payload.get("current_id") or "")
    current = by_id.get(current_id) if current_id else None

    bloom_answers: dict[BloomLevel, int] = {}
    for raw_level, raw_count in (payload.get("bloom_answers") or {}).items():
        try:
            bloom_answers[BloomLevel(str(raw_level))] = int(raw_count)
        except ValueError:
            continue
    bloom_correct: dict[BloomLevel, int] = {}
    for raw_level, raw_count in (payload.get("bloom_correct") or {}).items():
        try:
            bloom_correct[BloomLevel(str(raw_level))] = int(raw_count)
        except ValueError:
            continue

    feedback = (
        DiagnosticFeedback.model_validate(payload["feedback"])
        if payload.get("feedback")
        else None
    )
    result = (
        DiagnosticResult.model_validate(payload["result"])
        if payload.get("result")
        else None
    )
    return _SessionState(
        session_id=str(payload["session_id"]),
        course_id=str(payload["course_id"]),
        learner_id=str(payload["learner_id"]),
        pool=pool,
        total_planned=int(payload.get("total_planned") or len(pool)),
        min_questions=int(payload.get("min_questions") or 0),
        ability=float(payload.get("ability", 0.5)),
        strategy=str(payload.get("strategy") or ADAPTIVE_STRATEGY),
        answered=int(payload.get("answered") or 0),
        correct=int(payload.get("correct") or 0),
        served={str(item) for item in payload.get("served") or []},
        current=current,
        topic_answers={
            str(key): int(value)
            for key, value in (payload.get("topic_answers") or {}).items()
        },
        bloom_answers=bloom_answers,
        bloom_correct=bloom_correct,
        started_at=_parse_iso_datetime(payload.get("started_at")) or _utcnow(),
        completed_at=_parse_iso_datetime(payload.get("completed_at")),
        expires_at=_parse_iso_datetime(payload.get("expires_at")),
        feedback=feedback,
        result=result,
    )


@dataclass(frozen=True)
class ExamAccess:
    """Which Bloom tiers a new exam may generate for this learner.

    ``placement`` is true until the first exam is completed. A placement exam
    still covers all six tiers because it doubles as the initial ability probe;
    every later exam is limited to ``max_bloom_level``.
    """

    placement: bool
    max_bloom_level: BloomLevel
    gate: BloomGate


# --------------------------------------------------------------------------- #
# Service
# --------------------------------------------------------------------------- #


class LearningService:
    """Thread-safe diagnostic sessions and learner profiles.

    Sessions can be backed by a :class:`SessionStore` so an in-progress
    diagnostic survives a restart; profiles use a :class:`ProfileStore`.
    """

    def __init__(
        self,
        *,
        concept_name_resolver: Optional[ConceptNameResolver] = None,
        profile_store: Optional[ProfileStore] = None,
        session_store: Optional[SessionStore] = None,
        session_ttl_days: float = 7.0,
    ) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, _SessionState] = {}
        self._profiles: dict[tuple[str, str], _ProfileState] = {}
        self.concept_name_resolver = concept_name_resolver
        self.profile_store = profile_store
        self.session_store = session_store
        self.session_ttl_days = max(0.0, float(session_ttl_days))

    def _topic_label(self, topic_id: str, fallback: str) -> str:
        """Prefer the live concept name over a name snapshotted earlier."""
        resolver = self.concept_name_resolver
        prefix = "concept:"
        if resolver is not None and topic_id.startswith(prefix):
            name = resolver(topic_id[len(prefix):])
            if name:
                return name
        return fallback

    # ------------------------------------------------------------- public API

    def start_diagnostic(
        self,
        *,
        course_id: str,
        learner_id: str,
        questions: Sequence[TargetMCQuestion],
        question_count: int = DEFAULT_DIAGNOSTIC_QUESTIONS,
        strategy: str = ADAPTIVE_STRATEGY,
        question_ids: Optional[Sequence[str]] = None,
    ) -> DiagnosticSession:
        """Create a session and serve the first question.

        ``strategy="adaptive"`` keeps the original staircase behaviour.
        ``strategy="linear"`` serves a fixed exam ordered easy -> hard and is
        used by the full-coverage exam flow. ``question_ids`` narrows the pool
        to exactly one generated exam instead of mixing every historical
        question in the course.
        """
        if strategy not in {ADAPTIVE_STRATEGY, LINEAR_STRATEGY}:
            raise ValueError(f"unknown diagnostic strategy {strategy!r}")
        if question_ids is not None:
            wanted = {question_id for question_id in question_ids if question_id}
            questions = [
                question for question in questions if question.id in wanted
            ]

        pool = _build_pool(questions, self.concept_name_resolver)
        if len(pool) < MIN_DIAGNOSTIC_POOL:
            raise DiagnosticNotReadyError(len(pool), MIN_DIAGNOSTIC_POOL)

        if strategy == LINEAR_STRATEGY:
            # The exam route already sorted the blueprint and passes its IDs.
            # Preserve that order: sorting by difficulty first would move a
            # reused "remember hard" question behind an "apply medium" one and
            # break the easy -> hard Bloom ramp.
            order = {
                question_id: index
                for index, question_id in enumerate(question_ids or ())
                if question_id
            }
            pool.sort(
                key=lambda item: (
                    order.get(item.question.id, len(order)),
                    _BLOOM_ORDER[item.question.bloom_level],
                    _DIFFICULTY_ORDER[item.question.difficulty],
                    item.question.created_at,
                    item.question.id,
                )
            )
            max_questions = MAX_EXAM_QUESTIONS
        else:
            max_questions = MAX_DIAGNOSTIC_QUESTIONS

        total_planned = min(
            len(pool),
            max(MIN_DIAGNOSTIC_QUESTIONS, question_count),
            max_questions,
        )
        with self._lock:
            profile = self._ensure_profile(course_id, learner_id)
            session = _SessionState(
                session_id="diag_" + uuid.uuid4().hex[:16],
                course_id=course_id,
                learner_id=learner_id,
                pool=pool,
                total_planned=total_planned,
                min_questions=min(MIN_DIAGNOSTIC_QUESTIONS, total_planned),
                ability=profile.ability,
                strategy=strategy,
            )
            first = self._select_next(session)
            if first is None:  # pragma: no cover - pool size is checked above
                raise DiagnosticNotReadyError(0, MIN_DIAGNOSTIC_POOL)
            session.current = first
            session.served.add(first.question.id)
            session.expires_at = _utcnow() + timedelta(days=self.session_ttl_days)
            self._sessions[session.session_id] = session
            try:
                self._save_session(session)
            except Exception:
                self._sessions.pop(session.session_id, None)
                raise
            return self._to_session(session)

    def answer(
        self,
        *,
        session_id: str,
        question_id: str,
        selected_option_id: Optional[OptionId],
    ) -> DiagnosticSession:
        """Grade one answer, update mastery, and serve the next question."""
        with self._lock:
            session = self._get_or_load_session(session_id)
            if session is None:
                raise DiagnosticNotFoundError(
                    f"diagnostic session {session_id!r} was not found"
                )
            if session.completed_at is not None:
                raise DiagnosticCompletedError(
                    f"diagnostic session {session_id!r} is already completed"
                )
            current = session.current
            if current is None or current.question.id != question_id:
                served_id = current.question.id if current else None
                raise DiagnosticQuestionMismatchError(
                    f"question {question_id!r} is not the served question "
                    f"({served_id!r})"
                )

            profile = self._ensure_profile(session.course_id, session.learner_id)
            session_snapshot = copy.deepcopy(session)
            profile_snapshot = copy.deepcopy(profile)
            try:
                correct_option = current.question.correct_option_id
                is_correct = selected_option_id == correct_option
                now = _utcnow()

                session.answered += 1
                if is_correct:
                    session.correct += 1
                session.topic_answers[current.topic_id] = (
                    session.topic_answers.get(current.topic_id, 0) + 1
                )
                session.bloom_answers[current.question.bloom_level] = (
                    session.bloom_answers.get(current.question.bloom_level, 0) + 1
                )
                if is_correct:
                    session.bloom_correct[current.question.bloom_level] = (
                        session.bloom_correct.get(current.question.bloom_level, 0) + 1
                    )
                session.ability = self._updated_ability(
                    session.ability, current.question.difficulty, is_correct
                )

                self._apply_answer(
                    profile,
                    current,
                    is_correct=is_correct,
                    answered_at=now,
                    ability=session.ability,
                )

                session.feedback = DiagnosticFeedback(
                    question_id=current.question.id,
                    is_correct=is_correct,
                    selected_option_id=selected_option_id,
                    correct_option_id=correct_option,
                    correct_option_text=next(
                        option.text
                        for option in current.question.options
                        if option.id == correct_option
                    ),
                    selected_option_text=(
                        next(
                            (
                                option.text
                                for option in current.question.options
                                if option.id == selected_option_id
                            ),
                            None,
                        )
                        if selected_option_id is not None
                        else None
                    ),
                    explanation=current.question.explanation,
                    evidence_quote=current.question.evidence_quote,
                    difficulty=current.question.difficulty,
                    bloom_level=current.question.bloom_level,
                    topic_id=current.topic_id,
                    topic_name=current.topic_name,
                )

                next_question: Optional[_PoolQuestion] = None
                if session.answered < session.total_planned:
                    next_question = self._select_next(session)

                if next_question is None:
                    self._complete(session, profile, now)
                else:
                    session.current = next_question
                    session.served.add(next_question.question.id)

                self._save_session(session)
            except Exception:
                self._sessions[session_id] = session_snapshot
                self._profiles[(session.course_id, session.learner_id)] = profile_snapshot
                raise

            self._save_profile(profile)
            return self._to_session(session)

    def get_session(self, session_id: str) -> DiagnosticSession:
        with self._lock:
            session = self._get_or_load_session(session_id)
            if session is None:
                raise DiagnosticNotFoundError(
                    f"diagnostic session {session_id!r} was not found"
                )
            return self._to_session(session, include_feedback=False)

    def cleanup_expired_sessions(self) -> int:
        """Drop expired sessions from memory and the backing store."""
        with self._lock:
            now = _utcnow()
            expired_ids = [
                session_id
                for session_id, state in self._sessions.items()
                if state.expires_at is not None and state.expires_at <= now
            ]
            for session_id in expired_ids:
                self._sessions.pop(session_id, None)
            if self.session_store is None:
                return len(expired_ids)
            return int(self.session_store.cleanup_expired(now=now))

    def profile(
        self,
        *,
        course_id: str,
        learner_id: str,
        questions: Sequence[TargetMCQuestion],
    ) -> LearnerProfile:
        """Return the cumulative profile for one learner in one course."""
        pool = _build_pool(questions, self.concept_name_resolver)
        with self._lock:
            state = self._lookup_profile(course_id, learner_id)

        topic_names = {item.topic_id: item.topic_name for item in pool}
        if state is not None:
            for topic_id, topic_state in state.topics.items():
                topic_names.setdefault(
                    topic_id,
                    self._topic_label(topic_id, topic_state.name),
                )

        topics = [
            self._topic_mastery(topic_id, name, state)
            for topic_id, name in sorted(topic_names.items(), key=lambda item: item[1])
        ]
        assessed = [topic for topic in topics if topic.attempts > 0]

        if not assessed:
            return LearnerProfile(
                course_id=course_id,
                learner_id=learner_id,
                assessed=False,
                overall_mastery=0.0,
                level=LearnerLevel.UNKNOWN,
                confidence=0.0,
                sessions=0,
                answered=0,
                topics=topics,
                bloom_gate=_bloom_gate(state),
                weakest_topic=None,
                recommendation=_start_recommendation(),
                updated_at=None,
            )

        overall = sum(topic.mastery for topic in assessed) / len(assessed)
        weakest = min(assessed, key=lambda topic: (topic.mastery, topic.name))
        ability = state.ability if state is not None else 0.5
        answered = state.answered if state is not None else 0
        confidence = _confidence(
            answered=answered,
            total_planned=DEFAULT_DIAGNOSTIC_QUESTIONS,
            assessed_topics=len(assessed),
            total_topics=len(topics),
        )
        cognitive = self._profile_cognitive(state)
        return LearnerProfile(
            course_id=course_id,
            learner_id=learner_id,
            assessed=True,
            overall_mastery=round(overall, 4),
            level=_level_for_ability(ability),
            confidence=confidence,
            sessions=state.sessions if state is not None else 0,
            answered=answered,
            topics=topics,
            cognitive=cognitive,
            cognitive_level=_cognitive_level(cognitive),
            bloom_gate=_bloom_gate(state),
            weakest_topic=weakest,
            recommendation=_recommend(topics, pool, ability=ability),
            updated_at=state.updated_at if state is not None else None,
        )

    def bloom_gate(self, *, course_id: str, learner_id: str) -> BloomGate:
        """Return the cumulative unlock state without touching session state."""
        with self._lock:
            return _bloom_gate(self._lookup_profile(course_id, learner_id))

    def exam_access(self, *, course_id: str, learner_id: str) -> ExamAccess:
        """Decide whether a new exam is the placement probe or gated."""
        with self._lock:
            state = self._lookup_profile(course_id, learner_id)
            gate = _bloom_gate(state)
            placement = state is None or state.sessions == 0
            return ExamAccess(
                placement=placement,
                max_bloom_level=(
                    BloomLevel.CREATE if placement else gate.unlocked_level
                ),
                gate=gate,
            )

    # ------------------------------------------------------------ selection

    def _select_next(self, session: _SessionState) -> Optional[_PoolQuestion]:
        available = [
            item
            for item in session.pool
            if item.question.id not in session.served
        ]
        if not available:
            return None

        # A linear exam is already ordered easy -> hard by Bloom tier.
        if session.strategy == LINEAR_STRATEGY:
            return available[0]

        # Coverage first: always sample the least-answered topic.
        min_answers = min(
            session.topic_answers.get(item.topic_id, 0) for item in available
        )
        candidates = [
            item
            for item in available
            if session.topic_answers.get(item.topic_id, 0) == min_answers
        ]

        # Then pick the difficulty closest to the current ability estimate.
        target = _DIFFICULTY_ORDER[_target_difficulty(session.ability)]
        candidates.sort(
            key=lambda item: (
                abs(_DIFFICULTY_ORDER[item.question.difficulty] - target),
                _DIFFICULTY_ORDER[item.question.difficulty],
                item.question.created_at,
                item.question.id,
            )
        )
        return candidates[0]

    @staticmethod
    def _updated_ability(
        ability: float, difficulty: DifficultyLevel, is_correct: bool
    ) -> float:
        expected = _expected_correct(ability, difficulty)
        observed = 1.0 if is_correct else 0.0
        return round(
            _clamp(
                ability + _ABILITY_LEARNING_RATE * (observed - expected),
                0.05,
                0.95,
            ),
            4,
        )

    # ------------------------------------------------------------- profiles

    def _lookup_profile(
        self, course_id: str, learner_id: str
    ) -> Optional[_ProfileState]:
        """Return the cached profile, loading it from the store at most once."""
        key = (course_id, learner_id)
        state = self._profiles.get(key)
        if state is not None:
            return state
        if self.profile_store is None:
            return None
        payload = self.profile_store.load(course_id, learner_id)
        if payload is None:
            return None
        state = _profile_from_payload(payload)
        self._profiles[key] = state
        return state

    def _ensure_profile(self, course_id: str, learner_id: str) -> _ProfileState:
        state = self._lookup_profile(course_id, learner_id)
        if state is None:
            state = _ProfileState(learner_id=learner_id, course_id=course_id)
            self._profiles[(course_id, learner_id)] = state
        return state

    def _save_profile(self, state: _ProfileState) -> None:
        """Persist the profile; a storage hiccup must not fail the answer."""
        if self.profile_store is None:
            return
        try:
            self.profile_store.save(
                state.course_id, state.learner_id, _profile_payload(state)
            )
        except Exception:  # pragma: no cover - depends on the backing store
            logger.warning(
                "could not persist profile for course %s learner %s",
                state.course_id,
                state.learner_id,
                exc_info=True,
            )

    def _save_session(self, state: _SessionState) -> None:
        """Persist the session; callers roll back in-memory state on failure."""
        if self.session_store is None:
            return
        updated_at = state.completed_at or _utcnow()
        self.session_store.save(
            state.session_id,
            course_id=state.course_id,
            learner_id=state.learner_id,
            status="completed" if state.completed_at is not None else "in_progress",
            payload=_session_payload(state),
            updated_at=updated_at,
            expires_at=state.expires_at,
        )

    def _delete_stored_session(self, session_id: str) -> None:
        if self.session_store is None:
            return
        try:
            self.session_store.delete(session_id)
        except Exception:  # pragma: no cover - depends on the backing store
            logger.warning(
                "could not delete expired session %s", session_id, exc_info=True
            )

    def _get_or_load_session(self, session_id: str) -> Optional[_SessionState]:
        state = self._sessions.get(session_id)
        if state is not None:
            if state.expires_at is not None and state.expires_at <= _utcnow():
                self._sessions.pop(session_id, None)
                self._delete_stored_session(session_id)
                return None
            return state
        if self.session_store is None:
            return None
        payload = self.session_store.load(session_id)
        if payload is None:
            return None
        try:
            state = _session_from_payload(payload)
        except Exception:
            logger.warning(
                "could not decode stored session %s", session_id, exc_info=True
            )
            return None
        if state.expires_at is not None and state.expires_at <= _utcnow():
            self._delete_stored_session(session_id)
            return None
        self._sessions[session_id] = state
        return state

    def _apply_answer(
        self,
        profile: _ProfileState,
        item: _PoolQuestion,
        *,
        is_correct: bool,
        answered_at: datetime,
        ability: float,
    ) -> None:
        topic = profile.topics.get(item.topic_id)
        if topic is None:
            topic = _TopicState(name=item.topic_name)
            profile.topics[item.topic_id] = topic

        topic.attempts += 1
        if is_correct:
            topic.correct += 1
        score = 1.0 if is_correct else 0.0
        topic.mastery = round(
            _MASTERY_OLD_WEIGHT * topic.mastery + _MASTERY_NEW_WEIGHT * score,
            4,
        )
        topic.last_practiced_at = answered_at

        bloom = profile.bloom.get(item.question.bloom_level)
        if bloom is None:
            bloom = _BloomState()
            profile.bloom[item.question.bloom_level] = bloom
        bloom.attempts += 1
        if is_correct:
            bloom.correct += 1
        bloom.mastery = round(
            _MASTERY_OLD_WEIGHT * bloom.mastery + _MASTERY_NEW_WEIGHT * score,
            4,
        )

        profile.answered += 1
        if is_correct:
            profile.correct += 1
        profile.ability = ability
        profile.updated_at = answered_at

    def _topic_mastery(
        self,
        topic_id: str,
        name: str,
        state: Optional[_ProfileState],
    ) -> TopicMastery:
        topic = state.topics.get(topic_id) if state is not None else None
        if topic is None:
            return TopicMastery(
                topic_id=topic_id,
                name=name,
                mastery=0.5,
                attempts=0,
                correct=0,
                level=LearnerLevel.UNKNOWN,
            )
        return TopicMastery(
            topic_id=topic_id,
            name=name,
            mastery=round(topic.mastery, 4),
            attempts=topic.attempts,
            correct=topic.correct,
            level=_level_for_mastery(topic.mastery, topic.attempts),
            last_practiced_at=topic.last_practiced_at,
        )

    def _profile_cognitive(
        self, state: Optional[_ProfileState]
    ) -> list[CognitiveMastery]:
        if state is None:
            return []
        breakdown: list[CognitiveMastery] = []
        for level in BloomLevel:
            stat = state.bloom.get(level)
            if stat is None or stat.attempts <= 0:
                # Keep all six tiers visible so the learner can see which
                # levels were never tested instead of silently losing a row.
                breakdown.append(
                    CognitiveMastery(
                        bloom_level=level,
                        name=_BLOOM_TOPIC_NAMES[level],
                        attempts=0,
                        correct=0,
                        mastery=0.0,
                        level=LearnerLevel.UNKNOWN,
                    )
                )
                continue
            breakdown.append(
                CognitiveMastery(
                    bloom_level=level,
                    name=_BLOOM_TOPIC_NAMES[level],
                    attempts=stat.attempts,
                    correct=stat.correct,
                    mastery=round(stat.mastery, 4),
                    level=_level_for_mastery(stat.mastery, stat.attempts),
                )
            )
        breakdown.sort(key=lambda item: _BLOOM_ORDER[item.bloom_level])
        return breakdown

    def _complete(
        self,
        session: _SessionState,
        profile: _ProfileState,
        completed_at: datetime,
    ) -> None:
        touched_ids = [
            topic_id
            for topic_id, count in session.topic_answers.items()
            if count > 0
        ]
        names = {item.topic_id: item.topic_name for item in session.pool}
        topics = [
            self._topic_mastery(topic_id, names[topic_id], profile)
            for topic_id in touched_ids
        ]
        topics.sort(key=lambda topic: (topic.mastery, topic.name))

        confidence = _confidence(
            answered=session.answered,
            total_planned=session.total_planned,
            assessed_topics=len(topics),
            total_topics=len({item.topic_id for item in session.pool}),
        )
        cognitive: list[CognitiveMastery] = []
        for level in BloomLevel:
            attempts = session.bloom_answers.get(level, 0)
            if attempts <= 0:
                # A tier can be missing from the served pool (for example when
                # every generated "create" question failed the quality gate).
                # Report it as untested instead of dropping it from the result.
                cognitive.append(
                    CognitiveMastery(
                        bloom_level=level,
                        name=_BLOOM_TOPIC_NAMES[level],
                        attempts=0,
                        correct=0,
                        mastery=0.0,
                        level=LearnerLevel.UNKNOWN,
                    )
                )
                continue
            correct = session.bloom_correct.get(level, 0)
            mastery = round(correct / attempts, 4)
            cognitive.append(
                CognitiveMastery(
                    bloom_level=level,
                    name=_BLOOM_TOPIC_NAMES[level],
                    attempts=attempts,
                    correct=correct,
                    mastery=mastery,
                    level=_level_for_mastery(mastery, attempts),
                )
            )
        gate = _bloom_gate(profile)
        result = DiagnosticResult(
            session_id=session.session_id,
            course_id=session.course_id,
            learner_id=session.learner_id,
            ability=round(profile.ability, 4),
            confidence=confidence,
            answered=session.answered,
            correct=session.correct,
            level=_level_for_ability(profile.ability),
            topics=topics,
            cognitive=cognitive,
            cognitive_level=_cognitive_level(cognitive),
            bloom_gate=gate,
            weakest_topic=topics[0] if topics else None,
            recommendation=_recommend(topics, session.pool, ability=profile.ability),
            completed_at=completed_at,
        )

        session.completed_at = completed_at
        session.current = None
        session.result = result
        profile.unlocked_bloom_level = gate.unlocked_level
        profile.sessions += 1
        profile.updated_at = completed_at

    # -------------------------------------------------------- serialization

    def _to_session(
        self,
        session: _SessionState,
        *,
        include_feedback: bool = True,
    ) -> DiagnosticSession:
        return DiagnosticSession(
            session_id=session.session_id,
            course_id=session.course_id,
            learner_id=session.learner_id,
            status="completed" if session.completed_at else "in_progress",
            question=_public_question(session.current) if session.current else None,
            feedback=session.feedback if include_feedback else None,
            progress=DiagnosticProgress(
                answered=session.answered,
                total_planned=session.total_planned,
                min_questions=session.min_questions,
            ),
            result=session.result,
        )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _build_pool(
    questions: Sequence[TargetMCQuestion],
    concept_name_resolver: Optional[ConceptNameResolver] = None,
) -> list[_PoolQuestion]:
    """Snapshot usable questions, excluding rejected ones and duplicates."""
    seen: set[str] = set()
    pool: list[_PoolQuestion] = []
    for question in questions:
        if question.status == QuestionStatus.REJECTED or question.id in seen:
            continue
        seen.add(question.id)
        topic_id, topic_name = _topic_for(question, concept_name_resolver)
        pool.append(
            _PoolQuestion(
                question=question,
                topic_id=topic_id,
                topic_name=topic_name,
            )
        )
    pool.sort(key=lambda item: (item.question.created_at, item.question.id))
    return pool


def _public_question(item: _PoolQuestion) -> DiagnosticQuestion:
    question = item.question
    return DiagnosticQuestion(
        id=question.id,
        course_id=question.course_id,
        type=question.type,
        difficulty=question.difficulty,
        bloom_level=question.bloom_level,
        question=question.question,
        options=[OptionItem(id=option.id, text=option.text) for option in question.options],
        concept_ids=list(question.concept_ids),
    )


def _confidence(
    *,
    answered: int,
    total_planned: int,
    assessed_topics: int,
    total_topics: int,
) -> float:
    """A transparent coverage score, not a psychometric reliability value.

    It combines how much of the planned test was completed with how many
    topics were actually sampled, so the UI can say "72% — đã đủ dữ liệu"
    without pretending to have calibrated the questions.
    """
    progress = _clamp(answered / max(1, total_planned), 0.0, 1.0)
    coverage = _clamp(assessed_topics / max(1, total_topics), 0.0, 1.0)
    return round(0.6 * progress + 0.4 * coverage, 2)


def _cognitive_level(
    breakdown: Sequence[CognitiveMastery],
) -> Optional[BloomLevel]:
    """Highest Bloom tier the learner handles with enough evidence.

    A tier counts as mastered only when it has at least
    ``MIN_COGNITIVE_TIER_ATTEMPTS`` answers and 60% accuracy. Without that
    floor, one lucky ``create`` answer reported "Sáng tạo" while 0/3 correct
    answers still reported "Nhận biết"; when no tier qualifies, ``None`` is the
    honest answer.
    """
    mastered = [
        item
        for item in breakdown
        if item.attempts >= MIN_COGNITIVE_TIER_ATTEMPTS and item.mastery >= 0.60
    ]
    if not mastered:
        return None
    return max(mastered, key=lambda item: _BLOOM_ORDER[item.bloom_level]).bloom_level


def _bloom_gate(state: Optional[_ProfileState]) -> BloomGate:
    """Return the current unlock frontier and progress toward the next tier.

    The frontier only moves up, evaluated from the lowest tier to the highest:
    the learner must first prove the current tier before the next one is
    considered. This prevents a strong placement result in ``analyze`` from
    opening ``evaluate`` while ``apply`` is still weak.
    """
    levels = list(BloomLevel)
    stored = (
        state.unlocked_bloom_level if state is not None else BASE_UNLOCKED_BLOOM
    )
    unlocked_index = max(
        _BLOOM_ORDER[BASE_UNLOCKED_BLOOM], _BLOOM_ORDER[stored]
    )
    unlocked = levels[unlocked_index]
    newly_unlocked: list[BloomLevel] = []

    while unlocked_index + 1 < len(levels):
        current_stat = state.bloom.get(unlocked) if state is not None else None
        if (
            current_stat is None
            or current_stat.attempts < BLOOM_UNLOCK_MIN_ATTEMPTS
        ):
            break
        if current_stat.correct / current_stat.attempts < BLOOM_UNLOCK_THRESHOLD:
            break
        unlocked_index += 1
        unlocked = levels[unlocked_index]
        newly_unlocked.append(unlocked)

    unlocked = levels[unlocked_index]
    next_level = (
        levels[unlocked_index + 1] if unlocked_index + 1 < len(levels) else None
    )
    stat = state.bloom.get(unlocked) if state is not None else None
    attempts = stat.attempts if stat is not None else 0
    correct = stat.correct if stat is not None else 0
    mastery = round(correct / attempts, 4) if attempts else 0.0

    if newly_unlocked:
        names = ", ".join(
            _BLOOM_TOPIC_NAMES[level] for level in newly_unlocked
        )
        message = (
            f"Đã mở khóa {names}. Đề tiếp theo sẽ có câu ở mức này."
        )
    elif next_level is None:
        message = "Bạn đã mở khóa toàn bộ 6 mức nhận thức."
    else:
        message = (
            f"Mức {_BLOOM_TOPIC_NAMES[next_level]} đang khóa. "
            f"Làm tối thiểu {BLOOM_UNLOCK_MIN_ATTEMPTS} câu ở mức "
            f"{_BLOOM_TOPIC_NAMES[unlocked]} và đạt ≥"
            f"{round(BLOOM_UNLOCK_THRESHOLD * 100)}% để mở khóa."
        )

    return BloomGate(
        unlocked_level=unlocked,
        next_level=next_level,
        threshold=BLOOM_UNLOCK_THRESHOLD,
        min_attempts=BLOOM_UNLOCK_MIN_ATTEMPTS,
        current_attempts=attempts,
        current_correct=correct,
        current_mastery=mastery,
        newly_unlocked=newly_unlocked,
        message=message,
    )


def _start_recommendation() -> Recommendation:
    return Recommendation(
        action=RecommendationAction.START_DIAGNOSTIC,
        title="Làm bài kiểm tra đầu vào",
        reason=(
            "Chưa có dữ liệu năng lực cho học phần này. Tạo một đề phủ toàn "
            "bộ tài liệu để xác định mức nhận thức và chủ đề mạnh/yếu."
        ),
    )


def _recommend(
    topics: Sequence[TopicMastery],
    pool: Sequence[_PoolQuestion],
    *,
    ability: float,
) -> Recommendation:
    assessed = [topic for topic in topics if topic.attempts > 0]
    if not assessed:
        return _start_recommendation()

    weakest = min(assessed, key=lambda topic: (topic.mastery, topic.name))
    strongest = max(assessed, key=lambda topic: (topic.mastery, topic.name))

    if weakest.mastery < 0.60:
        question_ids = _pick_question_ids(
            pool, weakest.topic_id, target_ability=min(weakest.mastery, 0.5)
        )
        return Recommendation(
            action=RecommendationAction.PRACTICE_TOPIC,
            title=f"Ôn lại chủ đề {weakest.name}",
            reason=(
                f"Đúng {weakest.correct}/{weakest.attempts} câu ở chủ đề này. "
                "Luyện lại từ mức dễ đến vừa trước khi quay lại bài kiểm tra."
            ),
            topic_id=weakest.topic_id,
            topic_name=weakest.name,
            question_ids=question_ids,
        )

    if ability >= 0.70:
        question_ids = _pick_question_ids(
            pool, strongest.topic_id, target_ability=0.9
        )
        return Recommendation(
            action=RecommendationAction.ADVANCE,
            title=f"Nâng cao chủ đề {strongest.name}",
            reason=(
                "Các chủ đề đã đạt mức khá. Chuyển sang câu khó hơn để tránh "
                "dừng lại ở vùng đã biết."
            ),
            topic_id=strongest.topic_id,
            topic_name=strongest.name,
            question_ids=question_ids,
        )

    question_ids = _pick_question_ids(
        pool, weakest.topic_id, target_ability=ability
    )
    return Recommendation(
        action=RecommendationAction.REVIEW,
        title="Ôn tập củng cố",
        reason=(
            f"Kết quả tổng thể đang ở mức cơ bản. Ôn lại {weakest.name} và "
            "làm thêm vài câu trung bình trước khi nâng độ khó."
        ),
        topic_id=weakest.topic_id,
        topic_name=weakest.name,
        question_ids=question_ids,
    )


def _pick_question_ids(
    pool: Sequence[_PoolQuestion],
    topic_id: str,
    *,
    target_ability: float,
) -> list[str]:
    """Pick up to five practice questions near the learner's current level."""
    target = _DIFFICULTY_ORDER[_target_difficulty(target_ability)]
    scoped = [item for item in pool if item.topic_id == topic_id]
    if not scoped:
        scoped = list(pool)
    scoped.sort(
        key=lambda item: (
            abs(_DIFFICULTY_ORDER[item.question.difficulty] - target),
            item.question.created_at,
            item.question.id,
        )
    )
    return [item.question.id for item in scoped[:MAX_RECOMMENDED_QUESTIONS]]
