"""Unit tests for deterministic concept extraction, catalogue and tagging."""

import pytest

from backend.concepts import (
    ConceptCatalog,
    ConceptConflictError,
    ConceptNotFoundError,
    ConceptRecord,
    assign_concept_ids,
    extract_concepts,
    fold_text,
    make_concept_id,
    tag_questions,
)
from backend.schemas import DocumentChunk, OptionItem, TargetMCQuestion

LECTURE = (
    "Cây nhị phân tìm kiếm là một cấu trúc dữ liệu quan trọng. "
    "Cây nhị phân tìm kiếm cho phép tìm kiếm nhanh. "
    "Tìm kiếm nhị phân chỉ áp dụng cho mảng đã sắp xếp. "
    "Tìm kiếm nhị phân chia đôi không gian tìm kiếm. "
    "Sắp xếp nhanh chia mảng thành hai phần. "
    "Sắp xếp nhanh có độ phức tạp trung bình thấp."
)


def make_chunk(i, content, *, doc_id="d1"):
    return DocumentChunk(
        chunk_id=f"{doc_id}-{i}",
        doc_id=doc_id,
        course_id="course-1",
        file_name="lesson.txt",
        page=None,
        chunk_index=i,
        content=content,
    )


def lecture_chunks(doc_id="d1"):
    sentences = [part.strip() for part in LECTURE.split(". ") if part.strip()]
    return [
        make_chunk(i, sentence + ".", doc_id=doc_id)
        for i, sentence in enumerate(sentences)
    ]


def make_question(stem, *, question_id="q_1", correct="Mảng đã được sắp xếp"):
    return TargetMCQuestion(
        id=question_id,
        course_id="course-1",
        question=stem,
        options=[
            OptionItem(id="A", text=correct),
            OptionItem(id="B", text="Mảng có kích thước lũy thừa của 2"),
            OptionItem(id="C", text="Mảng không chứa phần tử trùng lặp"),
            OptionItem(id="D", text="Mảng liên kết động qua con trỏ"),
        ],
        correct_option_id="A",
        explanation="Giải thích đủ dài cho câu hỏi kiểm thử.",
        evidence_quote=correct,
    )


def concept(course_id, name):
    return ConceptRecord(
        concept_id=make_concept_id(course_id, name),
        course_id=course_id,
        name=name,
        importance=1.0,
    )


# ------------------------------------------------------------------ extraction


def test_extract_prefers_full_phrases_over_shifted_windows():
    names = [record.name for record in extract_concepts("course-1", lecture_chunks())]

    assert "Cây nhị phân tìm kiếm" in names
    assert "Tìm kiếm nhị phân" in names
    assert "Sắp xếp nhanh" in names
    # Shifted n-gram windows of the same phrase must not become concepts.
    assert "Cây nhị phân tìm" not in names
    assert "Nhị phân tìm kiếm" not in names


def test_extract_does_not_emit_stopwords_as_concepts():
    names = {record.name.casefold() for record in extract_concepts("course-1", lecture_chunks())}
    assert {"của", "và", "là", "cho", "trong"}.isdisjoint(names)


def test_fold_text_keeps_the_vietnamese_d_stroke_distinct():
    assert fold_text("đây") != fold_text("dây")
    assert fold_text("Đệ quy") == "đe quy"


def test_extract_joins_pdf_soft_line_wraps():
    chunks = [
        make_chunk(0, "Kỹ thuật truyền năng\nlượng không dây là gì?"),
        make_chunk(1, "Kỹ thuật truyền năng\nlượng không dây rất hữu ích."),
    ]

    names = [record.name for record in extract_concepts("course-1", chunks)]

    assert "Kỹ thuật truyền năng lượng không dây" in names


def test_extract_splits_parenthesised_translation_and_keeps_versions():
    chunks = [
        make_chunk(0, "Mạng cảm biến không dây (Wireless Sensor Network) là gì?"),
        make_chunk(1, "Mạng cảm biến không dây (Wireless Sensor Network) rất phổ biến."),
        make_chunk(2, "Chuẩn IEEE 802.15.4 dùng cho thiết bị IoT."),
        make_chunk(3, "Chuẩn IEEE 802.15.4 có tốc độ thấp."),
    ]

    names = [record.name for record in extract_concepts("course-1", chunks)]

    assert "Mạng cảm biến không dây" in names
    assert any(name.casefold() == "wireless sensor network" for name in names)
    assert any("802.15.4" in name for name in names)


def test_extract_rejects_windows_with_digits_or_edge_negation():
    chunks = [
        make_chunk(0, "Bước 2 thực hiện kiểm tra. Dự trữ hiện không còn."),
        make_chunk(1, "Bước 2 thực hiện kiểm tra. Dự trữ hiện không còn."),
    ]

    names = [record.name for record in extract_concepts("course-1", chunks)]

    assert not any("2" in name for name in names)
    assert "Dự trữ hiện không" not in names


def test_extract_is_deterministic_and_course_scoped():
    first = extract_concepts("course-1", lecture_chunks())
    second = extract_concepts("course-1", list(reversed(lecture_chunks())))
    other_course = extract_concepts("course-2", lecture_chunks())

    assert [(record.name, record.concept_id) for record in first] == [
        (record.name, record.concept_id) for record in second
    ]
    assert {record.concept_id for record in first}.isdisjoint(
        {record.concept_id for record in other_course}
    )
    assert all(record.course_id == "course-1" for record in first)


def test_extract_respects_max_concepts_and_empty_input():
    assert extract_concepts("course-1", []) == []
    assert len(extract_concepts("course-1", lecture_chunks(), max_concepts=2)) <= 2


# ------------------------------------------------------------------- catalogue


def test_catalog_extracts_lists_and_renames_concepts():
    catalog = ConceptCatalog()
    records = catalog.extract("course-1", lecture_chunks())

    assert catalog.count("course-1") == len(records)
    assert [record.importance for record in catalog.list("course-1")] == sorted(
        (record.importance for record in records), reverse=True
    )

    target = records[0]
    updated = catalog.update(target.concept_id, aliases=["BST", "Cây tìm kiếm"])
    assert updated.name == target.name
    assert updated.aliases == ("BST", "Cây tìm kiếm")
    assert catalog.get(target.concept_id).aliases == ("BST", "Cây tìm kiếm")

    renamed = catalog.update(target.concept_id, name="Cây tìm kiếm nhị phân")
    assert renamed.name == "Cây tìm kiếm nhị phân"
    assert renamed.concept_id == target.concept_id


def test_catalog_rejects_unknown_and_duplicate_names():
    catalog = ConceptCatalog()
    records = catalog.extract("course-1", lecture_chunks())

    with pytest.raises(ConceptNotFoundError):
        catalog.update("concept_missing", name="Không tồn tại")

    first, second = records[0], records[1]
    with pytest.raises(ConceptConflictError):
        catalog.update(first.concept_id, name=second.name)


def test_add_extracted_merges_sources_for_the_same_concept():
    catalog = ConceptCatalog()
    first = catalog.add_extracted("course-1", lecture_chunks("d1"))
    second = catalog.add_extracted("course-1", lecture_chunks("d2"))

    assert {record.concept_id for record in first} == {
        record.concept_id for record in second
    }
    for record in second:
        assert record.source_doc_ids == ("d1", "d2")


# ---------------------------------------------------------------------- tagging


def test_assign_concept_ids_matches_the_dominant_concept():
    binary = concept("course-1", "Tìm kiếm nhị phân")
    quick = concept("course-1", "Sắp xếp nhanh")
    question = make_question(
        "Tìm kiếm nhị phân yêu cầu điều kiện gì ở mảng đầu vào?"
    )

    ids = assign_concept_ids(question, [binary, quick])

    assert ids == [binary.concept_id]


def test_assign_falls_back_to_requested_id_without_concepts():
    question = make_question("Tìm kiếm nhị phân yêu cầu điều kiện gì?")

    assert assign_concept_ids(question, [], requested_ids=["concept_x"]) == [
        "concept_x"
    ]


def test_tag_questions_balances_requested_concepts():
    binary = concept("course-1", "Tìm kiếm nhị phân")
    quick = concept("course-1", "Sắp xếp nhanh")
    questions = [
        make_question(
            "Tìm kiếm nhị phân chia đôi không gian tìm kiếm như thế nào?",
            question_id="q_1",
        ),
        make_question(
            "Tìm kiếm nhị phân trên mảng đã sắp xếp có ưu điểm gì?",
            question_id="q_2",
        ),
    ]

    tag_questions(
        questions,
        [binary, quick],
        requested_ids=[binary.concept_id, quick.concept_id],
    )

    assert binary.concept_id in questions[0].concept_ids
    assert quick.concept_id in {
        concept_id for question in questions for concept_id in question.concept_ids
    }
    assert any(len(question.concept_ids) == 2 for question in questions)


def test_tag_questions_keeps_question_ids_within_limit():
    concepts = [concept("course-1", "Tìm kiếm nhị phân")]
    questions = [make_question("Tìm kiếm nhị phân yêu cầu điều kiện gì?")]

    tag_questions(questions, concepts)

    assert questions[0].concept_ids == [concepts[0].concept_id]
