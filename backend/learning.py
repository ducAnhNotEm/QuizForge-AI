"""Adaptive diagnostic and learner-profile service.

The product flow is: upload material -> take a short adaptive entry test ->
see a per-topic mastery profile -> get one concrete next action. This module
owns the second and third steps. It is deliberately storage-agnostic and
in-memory, like ``backend.catalog`` and ``backend.question_bank``, so the MVP
can run end-to-end and a SQL repository can replace it later.

Design choices (kept intentionally small for an MVP):

* **Adaptive staircase, not a linear easy->hard list.** The first question is
  medium. Each answer moves an ability estimate (a simple one-parameter
  logistic update), and the next question targets the resulting difficulty.
  Strong learners are not bored by five trivial questions; weak learners are
  not scared off by a hard wall.
* **Topic coverage first.** The next question comes from the topic with the
  fewest answers so far, so every main topic is sampled before a topic is
  revisited. Difficulty is used to break ties inside that topic.
* **Mastery is a weighted running average**, ``0.7 * old + 0.3 * score``.
  This is not IRT/Elo; it is explainable, testable, and can be replaced once
  real learner data exists.
* **The answer key never leaves the server before an answer.** Questions are
  serialized through ``DiagnosticQuestion``, which has no correct option or
  explanation. ``DiagnosticFeedback`` reveals them after submission.

Topics are derived from ``TargetMCQuestion.concept_ids`` when a generated
question carries them. When it does not, the Bloom level is used as the
dimension name (Nhận biết/Thông hiểu/...). Concept ids are opaque hashes, so
callers may inject a resolver that maps an id to the concept's display name;
without it the id is humanised as a last-resort label.
"""

from __future__ import annotations

import math
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional, Sequence

from backend.schemas import (
    BloomLevel,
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
MAX_RECOMMENDED_QUESTIONS = 5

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


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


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
class _ProfileState:
    learner_id: str
    course_id: str
    ability: float = 0.5
    answered: int = 0
    correct: int = 0
    sessions: int = 0
    topics: dict[str, _TopicState] = field(default_factory=dict)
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
    answered: int = 0
    correct: int = 0
    served: set[str] = field(default_factory=set)
    current: Optional[_PoolQuestion] = None
    topic_answers: dict[str, int] = field(default_factory=dict)
    started_at: datetime = field(default_factory=_utcnow)
    completed_at: Optional[datetime] = None
    feedback: Optional[DiagnosticFeedback] = None
    result: Optional[DiagnosticResult] = None


# --------------------------------------------------------------------------- #
# Service
# --------------------------------------------------------------------------- #


class LearningService:
    """Thread-safe in-memory diagnostic sessions and learner profiles."""

    def __init__(
        self,
        *,
        concept_name_resolver: Optional[ConceptNameResolver] = None,
    ) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, _SessionState] = {}
        self._profiles: dict[tuple[str, str], _ProfileState] = {}
        self.concept_name_resolver = concept_name_resolver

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
    ) -> DiagnosticSession:
        """Create a session and serve the first question."""
        pool = _build_pool(questions, self.concept_name_resolver)
        if len(pool) < MIN_DIAGNOSTIC_POOL:
            raise DiagnosticNotReadyError(len(pool), MIN_DIAGNOSTIC_POOL)

        total_planned = min(
            len(pool),
            max(MIN_DIAGNOSTIC_QUESTIONS, question_count),
            MAX_DIAGNOSTIC_QUESTIONS,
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
            )
            first = self._select_next(session)
            if first is None:  # pragma: no cover - pool size is checked above
                raise DiagnosticNotReadyError(0, MIN_DIAGNOSTIC_POOL)
            session.current = first
            session.served.add(first.question.id)
            self._sessions[session.session_id] = session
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
            session = self._sessions.get(session_id)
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

            correct_option = current.question.correct_option_id
            is_correct = selected_option_id == correct_option
            now = _utcnow()

            session.answered += 1
            if is_correct:
                session.correct += 1
            session.topic_answers[current.topic_id] = (
                session.topic_answers.get(current.topic_id, 0) + 1
            )
            session.ability = self._updated_ability(
                session.ability, current.question.difficulty, is_correct
            )

            profile = self._ensure_profile(session.course_id, session.learner_id)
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

            return self._to_session(session)

    def get_session(self, session_id: str) -> DiagnosticSession:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise DiagnosticNotFoundError(
                    f"diagnostic session {session_id!r} was not found"
                )
            return self._to_session(session, include_feedback=False)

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
            state = self._profiles.get((course_id, learner_id))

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
            weakest_topic=weakest,
            recommendation=_recommend(topics, pool, ability=ability),
            updated_at=state.updated_at if state is not None else None,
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

    def _ensure_profile(self, course_id: str, learner_id: str) -> _ProfileState:
        key = (course_id, learner_id)
        state = self._profiles.get(key)
        if state is None:
            state = _ProfileState(learner_id=learner_id, course_id=course_id)
            self._profiles[key] = state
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
            weakest_topic=topics[0] if topics else None,
            recommendation=_recommend(topics, session.pool, ability=profile.ability),
            completed_at=completed_at,
        )

        session.completed_at = completed_at
        session.current = None
        session.result = result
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


def _start_recommendation() -> Recommendation:
    return Recommendation(
        action=RecommendationAction.START_DIAGNOSTIC,
        title="Làm bài kiểm tra đầu vào",
        reason=(
            "Chưa có dữ liệu năng lực cho học phần này. Bài kiểm tra 8 câu "
            "sẽ xác định chủ đề mạnh/yếu trong khoảng 5 phút."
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
