"""Deterministic blueprint for a full-coverage exam.

The product requirement is simple: one exam must walk the learner from the
easiest cognitive tier to the hardest and must touch the whole document, not a
small medium-difficulty slice. This module owns those two decisions so the API
route stays thin and the behaviour is unit-testable without an LLM.

The blueprint is intentionally formulaic:

* Every unlocked Bloom tier is attempted when the exam has at least as many
  questions as open tiers. Remaining slots are shared with weights that favour
  the lower tiers, because a learner cannot analyse material they cannot yet
  remember. Locked tiers receive zero questions.
* Difficulty follows Bloom (remember/understand -> easy, apply/analyse ->
  medium, evaluate/create -> hard). The two labels measure different things,
  but a hard remember question is a contradiction in practice.
* Questions are ordered by Bloom tier, so the exam is a predictable easy ->
  hard ramp. The learning service keeps that order when it serves a linear
  session.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from backend.schemas import BloomLevel, DifficultyLevel, RetrievedChunk

# A full exam must not collapse back to the old 6-8 question probe.
MIN_EXAM_QUESTIONS = 10
MAX_EXAM_QUESTIONS = 50
MAX_QUESTIONS_PER_BATCH = 10

# Relative share of extra slots once every tier has one question.
BLOOM_WEIGHTS: dict[BloomLevel, int] = {
    BloomLevel.REMEMBER: 3,
    BloomLevel.UNDERSTAND: 3,
    BloomLevel.APPLY: 2,
    BloomLevel.ANALYZE: 2,
    BloomLevel.EVALUATE: 1,
    BloomLevel.CREATE: 1,
}

BLOOM_DIFFICULTY: dict[BloomLevel, DifficultyLevel] = {
    BloomLevel.REMEMBER: DifficultyLevel.EASY,
    BloomLevel.UNDERSTAND: DifficultyLevel.EASY,
    BloomLevel.APPLY: DifficultyLevel.MEDIUM,
    BloomLevel.ANALYZE: DifficultyLevel.MEDIUM,
    BloomLevel.EVALUATE: DifficultyLevel.HARD,
    BloomLevel.CREATE: DifficultyLevel.HARD,
}

_BLOOM_ORDER = {level: index for index, level in enumerate(BloomLevel)}
_DIFFICULTY_ORDER = {
    DifficultyLevel.EASY: 0,
    DifficultyLevel.MEDIUM: 1,
    DifficultyLevel.HARD: 2,
}


@dataclass(frozen=True)
class ExamSlot:
    """One planned question: cognitive tier plus the source chunk it covers."""

    index: int
    bloom_level: BloomLevel
    difficulty: DifficultyLevel
    chunk: RetrievedChunk


@dataclass(frozen=True)
class ExamBlueprint:
    slots: tuple[ExamSlot, ...]
    chunk_count: int
    question_count: int

    def batches(self) -> list[list[ExamSlot]]:
        return [
            list(self.slots[offset : offset + MAX_QUESTIONS_PER_BATCH])
            for offset in range(0, len(self.slots), MAX_QUESTIONS_PER_BATCH)
        ]

    def summary(self) -> list[dict[str, object]]:
        """Aggregated Bloom/difficulty counts for the API response."""
        buckets: dict[tuple[BloomLevel, DifficultyLevel], int] = {}
        for slot in self.slots:
            key = (slot.bloom_level, slot.difficulty)
            buckets[key] = buckets.get(key, 0) + 1
        return [
            {
                "bloom_level": bloom.value,
                "difficulty": difficulty.value,
                "count": count,
            }
            for (bloom, difficulty), count in sorted(
                buckets.items(),
                key=lambda item: (
                    _BLOOM_ORDER[item[0][0]],
                    _DIFFICULTY_ORDER[item[0][1]],
                ),
            )
        ]


def exam_question_count(
    chunk_count: int, requested: Optional[int] = None
) -> int:
    """How many questions this document deserves.

    ``requested`` is honoured inside the safe range. Without an explicit
    request the exam grows with the material (one question per sampled chunk)
    but never falls back below ``MIN_EXAM_QUESTIONS`` and never becomes an
    unusable marathon above ``MAX_EXAM_QUESTIONS``.
    """
    if requested is not None:
        return max(MIN_EXAM_QUESTIONS, min(MAX_EXAM_QUESTIONS, int(requested)))
    return max(MIN_EXAM_QUESTIONS, min(MAX_EXAM_QUESTIONS, chunk_count))


def _levels_up_to(max_bloom_level: Optional[BloomLevel]) -> list[BloomLevel]:
    """Return every allowed tier from remember through ``max_bloom_level``."""
    levels = list(BloomLevel)
    if max_bloom_level is None:
        return levels
    limit = _BLOOM_ORDER[BloomLevel(max_bloom_level)]
    return [level for level in levels if _BLOOM_ORDER[level] <= limit]


def allocate_bloom(
    count: int, max_bloom_level: Optional[BloomLevel] = None
) -> dict[BloomLevel, int]:
    """Split ``count`` questions across the open Bloom tiers.

    A gated exam splits the questions evenly across the open tiers and gives
    the remainder to the frontier tier, because that is the level the learner
    must master to unlock the next one. A fully unlocked exam keeps the
    lower-tier weighted split: the foundation still deserves more practice.

    Tiers above ``max_bloom_level`` always receive zero: the exam cannot
    generate a question the learner has not unlocked yet.
    """
    allocation = {level: 0 for level in BloomLevel}
    levels = _levels_up_to(max_bloom_level)
    if count <= 0:
        return allocation

    if len(levels) < len(BloomLevel):
        base, remainder = divmod(count, len(levels))
        for level in levels:
            allocation[level] = base
        allocation[levels[-1]] += remainder
        return allocation

    floors = [1] * len(levels) if count >= len(levels) else [0] * len(levels)
    remaining = count - sum(floors)
    if remaining > 0:
        weights = [BLOOM_WEIGHTS[level] for level in levels]
        total_weight = sum(weights)
        quotas = [remaining * weight / total_weight for weight in weights]
        added = [int(quota) for quota in quotas]
        leftover = remaining - sum(added)
        order = sorted(
            range(len(levels)),
            key=lambda index: (-(quotas[index] - added[index]), index),
        )
        for index in order[:leftover]:
            added[index] += 1
        floors = [base + extra for base, extra in zip(floors, added)]

    for index, level in enumerate(levels):
        allocation[level] = floors[index]
    return allocation


def assign_chunks(
    chunks: Sequence[RetrievedChunk], count: int
) -> list[RetrievedChunk]:
    """Map one chunk to each question while covering every sampled chunk.

    Fewer chunks than questions: cycle through all of them, so a short
    document still yields a full exam without ignoring any section. More
    chunks than questions: sample evenly across the document, preserving
    order, instead of always testing the first pages.
    """
    if not chunks:
        raise ValueError("cannot build an exam blueprint without chunks")
    if count <= 0:
        raise ValueError("question count must be positive")

    if len(chunks) >= count:
        if count == 1:
            return [chunks[0]]
        step = (len(chunks) - 1) / (count - 1)
        return [chunks[int(round(index * step))] for index in range(count)]
    return [chunks[index % len(chunks)] for index in range(count)]


def build_exam_blueprint(
    chunks: Sequence[RetrievedChunk],
    *,
    question_count: Optional[int] = None,
    max_bloom_level: Optional[BloomLevel] = None,
) -> ExamBlueprint:
    """Build the ordered easy -> hard blueprint for one exam.

    ``max_bloom_level`` is the highest tier the learner has unlocked. It is
    ``create`` for the first (placement) exam; later exams pass the learner's
    frontier so locked tiers never appear in the plan.
    """
    if not chunks:
        raise ValueError("cannot build an exam blueprint without chunks")

    count = exam_question_count(len(chunks), question_count)
    allocation = allocate_bloom(count, max_bloom_level)

    levels: list[BloomLevel] = []
    for level in BloomLevel:
        levels.extend([level] * allocation[level])
    levels.sort(key=lambda level: _BLOOM_ORDER[level])

    assigned = assign_chunks(chunks, count)
    slots = tuple(
        ExamSlot(
            index=index,
            bloom_level=level,
            difficulty=BLOOM_DIFFICULTY[level],
            chunk=chunk,
        )
        for index, (level, chunk) in enumerate(zip(levels, assigned))
    )
    return ExamBlueprint(
        slots=slots,
        chunk_count=len(chunks),
        question_count=count,
    )
