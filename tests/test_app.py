"""End-to-end tests for the FastAPI integration layer (no network, no Chroma)."""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from backend.app import AppServices, create_app
from backend.catalog import CourseCatalog
from backend.llm_client import LLMResponse
from backend.question_bank import InMemoryQuestionBank
from backend.schemas import (
    DocumentChunk,
    ParsedDocument,
    ParsedPage,
    RetrievalResult,
    RetrievedChunk,
)

EVIDENCE = "mảng đã được sắp xếp"


class FakeLLM:
    def __init__(self, content):
        self.content = content
        self.payload = None

    async def generate(self, payload):
        self.payload = payload
        return LLMResponse(
            content=self.content,
            provider="fake",
            model="fake-model",
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )


class FakeRetriever:
    def __init__(self, chunks, fallback_chunks=None):
        self.chunks = chunks
        self.fallback_chunks = chunks if fallback_chunks is None else fallback_chunks
        self.calls = []
        self.fallback_calls = []

    def retrieve(self, *, query, course_id, top_k=5, neighbor_window=0, **kwargs):
        self.calls.append(
            {
                "query": query,
                "course_id": course_id,
                "top_k": top_k,
                "neighbor_window": neighbor_window,
                "keyword_weight": kwargs.get("keyword_weight"),
            }
        )
        return RetrievalResult.from_chunks(
            course_id=course_id, query=query, chunks=list(self.chunks)
        )

    def retrieve_fallback(self, *, course_id, top_k=5):
        self.fallback_calls.append({"course_id": course_id, "top_k": top_k})
        return RetrievalResult.from_chunks(
            course_id=course_id, query="", chunks=list(self.fallback_chunks)
        )


def make_chunk(course_id="course-1"):
    return RetrievedChunk(
        chunk_id="chunk-1",
        doc_id="doc-1",
        course_id=course_id,
        file_name="lesson.txt",
        page=None,
        chunk_index=0,
        content="Tìm kiếm nhị phân chỉ áp dụng cho mảng đã được sắp xếp trước khi tìm.",
        distance=0.1,
        score=0.9,
    )


def question_payload(**overrides):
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
            {"option_id": "C", "rationale": "Phần tử trùng lặp không phá vỡ điều kiện."},
            {"option_id": "D", "rationale": "Mảng liên kết không hỗ trợ truy cập ngẫu nhiên."},
        ],
        "source_ids": ["S1"],
        "evidence_quote": EVIDENCE,
    }
    data.update(overrides)
    return data


def llm_output(*questions):
    return json.dumps(
        {"questions": list(questions), "refusal_reason": ""}, ensure_ascii=False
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
            content="Nội dung tài liệu đủ dài để lập chỉ mục.",
            chunk_index=0,
        )
    ]


def make_client(*, llm_content=None, chunks=None, fallback_chunks=None, max_upload_bytes=1024):
    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
        parse_document=fake_parse_document,
        index_document=fake_index_document,
        retriever=FakeRetriever(
            chunks if chunks is not None else [make_chunk()],
            fallback_chunks=fallback_chunks,
        ),
        llm_client=FakeLLM(llm_content or llm_output(question_payload())),
        max_upload_bytes=max_upload_bytes,
    )
    return TestClient(create_app(services)), services


def create_course(client, name="Cấu trúc dữ liệu"):
    response = client.post(
        "/api/courses", json={"name": name, "description": "Môn mẫu"}
    )
    assert response.status_code == 201
    return response.json()["data"]["id"]


def upload(client, course_id, content=b"noi dung bai giang", name="lesson.txt"):
    return client.post(
        f"/api/courses/{course_id}/documents",
        files={"file": (name, content, "text/plain")},
    )


# --------------------------------------------------------------------------- #
# Health and courses
# --------------------------------------------------------------------------- #


def test_health_returns_prompt_version():
    client, _ = make_client()
    response = client.get("/api/health")
    body = response.json()

    assert response.status_code == 200
    assert body["success"] is True
    assert body["data"]["status"] == "ok"
    assert body["data"]["prompt_version"].startswith("mcq-")


def test_create_and_list_courses():
    client, _ = make_client()
    course_id = create_course(client)

    body = client.get("/api/courses").json()
    assert body["success"] is True
    assert [course["id"] for course in body["data"]] == [course_id]
    assert body["data"][0]["name"] == "Cấu trúc dữ liệu"


def test_create_course_validation_error_uses_wrapper():
    client, _ = make_client()
    response = client.post("/api/courses", json={})

    assert response.status_code == 422
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"


def test_unknown_course_returns_404():
    client, _ = make_client()
    response = client.get("/api/courses/missing/questions")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "COURSE_NOT_FOUND"


# --------------------------------------------------------------------------- #
# Documents
# --------------------------------------------------------------------------- #


def test_upload_indexes_and_registers_a_document():
    client, services = make_client()
    course_id = create_course(client)

    response = upload(client, course_id)
    body = response.json()

    assert response.status_code == 201
    assert body["data"]["file_name"] == "lesson.txt"
    assert body["data"]["chunk_count"] == 1
    assert body["data"]["page_count"] == 1
    assert services.courses.list_documents(course_id)[0].doc_id == body["data"]["doc_id"]

    listing = client.get(f"/api/courses/{course_id}/documents").json()
    assert len(listing["data"]) == 1


def test_uploading_the_same_file_twice_is_rejected():
    client, _ = make_client()
    course_id = create_course(client)

    assert upload(client, course_id).status_code == 201
    response = upload(client, course_id, name="copy.txt")

    assert response.status_code == 409
    body = response.json()
    assert body["error"]["code"] == "DUPLICATE_DOCUMENT"
    assert body["error"]["details"]["file_name"] == "lesson.txt"


def test_same_content_in_another_course_is_allowed():
    client, _ = make_client()
    first = create_course(client, "Môn A")
    second = create_course(client, "Môn B")

    assert upload(client, first).status_code == 201
    assert upload(client, second).status_code == 201


def test_upload_rejects_unsupported_extension():
    client, _ = make_client()
    course_id = create_course(client)

    response = upload(client, course_id, name="malware.exe")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_upload_rejects_oversized_file():
    client, _ = make_client(max_upload_bytes=4)
    course_id = create_course(client)

    response = upload(client, course_id, content=b"0123456789")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #


def test_search_returns_citations_and_chunks():
    client, services = make_client()
    course_id = create_course(client)

    response = client.get(
        f"/api/courses/{course_id}/search", params={"q": "tìm kiếm nhị phân"}
    )
    body = response.json()

    assert response.status_code == 200
    assert body["data"]["matches"][0]["chunk_id"] == "chunk-1"
    assert body["data"]["chunks"][0]["content"].startswith("Tìm kiếm")
    assert services.retriever.calls[-1]["query"] == "tìm kiếm nhị phân"


def test_search_uses_server_keyword_weight_and_allows_override():
    client, services = make_client()
    course_id = create_course(client)

    client.get(f"/api/courses/{course_id}/search", params={"q": "tìm kiếm"})
    client.get(
        f"/api/courses/{course_id}/search",
        params={"q": "tìm kiếm", "keyword_weight": 0},
    )

    assert services.retriever.calls[0]["keyword_weight"] == pytest.approx(0.25)
    assert services.retriever.calls[1]["keyword_weight"] == 0.0


# --------------------------------------------------------------------------- #
# Generation
# --------------------------------------------------------------------------- #


def test_generate_persists_draft_questions():
    client, services = make_client()
    course_id = create_course(client)

    response = client.post(
        f"/api/courses/{course_id}/questions/generate",
        json={"count": 1, "bloom_level": "understand", "difficulty": "medium"},
    )
    body = response.json()

    assert response.status_code == 200
    assert len(body["data"]["questions"]) == 1
    question = body["data"]["questions"][0]
    assert question["status"] == "draft"
    assert question["course_id"] == course_id
    assert question["source_refs"][0]["chunk_id"] == "chunk-1"
    assert body["data"]["generation"]["provider"] == "fake"
    assert len(services.questions.list(course_id)) == 1


def test_generate_skips_duplicate_stems_on_a_second_run():
    client, _ = make_client()
    course_id = create_course(client)

    first = client.post(f"/api/courses/{course_id}/questions/generate", json={})
    second = client.post(f"/api/courses/{course_id}/questions/generate", json={})

    assert first.status_code == 200
    assert len(first.json()["data"]["questions"]) == 1
    assert second.status_code == 200
    assert second.json()["data"]["questions"] == []
    assert "duplicate" in second.json()["data"]["rejected"][0]["reason"]


def test_generate_without_context_returns_422():
    client, _ = make_client(chunks=[])
    course_id = create_course(client)

    response = client.post(
        f"/api/courses/{course_id}/questions/generate", json={}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NO_CONTEXT"


def test_generate_falls_back_to_course_chunks_when_query_misses():
    # The default query is the course name; it often appears nowhere in the
    # uploaded material. Generation must still use the indexed chunks.
    client, services = make_client(chunks=[], fallback_chunks=[make_chunk()])
    course_id = create_course(client, name="Môn có tên không xuất hiện trong tài liệu")

    response = client.post(
        f"/api/courses/{course_id}/questions/generate", json={}
    )

    assert response.status_code == 200
    assert len(response.json()["data"]["questions"]) == 1
    assert services.retriever.fallback_calls == [
        {"course_id": course_id, "top_k": 5}
    ]


def test_generate_rejects_more_than_the_prompt_limit():
    client, _ = make_client()
    course_id = create_course(client)

    response = client.post(
        f"/api/courses/{course_id}/questions/generate", json={"count": 99}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


# --------------------------------------------------------------------------- #
# Review
# --------------------------------------------------------------------------- #


def test_review_accepts_a_generated_question():
    client, services = make_client()
    course_id = create_course(client)
    question = client.post(
        f"/api/courses/{course_id}/questions/generate", json={}
    ).json()["data"]["questions"][0]

    response = client.patch(
        f"/api/questions/{question['id']}/review", json={"status": "accepted"}
    )
    body = response.json()

    assert response.status_code == 200
    assert body["data"]["status"] == "accepted"
    assert services.questions.get(question["id"]).status.value == "accepted"


def test_review_rejects_unknown_status():
    client, _ = make_client()
    course_id = create_course(client)
    question = client.post(
        f"/api/courses/{course_id}/questions/generate", json={}
    ).json()["data"]["questions"][0]

    response = client.patch(
        f"/api/questions/{question['id']}/review", json={"status": "approved"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_review_missing_question_returns_404():
    client, _ = make_client()
    response = client.patch(
        "/api/questions/q_missing/review", json={"status": "accepted"}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "QUESTION_NOT_FOUND"


def test_list_questions_filters_by_status():
    client, _ = make_client()
    course_id = create_course(client)
    question = client.post(
        f"/api/courses/{course_id}/questions/generate", json={}
    ).json()["data"]["questions"][0]
    client.patch(f"/api/questions/{question['id']}/review", json={"status": "accepted"})

    drafts = client.get(
        f"/api/courses/{course_id}/questions", params={"status": "draft"}
    ).json()
    accepted = client.get(
        f"/api/courses/{course_id}/questions", params={"status": "accepted"}
    ).json()

    assert drafts["data"] == []
    assert [item["id"] for item in accepted["data"]] == [question["id"]]
