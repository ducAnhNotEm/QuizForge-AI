"""Full-coverage exam API tests (no network, no Chroma)."""

import asyncio
import hashlib
import json
import re

from fastapi.testclient import TestClient

from backend.app import AppServices, create_app
from backend.catalog import CourseCatalog
from backend.llm_client import LLMResponse, LLMTransientError
from backend.question_bank import InMemoryQuestionBank
from backend.schemas import (
    BloomLevel,
    DocumentChunk,
    ParsedDocument,
    ParsedPage,
    QuestionStatus,
    RetrievalResult,
    RetrievedChunk,
)

EVIDENCE = "mảng đã được sắp xếp"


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


CHUNKS = [make_chunk(index) for index in range(12)]


class BoomRetriever:
    def __init__(self, chunks):
        self.chunks = chunks
        self.fallback_calls = []

    def retrieve(self, **kwargs):  # pragma: no cover - exam uses fallback
        raise AssertionError("exam creation must not use similarity search")

    def retrieve_fallback(self, *, course_id, top_k=5):
        self.fallback_calls.append({"course_id": course_id, "top_k": top_k})
        return RetrievalResult.from_chunks(
            course_id=course_id, query="", chunks=list(self.chunks)
        )


class ExamLLM:
    """Return exactly as many unique questions as the prompt asks for."""

    def __init__(self, fail_first: bool = False):
        self.calls = 0
        self.counter = 0
        self.fail_first = fail_first
        self.fail_all = False
        self.fail_until = 0
        self.raise_calls: set[int] = set()
        self.return_counts: dict[int, int] = {}
        self.emit_plan_index = False
        self.skip_plan_by_call: dict[int, set[int]] = {}

    async def generate(self, payload):
        self.calls += 1
        if self.calls in self.raise_calls:
            raise LLMTransientError(f"temporary provider failure on call {self.calls}")
        if self.fail_all or self.calls <= self.fail_until:
            content = json.dumps(
                {"questions": [], "refusal_reason": ""}, ensure_ascii=False
            )
            return LLMResponse(
                content=content,
                provider="fake",
                model="fake-model",
                prompt_tokens=10,
                completion_tokens=5,
                finish_reason="stop",
            )
        user = payload.messages[-1]["content"]
        match = re.search(r"Số câu hỏi cần sinh:\s*(\d+)", user)
        count = int(match.group(1)) if match else 1
        count = self.return_counts.get(self.calls, count)
        assigned_sources = re.findall(r"Nguồn bắt buộc:\s*(S\d+)", user)
        plan = []
        for line in user.splitlines():
            item = re.match(r"\s*(\d+)\. Bloom ", line)
            if not item:
                continue
            source_match = re.search(r"Nguồn bắt buộc: (S\d+)", line)
            plan.append(
                (
                    int(item.group(1)),
                    source_match.group(1) if source_match else "S1",
                )
            )
        skipped = self.skip_plan_by_call.get(self.calls, set())
        if plan:
            slots = [item for item in plan if item[0] not in skipped][:count]
        else:
            slots = [
                (
                    index + 1,
                    assigned_sources[index] if index < len(assigned_sources) else "S1",
                )
                for index in range(count)
            ]
        questions = []
        for index, (plan_index, source) in enumerate(slots):
            self.counter += 1
            number = self.counter
            evidence = (
                "nội dung bịa đặt"
                if self.fail_first and self.calls == 1 and index == 0
                else EVIDENCE
            )
            question = {
                "question": (
                    f"Điều kiện số {number} của tìm kiếm nhị phân là gì?"
                ),
                "options": [
                    "Mảng đã được sắp xếp",
                    "Mảng có kích thước lũy thừa của 2",
                    "Mảng không có phần tử trùng lặp",
                    "Mảng được lưu trên bộ nhớ ngoài",
                ],
                "correct_option_id": "A",
                "explanation": (
                    "Tìm kiếm nhị phân chỉ đúng khi mảng đã được sắp xếp."
                ),
                "distractor_rationales": [
                    {"option_id": "B", "rationale": "Kích thước không bắt buộc."},
                    {"option_id": "C", "rationale": "Trùng lặp không phá điều kiện."},
                    {"option_id": "D", "rationale": "Vị trí lưu trữ không liên quan."},
                ],
                "source_ids": [source],
                "evidence_quote": evidence,
            }
            if self.emit_plan_index and plan:
                question["plan_index"] = plan_index
            questions.append(question)
        content = json.dumps(
            {"questions": questions, "refusal_reason": ""}, ensure_ascii=False
        )
        return LLMResponse(
            content=content,
            provider="fake",
            model="fake-model",
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )


def fake_parse_document(path):
    data = path.read_bytes()
    text = data.decode("utf-8", errors="ignore") or "x"
    return ParsedDocument(
        file_name=path.name,
        file_type=path.suffix.lstrip(".").lower() or "txt",
        sha256=hashlib.sha256(data).hexdigest(),
        pages=[ParsedPage(page=None, text=text)],
        total_characters=len(text),
    )


def fake_index_document(document, *, doc_id, course_id, **kwargs):
    return [
        DocumentChunk(
            chunk_id=f"{doc_id}-0",
            doc_id=doc_id,
            course_id=course_id,
            file_name=document.file_name,
            page=None,
            content=CHUNKS[0].content,
            chunk_index=0,
        )
    ]


def make_client(llm=None, chunks=None):
    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
        parse_document=fake_parse_document,
        index_document=fake_index_document,
        retriever=BoomRetriever(chunks if chunks is not None else CHUNKS),
        llm_client=llm or ExamLLM(),
    )
    return TestClient(create_app(services)), services


def create_course_with_document(client):
    course = client.post(
        "/api/courses", json={"name": "Cấu trúc dữ liệu", "description": ""}
    )
    assert course.status_code == 201
    course_id = course.json()["data"]["id"]
    upload = client.post(
        f"/api/courses/{course_id}/documents",
        files={"file": ("lesson.txt", b"noi dung", "text/plain")},
    )
    assert upload.status_code == 201
    return course_id


def test_exam_generation_covers_document_and_all_bloom_tiers():
    client, services = make_client()
    course_id = create_course_with_document(client)

    response = client.post(f"/api/courses/{course_id}/exams", json={})
    assert response.status_code == 201
    data = response.json()["data"]

    assert data["coverage"]["questions_planned"] == 12
    assert data["coverage"]["questions_generated"] == 12
    assert data["coverage"]["chunks_sampled"] == 12
    assert data["coverage"]["chunks_used"] == 12
    assert {item["bloom_level"] for item in data["blueprint"]} == {
        "remember",
        "understand",
        "apply",
        "analyze",
        "evaluate",
        "create",
    }

    session = data["session"]
    assert session["progress"]["total_planned"] == 12
    assert session["question"]["bloom_level"] == "remember"

    accepted = services.questions.list(course_id, status=QuestionStatus.ACCEPTED)
    assert len(accepted) == 12


def test_linear_exam_serves_easy_to_hard_and_reports_cognitive_result():
    client, services = make_client()
    course_id = create_course_with_document(client)

    created = client.post(f"/api/courses/{course_id}/exams", json={}).json()["data"]
    session = created["session"]
    sequence = [session["question"]["bloom_level"]]

    while session["status"] == "in_progress":
        question_id = session["question"]["id"]
        correct_option = services.questions.get(question_id).correct_option_id
        answer = client.post(
            f"/api/diagnostics/{session['session_id']}/answers",
            json={
                "question_id": question_id,
                "selected_option_id": correct_option,
            },
        )
        assert answer.status_code == 200
        session = answer.json()["data"]
        if session["question"] is not None:
            sequence.append(session["question"]["bloom_level"])

    bloom_order = ["remember", "understand", "apply", "analyze", "evaluate", "create"]
    positions = [bloom_order.index(level) for level in sequence]
    assert positions == sorted(positions)
    assert sorted(set(sequence)) == sorted(bloom_order)

    result = session["result"]
    assert len(result["cognitive"]) == 6
    assert [item["bloom_level"] for item in result["cognitive"]] == bloom_order
    assert result["cognitive_level"] in bloom_order
    assert result["answered"] == 12


def test_topup_recovery_keeps_the_full_exam_ordered_easy_to_hard():
    client, _ = make_client(ExamLLM(fail_first=True))
    course_id = create_course_with_document(client)

    created = client.post(f"/api/courses/{course_id}/exams", json={}).json()["data"]
    assert created["coverage"]["retried_slots"] >= 1
    assert created["coverage"]["recovered_slots"] >= 1
    assert created["coverage"]["chunks_used"] == 12

    session = created["session"]
    sequence = [session["question"]["bloom_level"]]
    while session["status"] == "in_progress":
        answer = client.post(
            f"/api/diagnostics/{session['session_id']}/answers",
            json={
                "question_id": session["question"]["id"],
                "selected_option_id": "A",
            },
        )
        assert answer.status_code == 200
        session = answer.json()["data"]
        if session["question"] is not None:
            sequence.append(session["question"]["bloom_level"])

    bloom_order = ["remember", "understand", "apply", "analyze", "evaluate", "create"]
    positions = [bloom_order.index(level) for level in sequence]
    assert positions == sorted(positions)


def test_second_exam_reuses_bank_questions_when_generation_yields_nothing():
    llm = ExamLLM()
    client, services = make_client(llm)
    course_id = create_course_with_document(client)

    first = client.post(f"/api/courses/{course_id}/exams", json={})
    assert first.status_code == 201
    assert first.json()["data"]["coverage"]["questions_generated"] == 12
    calls_after_first_exam = llm.calls

    llm.fail_all = True
    second = client.post(f"/api/courses/{course_id}/exams", json={})
    assert second.status_code == 201
    coverage = second.json()["data"]["coverage"]
    assert coverage["questions_generated"] == 0
    assert coverage["questions_reused"] == 12
    assert coverage["questions_total"] == 12
    assert coverage["chunks_used"] == 12
    assert (
        second.json()["data"]["session"]["progress"]["total_planned"] == 12
    )
    assert len(services.questions.list(course_id)) == 12
    # A fully populated bank answers the same blueprint without any LLM call.
    assert llm.calls == calls_after_first_exam


def test_exam_reuses_bank_slots_before_calling_the_model():
    llm = ExamLLM()
    client, services = make_client(llm)
    course_id = create_course_with_document(client)

    first = client.post(f"/api/courses/{course_id}/exams", json={})
    assert first.status_code == 201
    calls_after_first_exam = llm.calls

    # Abandon the first attempt (session stays incomplete, so the second exam
    # is still a placement exam with the same blueprint).
    second = client.post(f"/api/courses/{course_id}/exams", json={})
    assert second.status_code == 201
    coverage = second.json()["data"]["coverage"]
    assert coverage["questions_reused"] == 12
    assert coverage["questions_generated"] == 0
    assert llm.calls == calls_after_first_exam
    assert (
        second.json()["data"]["session"]["progress"]["total_planned"] == 12
    )


def test_gated_exam_fills_a_short_plan_from_the_bank_without_locked_tiers():
    chunks = [make_chunk(index) for index in range(9)]
    llm = ExamLLM()
    client, services = make_client(llm, chunks=chunks)
    course_id = create_course_with_document(client)

    first = client.post(f"/api/courses/{course_id}/exams", json={})
    assert first.status_code == 201
    session = first.json()["data"]["session"]
    while session["status"] == "in_progress":
        response = client.post(
            f"/api/diagnostics/{session['session_id']}/answers",
            json={
                "question_id": session["question"]["id"],
                "selected_option_id": None,
            },
        )
        assert response.status_code == 200
        session = response.json()["data"]
    assert session["result"]["bloom_gate"]["unlocked_level"] == "apply"

    # The bank fills the three planned slots whose (chunk, tier) match exactly
    # before the model is called; the main batch generates the other seven.
    llm.return_counts[2] = 7
    second = client.post(f"/api/courses/{course_id}/exams", json={})
    assert second.status_code == 201
    data = second.json()["data"]
    coverage = data["coverage"]
    assert coverage["questions_planned"] == 10
    assert coverage["questions_generated"] == 7
    assert coverage["questions_reused"] == 3
    assert coverage["questions_total"] == 10

    served = set()
    session = data["session"]
    while session["status"] == "in_progress":
        served.add(session["question"]["bloom_level"])
        response = client.post(
            f"/api/diagnostics/{session['session_id']}/answers",
            json={
                "question_id": session["question"]["id"],
                "selected_option_id": None,
            },
        )
        assert response.status_code == 200
        session = response.json()["data"]
    assert served <= {"remember", "understand", "apply"}


def test_second_exam_after_completion_is_gated_by_unlocked_bloom_level():
    many = [make_chunk(index) for index in range(25)]
    client, services = make_client(chunks=many)
    course_id = create_course_with_document(client)

    first = client.post(f"/api/courses/{course_id}/exams", json={}).json()["data"]
    assert first["access"]["placement"] is True

    session = first["session"]
    bloom_order = {level: index for index, level in enumerate(BloomLevel)}
    while session["status"] == "in_progress":
        question = services.questions.get(session["question"]["id"])
        if bloom_order[question.bloom_level] <= bloom_order[BloomLevel.ANALYZE]:
            selected = question.correct_option_id
        else:
            selected = next(
                option_id
                for option_id in ("A", "B", "C", "D")
                if option_id != question.correct_option_id
            )
        response = client.post(
            f"/api/diagnostics/{session['session_id']}/answers",
            json={
                "question_id": question.id,
                "selected_option_id": selected,
            },
        )
        assert response.status_code == 200
        session = response.json()["data"]

    gate = session["result"]["bloom_gate"]
    assert gate["unlocked_level"] == "evaluate"
    assert gate["next_level"] == "create"
    assert gate["newly_unlocked"] == ["analyze", "evaluate"]

    second = client.post(f"/api/courses/{course_id}/exams", json={}).json()["data"]
    assert second["access"]["placement"] is False
    assert second["access"]["max_bloom_level"] == "evaluate"
    assert {item["bloom_level"] for item in second["blueprint"]} == {
        "remember",
        "understand",
        "apply",
        "analyze",
        "evaluate",
    }


def test_fallback_fills_every_chunk_without_storing_duplicate_stems():
    llm = ExamLLM()
    llm.fail_until = 6  # main batches and both top-up passes fail
    client, services = make_client(llm)
    course_id = create_course_with_document(client)

    response = client.post(f"/api/courses/{course_id}/exams", json={})
    assert response.status_code == 201
    data = response.json()["data"]
    coverage = data["coverage"]
    assert coverage["questions_generated"] == 0
    assert coverage["questions_reused"] == 0
    assert coverage["questions_fallback"] == 12
    assert coverage["questions_total"] == 12
    assert coverage["chunks_used"] == 12
    assert data["session"]["progress"]["total_planned"] == 12
    # Fallback questions stay in this exam session only.
    assert services.questions.list(course_id) == []

    # The hard blueprint tiers could not be generated at all, so the repair pass
    # downgrades uncovered chunks to recall questions instead of failing twice.
    served_blooms = []
    session_id = data["session"]["session_id"]
    for _ in range(coverage["questions_total"]):
        session = services.learning.get_session(session_id)
        served_blooms.append(session.question.bloom_level)
        services.learning.answer(
            session_id=session_id,
            question_id=session.question.id,
            selected_option_id=None,
        )
    assert set(served_blooms) == {BloomLevel.REMEMBER}


def test_exam_requires_indexed_material():
    client, _ = make_client()
    course = client.post("/api/courses", json={"name": "Môn trống", "description": ""})
    course_id = course.json()["data"]["id"]

    response = client.post(f"/api/courses/{course_id}/exams", json={})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NO_CONTEXT"


def test_exam_reports_total_chunks_beyond_the_fifty_question_cap():
    many = [make_chunk(index) for index in range(60)]
    client, _ = make_client(chunks=many)
    course_id = create_course_with_document(client)

    response = client.post(f"/api/courses/{course_id}/exams", json={})

    assert response.status_code == 201
    coverage = response.json()["data"]["coverage"]
    assert coverage["chunks_total"] == 60
    assert coverage["questions_planned"] == 50
    assert coverage["questions_total"] == 50
    # The UI must be able to say 50/60, not 50/50.
    assert coverage["chunks_used"] < coverage["chunks_total"]


def test_plan_index_keeps_tiers_aligned_when_the_model_skips_a_slot():
    llm = ExamLLM()
    llm.emit_plan_index = True
    # The first batch plans ten slots; the model silently drops slot 1.
    llm.skip_plan_by_call = {1: {1}}
    client, services = make_client(llm)
    course_id = create_course_with_document(client)

    response = client.post(f"/api/courses/{course_id}/exams", json={})

    assert response.status_code == 201
    data = response.json()["data"]
    coverage = data["coverage"]
    assert coverage["questions_planned"] == 12
    assert coverage["questions_total"] == 12
    assert coverage["recovered_slots"] >= 1

    expected = {
        item["bloom_level"]: item["count"] for item in data["blueprint"]
    }
    stored = services.questions.list(course_id)
    actual: dict[str, int] = {}
    for question in stored:
        level = question.bloom_level.value
        actual[level] = actual.get(level, 0) + 1
    assert actual == expected
    # Slot 1 was repaired, so every planned chunk is still covered.
    chunks = {
        ref.chunk_id
        for question in stored
        for ref in question.source_refs
        if ref.chunk_id
    }
    assert chunks == {f"chunk-{index}" for index in range(12)}


def test_one_failed_batch_keeps_the_rest_of_the_exam():
    llm = ExamLLM()
    # The first main batch succeeds; every later main/repair call fails.
    llm.raise_calls = set(range(2, 20))
    client, services = make_client(llm)
    course_id = create_course_with_document(client)

    response = client.post(f"/api/courses/{course_id}/exams", json={})

    assert response.status_code == 201
    coverage = response.json()["data"]["coverage"]
    assert coverage["questions_planned"] == 12
    assert coverage["questions_total"] == 10
    assert coverage["chunks_used"] == 10
    assert coverage["failed_batches"] >= 1
    assert len(services.questions.list(course_id)) == 10


def test_failed_exam_keeps_questions_generated_before_the_error():
    llm = ExamLLM()
    # First batch returns only 5 of the 10 planned questions, then every later
    # call fails. The exam is still too short, but those 5 must not be lost.
    llm.return_counts = {1: 5}
    llm.raise_calls = set(range(2, 20))
    client, services = make_client(llm)
    course_id = create_course_with_document(client)

    response = client.post(f"/api/courses/{course_id}/exams", json={})

    assert response.status_code == 502
    error = response.json()["error"]
    assert error["code"] == "EXAM_GENERATION_FAILED"
    assert error["details"]["stored"] == 5
    assert error["details"]["minimum"] == 10
    assert len(services.questions.list(course_id)) == 5


class SlowExamLLM(ExamLLM):
    def __init__(self):
        super().__init__()
        self.active = 0
        self.max_active = 0

    async def generate(self, payload):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.02)
            return await super().generate(payload)
        finally:
            self.active -= 1


def test_concurrent_exam_requests_are_serialized_per_course():
    import httpx

    llm = SlowExamLLM()
    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
        parse_document=fake_parse_document,
        index_document=fake_index_document,
        retriever=BoomRetriever(CHUNKS),
        llm_client=llm,
    )
    app = create_app(services)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            created = await client.post(
                "/api/courses", json={"name": "Cấu trúc dữ liệu", "description": ""}
            )
            course_id = created.json()["data"]["id"]
            uploaded = await client.post(
                f"/api/courses/{course_id}/documents",
                files={"file": ("lesson.txt", b"noi dung", "text/plain")},
            )
            assert uploaded.status_code == 201
            return await asyncio.gather(
                client.post(f"/api/courses/{course_id}/exams", json={}),
                client.post(f"/api/courses/{course_id}/exams", json={}),
            )

    responses = asyncio.run(scenario())
    assert [response.status_code for response in responses] == [201, 201]
    assert llm.max_active == 1
    second_coverage = responses[1].json()["data"]["coverage"]
    assert second_coverage["questions_reused"] == 12
