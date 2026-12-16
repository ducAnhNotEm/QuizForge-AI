"""Adaptive diagnostic and learner-profile tests (no network, no Chroma)."""

from fastapi.testclient import TestClient

from backend.app import AppServices, create_app
from backend.catalog import CourseCatalog
from backend.concepts import ConceptCatalog, ConceptRecord, make_concept_id
from backend.learning import (
    LINEAR_STRATEGY,
    LearningService,
    _cognitive_level,
)
from backend.question_bank import InMemoryQuestionBank
from backend.schemas import (
    BloomLevel,
    CognitiveMastery,
    DifficultyLevel,
    LearnerLevel,
    OptionItem,
    QuestionStatus,
    TargetMCQuestion,
)

OPTION_IDS = ["A", "B", "C", "D"]


def build_question(
    course_id,
    index,
    *,
    difficulty="medium",
    bloom="understand",
    concept_ids=None,
    status=QuestionStatus.DRAFT,
):
    return TargetMCQuestion(
        id=f"q{index:02d}",
        course_id=course_id,
        difficulty=DifficultyLevel(difficulty),
        bloom_level=BloomLevel(bloom),
        question=f"Câu hỏi kiểm tra số {index} về nội dung bài học?",
        options=[
            OptionItem(id=option_id, text=f"Phương án {option_id} của câu {index}")
            for option_id in OPTION_IDS
        ],
        correct_option_id="A",
        explanation=f"Giải thích đáp án đúng cho câu hỏi số {index}.",
        concept_ids=list(concept_ids or []),
        status=status,
    )


def setup(specs):
    """Create a course and seed the question bank with ``specs``.

    Each spec is a dict forwarded to :func:`build_question`.
    """
    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
    )
    client = TestClient(create_app(services))
    course = client.post(
        "/api/courses", json={"name": "Cấu trúc dữ liệu", "description": "Môn mẫu"}
    ).json()["data"]

    questions = []
    for index, spec in enumerate(specs):
        question = build_question(course["id"], index, **spec)
        questions.append(services.questions.add(question))
    return client, services, course["id"], questions


def start(client, course_id, **overrides):
    payload = {"learner_id": "learner-1"}
    payload.update(overrides)
    return client.post(f"/api/courses/{course_id}/diagnostics", json=payload)


def correct_option_for(services, question_id):
    return services.questions.get(question_id).correct_option_id


def answer(client, services, session, *, option="correct"):
    question = session["question"]
    correct = correct_option_for(services, question["id"])
    if option == "correct":
        selected = correct
    elif option == "wrong":
        selected = next(
            option_id for option_id in OPTION_IDS if option_id != correct
        )
    else:
        selected = option
    return client.post(
        f"/api/diagnostics/{session['session_id']}/answers",
        json={"question_id": question["id"], "selected_option_id": selected},
    )


# --------------------------------------------------------------------------- #
# Readiness
# --------------------------------------------------------------------------- #


def test_diagnostic_reports_not_ready_when_bank_is_too_small():
    client, _, course_id, _ = setup([{"difficulty": "medium"} for _ in range(3)])

    response = start(client, course_id)

    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "DIAGNOSTIC_NOT_READY"
    assert body["error"]["details"]["available"] == 3
    assert body["error"]["details"]["required"] == 4
    assert body["error"]["details"]["request_id"]


def test_rejected_questions_are_not_counted_as_usable():
    client, _, course_id, _ = setup(
        [{"difficulty": "medium"} for _ in range(3)]
        + [{"difficulty": "medium", "status": QuestionStatus.REJECTED}]
    )

    response = start(client, course_id)

    assert response.status_code == 422
    assert response.json()["error"]["details"]["available"] == 3


def test_unknown_course_returns_404():
    client, _, _, _ = setup([{"difficulty": "medium"} for _ in range(4)])

    response = client.post(
        "/api/courses/course_missing/diagnostics", json={"learner_id": "a"}
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"


# --------------------------------------------------------------------------- #
# Session mechanics
# --------------------------------------------------------------------------- #


def test_first_question_is_medium_and_withholds_the_answer_key():
    client, _, course_id, _ = setup(
        [
            {"difficulty": "easy"},
            {"difficulty": "easy"},
            {"difficulty": "medium"},
            {"difficulty": "medium"},
            {"difficulty": "hard"},
            {"difficulty": "hard"},
        ]
    )

    response = start(client, course_id, question_count=6)
    body = response.json()

    assert response.status_code == 201
    session = body["data"]
    assert session["status"] == "in_progress"
    assert session["question"]["difficulty"] == "medium"
    assert session["progress"] == {
        "answered": 0,
        "total_planned": 6,
        "min_questions": 4,
    }
    assert "correct_option_id" not in session["question"]
    assert "explanation" not in session["question"]
    assert session["result"] is None


def test_a_wrong_answer_moves_the_next_question_to_easy():
    client, services, course_id, _ = setup(
        [
            {"difficulty": "medium"},
            {"difficulty": "medium"},
            {"difficulty": "easy"},
            {"difficulty": "hard"},
        ]
    )

    session = start(client, course_id).json()["data"]
    assert session["question"]["difficulty"] == "medium"

    response = answer(client, services, session, option="wrong")
    body = response.json()["data"]

    assert response.status_code == 200
    assert body["status"] == "in_progress"
    assert body["feedback"]["is_correct"] is False
    assert body["feedback"]["correct_option_id"] == "A"
    assert body["question"]["difficulty"] == "easy"
    assert body["progress"]["answered"] == 1


def test_correct_answer_reveals_explanation_and_updates_mastery():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium", "concept_ids": ["binary_search"]} for _ in range(4)]
    )

    session = start(client, course_id).json()["data"]
    response = answer(client, services, session)
    body = response.json()["data"]

    assert body["feedback"]["is_correct"] is True
    assert body["feedback"]["explanation"]
    assert body["feedback"]["topic_id"] == "concept:binary_search"
    assert body["feedback"]["topic_name"] == "Binary search"

    profile = client.get(
        f"/api/courses/{course_id}/profile", params={"learner_id": "learner-1"}
    ).json()["data"]
    assert profile["assessed"] is True
    assert profile["answered"] == 1
    assert profile["topics"][0]["attempts"] == 1
    assert profile["topics"][0]["mastery"] == 0.65


def test_concept_ids_are_shown_with_their_display_name():
    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
    )
    client = TestClient(create_app(services))
    course = client.post(
        "/api/courses",
        json={"name": "Mạng nâng cao", "description": "Môn mẫu"},
    ).json()["data"]

    concept_id = make_concept_id(course["id"], "Mạng cảm biến không dây")
    services.concepts = ConceptCatalog(
        [
            ConceptRecord(
                concept_id=concept_id,
                course_id=course["id"],
                name="Mạng cảm biến không dây",
                importance=0.8,
            )
        ]
    )
    for index in range(4):
        services.questions.add(
            build_question(
                course["id"],
                index,
                difficulty="medium",
                concept_ids=[concept_id],
            )
        )

    session = start(client, course["id"]).json()["data"]
    first = answer(client, services, session).json()["data"]
    assert first["feedback"]["topic_id"] == f"concept:{concept_id}"
    assert first["feedback"]["topic_name"] == "Mạng cảm biến không dây"

    session = first
    while session["status"] == "in_progress":
        session = answer(client, services, session).json()["data"]

    result = session["result"]
    assert result["weakest_topic"]["topic_id"] == f"concept:{concept_id}"
    assert result["weakest_topic"]["name"] == "Mạng cảm biến không dây"
    assert result["recommendation"]["topic_name"] == "Mạng cảm biến không dây"

    profile = client.get(
        f"/api/courses/{course['id']}/profile",
        params={"learner_id": "learner-1"},
    ).json()["data"]
    assert [topic["name"] for topic in profile["topics"]] == [
        "Mạng cảm biến không dây"
    ]
    assert "Mạng cảm biến không dây" in profile["recommendation"]["title"]


def test_unknown_concept_id_falls_back_to_a_humanised_label():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium", "concept_ids": ["concept_unknown"]} for _ in range(4)]
    )

    session = start(client, course_id).json()["data"]
    feedback = answer(client, services, session).json()["data"]["feedback"]

    assert feedback["topic_name"] == "Unknown"


def test_skipping_a_question_counts_as_wrong_and_is_recorded():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium"} for _ in range(4)]
    )

    session = start(client, course_id).json()["data"]
    response = answer(client, services, session, option=None)
    feedback = response.json()["data"]["feedback"]

    assert feedback["is_correct"] is False
    assert feedback["selected_option_id"] is None
    assert feedback["correct_option_id"] == "A"


def test_answering_a_question_that_is_not_served_returns_conflict():
    client, _, course_id, questions = setup(
        [{"difficulty": "medium"} for _ in range(4)]
    )
    session = start(client, course_id).json()["data"]
    other_id = next(
        question.id
        for question in questions
        if question.id != session["question"]["id"]
    )

    response = client.post(
        f"/api/diagnostics/{session['session_id']}/answers",
        json={"question_id": other_id, "selected_option_id": "A"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DIAGNOSTIC_QUESTION_MISMATCH"


def test_answering_finished_session_returns_conflict():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium"} for _ in range(4)]
    )

    session = start(client, course_id).json()["data"]
    while session["status"] == "in_progress":
        session = answer(client, services, session).json()["data"]
    finished_question = session["progress"]["answered"]

    response = client.post(
        f"/api/diagnostics/{session['session_id']}/answers",
        json={"question_id": "q00", "selected_option_id": "A"},
    )

    assert finished_question == 4
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DIAGNOSTIC_COMPLETED"


def test_get_session_resumes_without_replaying_feedback():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium"} for _ in range(4)]
    )
    session = start(client, course_id).json()["data"]
    answered = answer(client, services, session).json()["data"]

    response = client.get(f"/api/diagnostics/{answered['session_id']}")
    body = response.json()["data"]

    assert response.status_code == 200
    assert body["feedback"] is None
    assert body["question"]["id"] == answered["question"]["id"]
    assert body["progress"]["answered"] == 1


# --------------------------------------------------------------------------- #
# Completion and profile
# --------------------------------------------------------------------------- #


def test_all_correct_answers_produce_an_advanced_recommendation():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium", "concept_ids": ["sorting"]} for _ in range(6)]
    )

    session = start(client, course_id, question_count=6).json()["data"]
    while session["status"] == "in_progress":
        session = answer(client, services, session).json()["data"]

    result = session["result"]
    assert session["question"] is None
    assert result["status"] == "completed"
    assert result["answered"] == 6
    assert result["correct"] == 6
    assert result["confidence"] == 1.0
    assert result["level"] == "advanced"
    assert result["weakest_topic"]["topic_id"] == "concept:sorting"
    assert result["recommendation"]["action"] == "advance"
    assert len(result["recommendation"]["question_ids"]) == 5


def test_final_feedback_keeps_the_correct_option_text():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium"} for _ in range(4)]
    )

    session = start(client, course_id, question_count=4).json()["data"]
    last_question = None
    last_feedback = None
    while session["status"] == "in_progress":
        last_question = services.questions.get(session["question"]["id"])
        session = answer(client, services, session).json()["data"]
        last_feedback = session["feedback"]

    assert session["question"] is None
    assert last_feedback is not None
    expected_correct = next(
        option.text
        for option in last_question.options
        if option.id == last_feedback["correct_option_id"]
    )
    expected_selected = next(
        option.text
        for option in last_question.options
        if option.id == last_feedback["selected_option_id"]
    )
    # The completion response sets ``question`` to null; the feedback must stay
    # self-contained so the UI can still render the full answer text.
    assert last_feedback["correct_option_text"] == expected_correct
    assert last_feedback["selected_option_text"] == expected_selected


def test_all_wrong_answers_recommend_practising_the_weak_topic():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium", "concept_ids": ["sorting"]} for _ in range(6)]
    )

    session = start(client, course_id, question_count=6).json()["data"]
    topic_id = None
    while session["status"] == "in_progress":
        response = answer(client, services, session, option="wrong").json()["data"]
        session = response
        topic_id = response["feedback"]["topic_id"]

    result = session["result"]
    assert result["correct"] == 0
    assert result["level"] == "needs_support"
    recommendation = result["recommendation"]
    assert recommendation["action"] == "practice_topic"
    assert recommendation["topic_id"] == topic_id
    assert recommendation["question_ids"]

    profile = client.get(
        f"/api/courses/{course_id}/profile", params={"learner_id": "learner-1"}
    ).json()["data"]
    assert profile["sessions"] == 1
    assert profile["answered"] == 6
    assert profile["weakest_topic"]["topic_id"] == topic_id


def test_profile_is_scoped_by_learner_and_starts_unassessed():
    client, services, course_id, _ = setup(
        [{"difficulty": "medium"} for _ in range(4)]
    )

    empty = client.get(
        f"/api/courses/{course_id}/profile", params={"learner_id": "new-learner"}
    ).json()["data"]
    assert empty["assessed"] is False
    assert empty["level"] == "unknown"
    assert empty["recommendation"]["action"] == "start_diagnostic"

    session = start(client, course_id, learner_id="learner-2").json()["data"]
    while session["status"] == "in_progress":
        session = answer(client, services, session).json()["data"]

    trained = client.get(
        f"/api/courses/{course_id}/profile", params={"learner_id": "learner-2"}
    ).json()["data"]
    other = client.get(
        f"/api/courses/{course_id}/profile", params={"learner_id": "new-learner"}
    ).json()["data"]

    assert trained["assessed"] is True
    assert trained["answered"] == 4
    assert other["assessed"] is False


def test_profile_without_questions_lists_no_topics():
    client, _, course_id, _ = setup([])

    response = client.get(
        f"/api/courses/{course_id}/profile", params={"learner_id": "learner-1"}
    )
    body = response.json()["data"]

    assert response.status_code == 200
    assert body["assessed"] is False
    assert body["topics"] == []


def test_result_lists_all_six_cognitive_tiers_even_when_some_are_untested():
    client, services, course_id, _ = setup(
        [{"difficulty": "easy", "bloom": "remember"} for _ in range(4)]
    )

    session = start(client, course_id, question_count=4).json()["data"]
    while session["status"] == "in_progress":
        session = answer(client, services, session).json()["data"]

    result = session["result"]
    assert [item["bloom_level"] for item in result["cognitive"]] == [
        "remember",
        "understand",
        "apply",
        "analyze",
        "evaluate",
        "create",
    ]
    assert result["cognitive"][0]["attempts"] == 4
    assert all(item["attempts"] == 0 for item in result["cognitive"][1:])
    assert result["cognitive_level"] == "remember"


def test_linear_exam_preserves_the_order_passed_by_the_route():
    questions = [
        build_question("course", 1, difficulty="hard", bloom="remember"),
        build_question("course", 2, difficulty="easy", bloom="understand"),
        build_question("course", 3, difficulty="easy", bloom="create"),
        build_question("course", 4, difficulty="medium", bloom="apply"),
    ]
    route_order = [questions[0], questions[1], questions[3], questions[2]]
    service = LearningService()

    session = service.start_diagnostic(
        course_id="course",
        learner_id="learner",
        questions=questions,
        question_count=4,
        strategy=LINEAR_STRATEGY,
        question_ids=[question.id for question in route_order],
    )

    served = []
    while session.status == "in_progress":
        served.append(session.question.bloom_level.value)
        session = service.answer(
            session_id=session.session_id,
            question_id=session.question.id,
            selected_option_id="A",
        )

    assert served == ["remember", "understand", "apply", "create"]


def _run_linear(service, *, course_id, learner_id, questions, correct_count):
    session = service.start_diagnostic(
        course_id=course_id,
        learner_id=learner_id,
        questions=questions,
        question_count=len(questions),
        strategy=LINEAR_STRATEGY,
        question_ids=[question.id for question in questions],
    )
    answered = 0
    while session.status == "in_progress":
        session = service.answer(
            session_id=session.session_id,
            question_id=session.question.id,
            selected_option_id="A" if answered < correct_count else "B",
        )
        answered += 1
    return session


def test_bloom_gate_unlocks_next_tier_after_three_correct_apply_answers():
    questions = [
        build_question("course", index, difficulty="medium", bloom="apply")
        for index in range(4)
    ]
    service = LearningService()

    session = _run_linear(
        service,
        course_id="course",
        learner_id="learner",
        questions=questions,
        correct_count=3,
    )

    gate = session.result.bloom_gate
    assert gate.unlocked_level == BloomLevel.ANALYZE
    assert gate.next_level == BloomLevel.EVALUATE
    assert gate.newly_unlocked == [BloomLevel.ANALYZE]
    assert gate.current_attempts == 0
    assert "Đã mở khóa Phân tích" in gate.message

    profile_gate = service.bloom_gate(course_id="course", learner_id="learner")
    assert profile_gate.unlocked_level == BloomLevel.ANALYZE
    assert profile_gate.newly_unlocked == []


def test_bloom_gate_stays_closed_below_sixty_percent():
    questions = [
        build_question("course", index, difficulty="medium", bloom="apply")
        for index in range(4)
    ]
    service = LearningService()

    session = _run_linear(
        service,
        course_id="course",
        learner_id="learner",
        questions=questions,
        correct_count=2,
    )

    gate = session.result.bloom_gate
    assert gate.unlocked_level == BloomLevel.APPLY
    assert gate.next_level == BloomLevel.ANALYZE
    assert gate.newly_unlocked == []
    assert gate.current_attempts == 4
    assert gate.current_correct == 2
    assert gate.current_mastery == 0.5


def test_bloom_gate_never_relocks_an_unlocked_tier():
    apply_questions = [
        build_question("course", index, difficulty="medium", bloom="apply")
        for index in range(4)
    ]
    analyze_questions = [
        build_question("course", index + 10, difficulty="medium", bloom="analyze")
        for index in range(4)
    ]
    service = LearningService()

    _run_linear(
        service,
        course_id="course",
        learner_id="learner",
        questions=apply_questions,
        correct_count=4,
    )
    session = _run_linear(
        service,
        course_id="course",
        learner_id="learner",
        questions=analyze_questions,
        correct_count=0,
    )

    gate = session.result.bloom_gate
    assert gate.unlocked_level == BloomLevel.ANALYZE
    assert gate.next_level == BloomLevel.EVALUATE
    assert gate.newly_unlocked == []
    assert gate.current_attempts == 4
    assert gate.current_correct == 0


def test_exam_access_is_a_placement_probe_until_the_first_exam_completes():
    questions = [
        build_question("course", index, difficulty="medium", bloom="apply")
        for index in range(4)
    ]
    service = LearningService()

    before = service.exam_access(course_id="course", learner_id="learner")
    assert before.placement is True
    assert before.max_bloom_level == BloomLevel.CREATE

    _run_linear(
        service,
        course_id="course",
        learner_id="learner",
        questions=questions,
        correct_count=3,
    )

    after = service.exam_access(course_id="course", learner_id="learner")
    assert after.placement is False
    assert after.max_bloom_level == BloomLevel.ANALYZE
    assert after.gate.unlocked_level == BloomLevel.ANALYZE


def cognitive_item(level, attempts, correct):
    return CognitiveMastery(
        bloom_level=level,
        name=level.value,
        attempts=attempts,
        correct=correct,
        mastery=correct / attempts if attempts else 0.0,
        level=LearnerLevel.NEEDS_SUPPORT,
    )


def test_cognitive_level_requires_evidence_and_never_invents_a_low_tier():
    assert _cognitive_level(
        [
            cognitive_item(BloomLevel.REMEMBER, 3, 0),
            cognitive_item(BloomLevel.CREATE, 1, 1),
        ]
    ) is None

    assert (
        _cognitive_level(
            [
                cognitive_item(BloomLevel.REMEMBER, 3, 3),
                cognitive_item(BloomLevel.CREATE, 1, 1),
            ]
        )
        == BloomLevel.REMEMBER
    )

    assert (
        _cognitive_level(
            [
                cognitive_item(BloomLevel.REMEMBER, 3, 3),
                cognitive_item(BloomLevel.CREATE, 2, 2),
            ]
        )
        == BloomLevel.CREATE
    )
