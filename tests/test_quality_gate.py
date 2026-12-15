"""Tests for the deterministic M3.Q quality gate."""

import json

import pytest

from backend.exam_context import ContextSource, sources_to_lookup
from backend.quality_gate import QualityGateError, validate_generated_questions
from backend.schemas import BloomLevel

SOURCE = ContextSource(
    source_id="S1",
    chunk_id="chunk-1",
    doc_id="doc-1",
    file_name="lesson.txt",
    page=1,
    chunk_index=0,
    location="Trang 1",
    content="Tìm kiếm nhị phân yêu cầu mảng đã được sắp xếp trước khi tìm.",
)


def valid_question(**overrides):
    data = {
        "question": "Tìm kiếm nhị phân yêu cầu điều kiện gì ở mảng đầu vào?",
        "options": [
            "Mảng đã được sắp xếp",
            "Mảng có kích thước lũy thừa của 2",
            "Mảng không chứa phần tử trùng lặp",
            "Mảng liên kết động qua con trỏ",
        ],
        "correct_option_id": "A",
        "explanation": "Tìm kiếm nhị phân chỉ đúng khi mảng đã được sắp xếp.",
        "distractor_rationales": [
            {"option_id": "B", "rationale": "Kích thước không bắt buộc là lũy thừa của 2."},
            {"option_id": "C", "rationale": "Phần tử trùng lặp không phá vỡ điều kiện tìm kiếm."},
            {"option_id": "D", "rationale": "Mảng liên kết không hỗ trợ truy cập ngẫu nhiên."},
        ],
        "source_ids": ["S1"],
        "evidence_quote": "mảng đã được sắp xếp",
    }
    data.update(overrides)
    return data


def payload(*questions, refusal=""):
    return json.dumps(
        {"questions": list(questions), "refusal_reason": refusal}, ensure_ascii=False
    )


def validate(raw, **kwargs):
    return validate_generated_questions(
        raw,
        course_id="course-1",
        source_refs=[SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        prompt_version="mcq-v1.1",
        generator_model="fake-model",
        **kwargs,
    )


def test_accepts_a_grounded_question():
    result = validate(payload(valid_question()))

    assert result.accepted_count == 1 and result.rejected_count == 0
    question = result.questions[0]
    assert question.course_id == "course-1"
    assert question.bloom_level is BloomLevel.UNDERSTAND
    assert question.difficulty.value == "medium"
    assert question.prompt_version == "mcq-v1.1"
    assert question.generator_model == "fake-model"
    assert question.status.value == "draft"
    assert question.source_refs[0].chunk_id == "chunk-1"
    assert question.source_refs[0].page == 1
    assert question.evidence_quote == "mảng đã được sắp xếp"
    option_ids = {option.id for option in question.options}
    assert {
        item.option_id for item in question.distractor_rationales
    } == option_ids - {question.correct_option_id}
    assert question.id.startswith("q_")


def test_question_id_is_deterministic():
    first = validate(payload(valid_question()))
    second = validate(payload(valid_question()))
    assert first.questions[0].id == second.questions[0].id


def test_parses_fenced_and_prose_wrapped_json():
    raw = "Here is the result:\n```json\n" + payload(valid_question()) + "\n```\nDone."
    result = validate(raw)
    assert result.accepted_count == 1


def test_invalid_json_raises_quality_gate_error():
    with pytest.raises(QualityGateError, match="JSON"):
        validate("{not valid")


def test_missing_questions_field_raises_quality_gate_error():
    with pytest.raises(QualityGateError, match="questions"):
        validate('{"refusal_reason": ""}')


def test_evidence_quote_must_come_from_cited_source():
    result = validate(payload(valid_question(evidence_quote="Nội dung bịa đặt.")))
    assert result.accepted_count == 0
    assert "not found" in result.rejected[0].reason


def test_evidence_quote_has_a_length_limit():
    result = validate(payload(valid_question(evidence_quote="x" * 601)))
    assert result.accepted_count == 0
    assert "exceeds" in result.rejected[0].reason


def test_evidence_quote_of_500_chars_is_not_rejected_for_length():
    result = validate(payload(valid_question(evidence_quote="x" * 500)))
    assert result.accepted_count == 0
    assert "exceeds" not in result.rejected[0].reason
    assert "not found" in result.rejected[0].reason


def test_unknown_source_id_is_rejected():
    result = validate(payload(valid_question(source_ids=["S9"])))
    assert result.accepted_count == 0
    assert "unknown source_ids" in result.rejected[0].reason


def test_source_ids_must_be_a_list():
    result = validate(payload(valid_question(source_ids="S1")))
    assert result.accepted_count == 0
    assert "non-empty list" in result.rejected[0].reason


def test_duplicate_source_ids_are_collapsed():
    result = validate(payload(valid_question(source_ids=["S1", "S1"])))
    assert result.accepted_count == 1
    assert len(result.questions[0].source_refs) == 1


def test_duplicate_stems_are_rejected():
    result = validate(payload(valid_question(), valid_question()))
    assert result.accepted_count == 1 and result.rejected_count == 1
    assert "duplicate" in result.rejected[0].reason


def test_existing_stems_are_rejected():
    result = validate(
        payload(valid_question()),
        existing_stems=[valid_question()["question"]],
    )
    assert result.accepted_count == 0
    assert "duplicate" in result.rejected[0].reason


def test_requires_rationales_by_default_but_can_be_relaxed():
    question = valid_question()
    question.pop("distractor_rationales")

    strict = validate(payload(question))
    assert strict.accepted_count == 0
    assert "distractor_rationales" in strict.rejected[0].reason

    relaxed = validate(payload(question), require_rationales=False)
    assert relaxed.accepted_count == 1


def test_positional_options_are_rejected():
    question = valid_question(
        options=[
            "Mảng đã được sắp xếp",
            "Mảng có kích thước lũy thừa của 2",
            "Mảng không chứa phần tử trùng lặp",
            "Cả A và B đều đúng",
        ]
    )
    result = validate(payload(question))
    assert result.accepted_count == 0
    assert "position-dependent" in result.rejected[0].reason


def test_partial_batch_keeps_valid_questions():
    invalid = valid_question(
        question="Câu hỏi thứ hai đủ dài?",
        evidence_quote="Nội dung bịa đặt.",
    )
    result = validate(payload(valid_question(), invalid))
    assert result.accepted_count == 1 and result.rejected_count == 1
    assert result.raw_question_count == 2


def test_refusal_reason_is_passed_through():
    result = validate(payload(refusal="Không đủ ngữ cảnh."))
    assert result.questions == ()
    assert result.refusal_reason == "Không đủ ngữ cảnh."
    assert result.raw_question_count == 0


def test_non_object_question_is_rejected():
    result = validate(json.dumps({"questions": ["not an object"], "refusal_reason": ""}))
    assert result.accepted_count == 0
    assert result.rejected[0].reason == "question must be a JSON object"


def test_adapter_errors_are_reported_per_question():
    question = valid_question(
        options=[
            "Mảng đã được sắp xếp",
            "Mảng đã được sắp xếp",
            "Mảng không chứa phần tử trùng lặp",
            "Mảng liên kết động qua con trỏ",
        ]
    )
    result = validate(payload(question))
    assert result.accepted_count == 0
    assert "unique" in result.rejected[0].reason


def test_sources_to_lookup_builds_adapter_table():
    lookup = sources_to_lookup([SOURCE])
    assert lookup["S1"]["chunk_id"] == "chunk-1"
    assert lookup["S1"]["page"] == 1
    assert lookup["S1"]["snippet"].startswith("Tìm kiếm")


SECOND_SOURCE = ContextSource(
    source_id="S2",
    chunk_id="chunk-2",
    doc_id="doc-1",
    file_name="lesson.txt",
    page=2,
    chunk_index=1,
    location="Trang 2",
    content="Mảng liên kết không hỗ trợ truy cập ngẫu nhiên theo chỉ số.",
)


def test_question_plan_can_require_a_specific_source_and_tier():
    result = validate_generated_questions(
        payload(valid_question(source_ids=["S1"])),
        course_id="course-1",
        source_refs=[SOURCE, SECOND_SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[(BloomLevel.APPLY, "hard", "S1")],
    )

    assert result.accepted_count == 1
    question = result.questions[0]
    assert question.bloom_level is BloomLevel.APPLY
    assert question.difficulty.value == "hard"


def test_question_plan_rejects_a_question_that_ignores_its_assigned_source():
    result = validate_generated_questions(
        payload(valid_question(source_ids=["S1"])),
        course_id="course-1",
        source_refs=[SOURCE, SECOND_SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[(BloomLevel.APPLY, "hard", "S2")],
    )

    assert result.accepted_count == 0
    assert "assigned source S2" in result.rejected[0].reason


def test_question_plan_requires_evidence_from_the_assigned_source():
    result = validate_generated_questions(
        payload(valid_question(source_ids=["S1", "S2"])),
        course_id="course-1",
        source_refs=[SOURCE, SECOND_SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[(BloomLevel.APPLY, "hard", "S2")],
    )

    assert result.accepted_count == 0
    assert "not found" in result.rejected[0].reason


def test_question_plan_maps_by_plan_index_when_a_slot_is_skipped():
    result = validate_generated_questions(
        payload(
            valid_question(
                question="Câu thứ hai của kế hoạch hỏi điều gì?",
                plan_index=2,
                source_ids=["S2"],
                evidence_quote="không hỗ trợ truy cập ngẫu nhiên",
            ),
            valid_question(
                question="Câu thứ nhất của kế hoạch hỏi điều gì?",
                plan_index=1,
            ),
        ),
        course_id="course-1",
        source_refs=[SOURCE, SECOND_SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[
            (BloomLevel.REMEMBER, "easy", "S1"),
            (BloomLevel.APPLY, "medium", "S2"),
            (BloomLevel.CREATE, "hard", "S1"),
        ],
    )

    assert result.accepted_count == 2
    # Raw output order is 2 then 1; each question keeps the tier of its slot.
    assert [question.bloom_level for question in result.questions] == [
        BloomLevel.APPLY,
        BloomLevel.REMEMBER,
    ]
    assert [question.difficulty.value for question in result.questions] == [
        "medium",
        "easy",
    ]


def test_question_plan_uses_the_matching_source_when_plan_index_is_missing():
    result = validate_generated_questions(
        payload(
            valid_question(
                question="Câu hỏi bám nguồn thứ hai của kế hoạch?",
                source_ids=["S2"],
                evidence_quote="không hỗ trợ truy cập ngẫu nhiên",
            )
        ),
        course_id="course-1",
        source_refs=[SOURCE, SECOND_SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[
            (BloomLevel.REMEMBER, "easy", "S1"),
            (BloomLevel.APPLY, "medium", "S2"),
        ],
    )

    assert result.accepted_count == 1
    # Positional mapping would wrongly tag this as REMEMBER.
    assert result.questions[0].bloom_level is BloomLevel.APPLY


def test_question_plan_rejects_duplicate_plan_index():
    result = validate_generated_questions(
        payload(
            valid_question(question="Câu thứ nhất của kế hoạch?", plan_index=1),
            valid_question(question="Câu thứ hai của kế hoạch?", plan_index=1),
        ),
        course_id="course-1",
        source_refs=[SOURCE, SECOND_SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[
            (BloomLevel.REMEMBER, "easy", "S1"),
            (BloomLevel.APPLY, "medium", "S1"),
        ],
    )

    assert result.accepted_count == 1
    assert "duplicate plan_index" in result.rejected[0].reason


def test_question_plan_rejects_an_out_of_range_plan_index():
    result = validate_generated_questions(
        payload(valid_question(plan_index=3)),
        course_id="course-1",
        source_refs=[SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[
            (BloomLevel.REMEMBER, "easy", "S1"),
            (BloomLevel.APPLY, "medium", "S1"),
        ],
    )

    assert result.accepted_count == 0
    assert "between 1 and 2" in result.rejected[0].reason


def test_rejected_question_releases_its_plan_slot():
    result = validate(
        payload(
            valid_question(
                question="Câu đầu bị loại vì trích sai bằng chứng?",
                plan_index=1,
                evidence_quote="chuỗi không xuất hiện trong nguồn",
            ),
            valid_question(
                question="Câu thay thế cho đúng vị trí kế hoạch?",
                plan_index=1,
            ),
        ),
        question_plan=[(BloomLevel.REMEMBER, "easy", "S1")],
    )

    assert result.accepted_count == 1
    assert result.rejected[0].index == 0
    assert result.questions[0].bloom_level is BloomLevel.REMEMBER


def test_question_plan_rejects_questions_beyond_the_last_slot():
    result = validate_generated_questions(
        payload(
            valid_question(question="Câu đầu tiên của kế hoạch?"),
            valid_question(question="Câu thừa ngoài kế hoạch?"),
        ),
        course_id="course-1",
        source_refs=[SOURCE],
        bloom_level=BloomLevel.UNDERSTAND,
        difficulty="medium",
        question_plan=[(BloomLevel.REMEMBER, "easy", "S1")],
    )

    assert result.accepted_count == 1
    assert "extra question" in result.rejected[0].reason
