"""Tests for the in-memory question bank and review workflow."""

import pytest

from backend.question_bank import (
    DuplicateQuestionError,
    InMemoryQuestionBank,
    QuestionBankError,
    QuestionNotFoundError,
)
from backend.schemas import QuestionStatus, TargetMCQuestion


def make_question(
    question_id="q_1",
    *,
    course_id="course-1",
    stem="Tìm kiếm nhị phân yêu cầu mảng đã sắp xếp?",
    status=QuestionStatus.DRAFT,
    with_source=True,
    doc_id="doc-1",
):
    source_refs = (
        [
            {
                "doc_id": doc_id,
                "file_name": "lesson.txt",
                "page": 1,
                "snippet": "Mảng phải được sắp xếp trước khi tìm kiếm nhị phân.",
                "chunk_id": "chunk-1",
            }
        ]
        if with_source
        else []
    )
    return TargetMCQuestion(
        id=question_id,
        course_id=course_id,
        question=stem,
        options=[
            {"id": "A", "text": "Mảng đã sắp xếp"},
            {"id": "B", "text": "Mảng có kích thước lũy thừa của 2"},
            {"id": "C", "text": "Mảng không có phần tử trùng lặp"},
            {"id": "D", "text": "Mảng liên kết bằng con trỏ"},
        ],
        correct_option_id="A",
        explanation="Chỉ mảng đã sắp xếp mới cho phép chia đôi không gian tìm kiếm.",
        source_refs=source_refs,
        status=status,
    )


def test_add_and_get_returns_a_copy():
    bank = InMemoryQuestionBank()
    stored = bank.add(make_question())

    assert stored.id == "q_1"
    fetched = bank.get("q_1")
    assert fetched.question == stored.question
    assert fetched is not stored

    fetched.status = QuestionStatus.ACCEPTED
    assert bank.get("q_1").status is QuestionStatus.DRAFT


def test_duplicate_id_is_rejected():
    bank = InMemoryQuestionBank([make_question()])
    with pytest.raises(DuplicateQuestionError, match="id"):
        bank.add(make_question(stem="Một câu hỏi khác đủ dài?"))


def test_duplicate_stem_is_rejected_after_normalization():
    bank = InMemoryQuestionBank([make_question()])
    with pytest.raises(DuplicateQuestionError, match="stem"):
        bank.add(
            make_question(
                question_id="q_2",
                stem="  tìm   KIẾM nhị phân yêu cầu mảng đã sắp xếp? ",
            )
        )


def test_same_stem_is_allowed_in_another_course():
    bank = InMemoryQuestionBank([make_question()])
    bank.add(make_question(question_id="q_2", course_id="course-2"))
    assert len(bank.list("course-1")) == 1
    assert len(bank.list("course-2")) == 1


def test_delete_document_removes_only_questions_citing_it():
    bank = InMemoryQuestionBank(
        [
            make_question("q_1"),
            make_question(
                "q_2",
                stem="Câu hỏi khác đủ dài để hợp lệ?",
                doc_id="doc-2",
            ),
            make_question(
                "q_3",
                course_id="course-2",
                stem="Câu hỏi của môn khác đủ dài?",
            ),
        ]
    )

    removed = bank.delete_document("course-1", "doc-1")

    assert removed == 1
    assert [q.id for q in bank.list("course-1")] == ["q_2"]
    assert [q.id for q in bank.list("course-2")] == ["q_3"]
    with pytest.raises(QuestionNotFoundError):
        bank.get("q_1")
    # The stem index is cleaned too, so the same stem can be generated again.
    bank.add(make_question("q_4"))
    assert bank.get("q_4").id == "q_4"


def test_add_many_is_atomic():
    bank = InMemoryQuestionBank([make_question()])
    with pytest.raises(DuplicateQuestionError):
        bank.add_many(
            [
                make_question(question_id="q_2", stem="Câu thứ hai đủ dài?"),
                make_question(question_id="q_3"),
            ]
        )
    assert len(bank) == 1
    assert bank.list("course-1")[0].id == "q_1"


def test_add_many_rejects_duplicates_inside_the_batch():
    bank = InMemoryQuestionBank()
    with pytest.raises(DuplicateQuestionError):
        bank.add_many(
            [
                make_question(question_id="q_1"),
                make_question(question_id="q_1", stem="Câu khác đủ dài?"),
            ]
        )
    with pytest.raises(DuplicateQuestionError):
        bank.add_many(
            [
                make_question(question_id="q_1"),
                make_question(question_id="q_2"),
            ]
        )
    assert len(bank) == 0


def test_list_filters_by_course_and_status():
    bank = InMemoryQuestionBank(
        [
            make_question("q_1"),
            make_question(
                "q_2",
                stem="Câu hỏi đã được duyệt đủ dài?",
                status=QuestionStatus.ACCEPTED,
            ),
            make_question("q_3", course_id="course-2"),
        ]
    )
    assert [q.id for q in bank.list("course-1")] == ["q_1", "q_2"]
    assert [q.id for q in bank.list("course-1", status="accepted")] == ["q_2"]
    assert [q.id for q in bank.list("course-1", status=QuestionStatus.DRAFT)] == ["q_1"]


def test_review_updates_status_and_returns_a_copy():
    bank = InMemoryQuestionBank([make_question()])
    reviewed = bank.review("q_1", "accepted")
    assert reviewed.status is QuestionStatus.ACCEPTED
    assert bank.get("q_1").status is QuestionStatus.ACCEPTED


def test_review_to_accepted_requires_evidence():
    bank = InMemoryQuestionBank([make_question(with_source=False)])
    with pytest.raises(ValueError, match="source_ref"):
        bank.review("q_1", "accepted")
    assert bank.get("q_1").status is QuestionStatus.DRAFT


def test_review_is_idempotent():
    bank = InMemoryQuestionBank([make_question()])
    first = bank.review("q_1", "rejected")
    second = bank.review("q_1", "rejected")
    assert first.status is second.status is QuestionStatus.REJECTED


def test_review_rejects_unknown_status():
    bank = InMemoryQuestionBank([make_question()])
    with pytest.raises(QuestionBankError, match="Unknown review status"):
        bank.review("q_1", "approved")


def test_missing_question_raises_not_found():
    bank = InMemoryQuestionBank()
    with pytest.raises(QuestionNotFoundError, match="not found"):
        bank.get("q_missing")
    with pytest.raises(QuestionNotFoundError):
        bank.review("q_missing", "accepted")


def test_stems_are_scoped_to_course():
    bank = InMemoryQuestionBank(
        [make_question(), make_question("q_2", course_id="course-2")]
    )
    assert bank.stems("course-1") == ["Tìm kiếm nhị phân yêu cầu mảng đã sắp xếp?"]
    assert len(bank.stems("course-2")) == 1
