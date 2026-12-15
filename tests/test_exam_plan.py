"""Deterministic blueprint tests for the full-coverage exam."""

import pytest

from backend.exam_plan import (
    MAX_EXAM_QUESTIONS,
    MIN_EXAM_QUESTIONS,
    allocate_bloom,
    assign_chunks,
    build_exam_blueprint,
    exam_question_count,
)
from backend.schemas import BloomLevel, DifficultyLevel, RetrievedChunk


def make_chunk(index: int) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=f"chunk-{index}",
        doc_id="doc-1",
        course_id="course-1",
        file_name="lesson.txt",
        page=index + 1,
        chunk_index=index,
        content=f"Đoạn {index}: mảng đã được sắp xếp trước khi tìm kiếm nhị phân.",
        distance=0.1,
        score=0.9,
    )


def chunks(count: int) -> list[RetrievedChunk]:
    return [make_chunk(index) for index in range(count)]


@pytest.mark.parametrize(
    ("chunk_count", "expected"),
    [
        (0, MIN_EXAM_QUESTIONS),
        (3, MIN_EXAM_QUESTIONS),
        (25, 25),
        (80, MAX_EXAM_QUESTIONS),
    ],
)
def test_exam_length_scales_with_document(chunk_count, expected):
    assert exam_question_count(chunk_count) == expected


@pytest.mark.parametrize(
    ("requested", "expected"),
    [(1, MIN_EXAM_QUESTIONS), (30, 30), (100, MAX_EXAM_QUESTIONS)],
)
def test_requested_count_is_clamped_to_safe_range(requested, expected):
    assert exam_question_count(10, requested) == expected


def test_every_bloom_tier_appears_in_a_long_exam():
    allocation = allocate_bloom(12)
    assert set(allocation) == set(BloomLevel)
    assert all(count >= 1 for count in allocation.values())
    assert sum(allocation.values()) == 12


def test_short_allocation_still_sums_exactly():
    for count in range(1, 6):
        allocation = allocate_bloom(count)
        assert sum(allocation.values()) == count
        assert all(value >= 0 for value in allocation.values())


def test_blueprint_is_ordered_easy_to_hard():
    blueprint = build_exam_blueprint(chunks(20))
    bloom_positions = [
        list(BloomLevel).index(slot.bloom_level) for slot in blueprint.slots
    ]
    difficulty_positions = [
        list(DifficultyLevel).index(slot.difficulty) for slot in blueprint.slots
    ]
    assert bloom_positions == sorted(bloom_positions)
    assert difficulty_positions == sorted(difficulty_positions)
    assert len(blueprint.slots) == 20


def test_short_document_still_covers_every_chunk():
    source_chunks = chunks(4)
    blueprint = build_exam_blueprint(source_chunks)
    used = {slot.chunk.chunk_id for slot in blueprint.slots}
    assert used == {chunk.chunk_id for chunk in source_chunks}
    assert len(blueprint.slots) == MIN_EXAM_QUESTIONS


def test_long_document_is_sampled_evenly():
    source_chunks = chunks(40)
    blueprint = build_exam_blueprint(source_chunks, question_count=10)
    used_ids = [slot.chunk.chunk_id for slot in blueprint.slots]
    assert len(set(used_ids)) == 10
    assert "chunk-0" in used_ids
    assert "chunk-39" in used_ids


def test_batches_cap_each_llm_request_at_ten_questions():
    blueprint = build_exam_blueprint(chunks(25))
    batches = blueprint.batches()
    assert [len(batch) for batch in batches] == [10, 10, 5]
    assert sum(len(batch) for batch in batches) == 25


def test_summary_counts_every_slot():
    blueprint = build_exam_blueprint(chunks(12))
    summary = blueprint.summary()
    assert sum(item["count"] for item in summary) == 12
    described = {item["bloom_level"] for item in summary}
    assert described == {level.value for level in BloomLevel}


@pytest.mark.parametrize(
    ("max_level", "expected"),
    [
        (
            BloomLevel.APPLY,
            {"remember": 3, "understand": 3, "apply": 4},
        ),
        (
            BloomLevel.ANALYZE,
            {"remember": 2, "understand": 2, "apply": 2, "analyze": 4},
        ),
        (
            BloomLevel.EVALUATE,
            {
                "remember": 2,
                "understand": 2,
                "apply": 2,
                "analyze": 2,
                "evaluate": 2,
            },
        ),
        (
            BloomLevel.CREATE,
            {
                "remember": 2,
                "understand": 2,
                "apply": 2,
                "analyze": 2,
                "evaluate": 1,
                "create": 1,
            },
        ),
    ],
)
def test_gated_allocation_focuses_the_frontier_tier(max_level, expected):
    allocation = allocate_bloom(10, max_bloom_level=max_level)
    assert sum(allocation.values()) == 10
    assert {level.value: count for level, count in allocation.items() if count} == expected


def test_gated_blueprint_never_plans_locked_tiers():
    blueprint = build_exam_blueprint(
        chunks(20), question_count=10, max_bloom_level=BloomLevel.APPLY
    )

    levels = [slot.bloom_level for slot in blueprint.slots]
    assert len(levels) == 10
    assert set(levels) == {
        BloomLevel.REMEMBER,
        BloomLevel.UNDERSTAND,
        BloomLevel.APPLY,
    }
    positions = [list(BloomLevel).index(level) for level in levels]
    assert positions == sorted(positions)


def test_assign_chunks_rejects_empty_input():
    with pytest.raises(ValueError):
        assign_chunks([], 4)
