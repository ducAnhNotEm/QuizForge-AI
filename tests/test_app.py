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
    TargetMCQuestion,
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


class FakeVectorStore:
    def __init__(self):
        self.deleted = []

    def delete_document(self, *, course_id, doc_id):
        self.deleted.append((course_id, doc_id))


class FakeRetriever:
    def __init__(self, chunks, fallback_chunks=None, vector_store=None):
        self.chunks = chunks
        self.fallback_chunks = chunks if fallback_chunks is None else fallback_chunks
        self.calls = []
        self.fallback_calls = []
        self.vector_store = (
            vector_store if vector_store is not None else FakeVectorStore()
        )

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


INDEXED_TEXT = (
    "Cây nhị phân tìm kiếm là một cấu trúc dữ liệu quan trọng. "
    "Cây nhị phân tìm kiếm cho phép tìm kiếm nhanh. "
    "Sắp xếp nhanh chia mảng thành hai phần. "
    "Sắp xếp nhanh có độ phức tạp trung bình thấp."
)


def fake_index_document(document, *, doc_id, course_id, **kwargs):
    return [
        DocumentChunk(
            chunk_id=f"{doc_id}-0",
            doc_id=doc_id,
            course_id=course_id,
            file_name=document.file_name,
            page=None,
            content=INDEXED_TEXT,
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


def test_upload_strips_directory_components_from_file_name():
    client, _ = make_client()
    course_id = create_course(client)

    response = upload(client, course_id, name="../../etc/lesson.txt")

    assert response.status_code == 201
    body = response.json()["data"]
    assert body["file_name"] == "lesson.txt"
    assert "/" not in body["file_name"]
    assert ".." not in body["file_name"]


# --------------------------------------------------------------------------- #
# Concepts
# --------------------------------------------------------------------------- #


def test_upload_auto_extracts_concepts():
    client, _ = make_client()
    course_id = create_course(client)

    assert upload(client, course_id).status_code == 201

    body = client.get(f"/api/courses/{course_id}/concepts").json()
    assert body["success"] is True
    names = [item["name"] for item in body["data"]]
    assert "Cây nhị phân tìm kiếm" in names
    assert "Sắp xếp nhanh" in names
    assert all(item["course_id"] == course_id for item in body["data"])


def test_generate_tags_questions_with_course_concepts():
    client, _ = make_client()
    course_id = create_course(client)
    upload(client, course_id)
    concept_ids = {
        item["concept_id"]
        for item in client.get(f"/api/courses/{course_id}/concepts").json()["data"]
    }

    response = client.post(
        f"/api/courses/{course_id}/questions/generate", json={"count": 1}
    )

    assert response.status_code == 200
    question = response.json()["data"]["questions"][0]
    assert question["concept_ids"]
    assert set(question["concept_ids"]) <= concept_ids


def test_generate_rejects_unknown_concept_ids():
    client, _ = make_client()
    course_id = create_course(client)

    response = client.post(
        f"/api/courses/{course_id}/questions/generate",
        json={"concept_ids": ["concept_missing"]},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNKNOWN_CONCEPT"
    assert response.json()["error"]["details"]["concept_ids"] == ["concept_missing"]


def test_generate_accepts_an_explicit_concept_id():
    client, _ = make_client()
    course_id = create_course(client)
    upload(client, course_id)
    records = client.get(f"/api/courses/{course_id}/concepts").json()["data"]
    sorting = next(item for item in records if item["name"] == "Sắp xếp nhanh")

    response = client.post(
        f"/api/courses/{course_id}/questions/generate",
        json={"concept_ids": [sorting["concept_id"]]},
    )

    assert response.status_code == 200
    question = response.json()["data"]["questions"][0]
    assert sorting["concept_id"] in question["concept_ids"]


def test_update_concept_endpoint_and_error_codes():
    client, _ = make_client()
    course_id = create_course(client)
    upload(client, course_id)
    first, second = client.get(f"/api/courses/{course_id}/concepts").json()["data"][:2]

    renamed = client.patch(
        f"/api/concepts/{first['concept_id']}",
        json={"name": "Cây tìm kiếm nhị phân", "aliases": ["BST"]},
    )
    assert renamed.status_code == 200
    assert renamed.json()["data"]["name"] == "Cây tìm kiếm nhị phân"
    assert renamed.json()["data"]["aliases"] == ["BST"]
    assert renamed.json()["data"]["concept_id"] == first["concept_id"]

    conflict = client.patch(
        f"/api/concepts/{second['concept_id']}",
        json={"name": "Cây tìm kiếm nhị phân"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "CONCEPT_CONFLICT"

    missing = client.patch(
        "/api/concepts/concept_missing", json={"name": "Khái niệm mới"}
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "CONCEPT_NOT_FOUND"


def test_extract_endpoint_requires_a_listable_vector_store():
    client, _ = make_client()
    course_id = create_course(client)
    upload(client, course_id)

    response = client.post(f"/api/courses/{course_id}/concepts/extract")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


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


# --------------------------------------------------------------------------- #
# Document deletion
# --------------------------------------------------------------------------- #


def test_delete_document_removes_vectors_record_and_concepts():
    client, services = make_client()
    course_id = create_course(client)
    uploaded = upload(client, course_id).json()["data"]
    assert client.get(f"/api/courses/{course_id}/concepts").json()["data"]

    response = client.delete(
        f"/api/courses/{course_id}/documents/{uploaded['doc_id']}"
    )
    body = response.json()

    assert response.status_code == 200
    assert body["data"]["vectors_deleted"] is True
    assert services.retriever.vector_store.deleted == [
        (course_id, uploaded["doc_id"])
    ]
    assert client.get(f"/api/courses/{course_id}/documents").json()["data"] == []
    assert client.get(f"/api/courses/{course_id}/concepts").json()["data"] == []
    # The hash is released, so the same content can be indexed again.
    assert upload(client, course_id).status_code == 201


def test_delete_document_removes_questions_grounded_in_it():
    client, services = make_client()
    course_id = create_course(client)
    uploaded = upload(client, course_id).json()["data"]
    chunk = RetrievedChunk(
        chunk_id=f"{uploaded['doc_id']}-0",
        doc_id=uploaded["doc_id"],
        course_id=course_id,
        file_name=uploaded["file_name"],
        page=None,
        chunk_index=0,
        content="Tìm kiếm nhị phân chỉ áp dụng cho mảng đã được sắp xếp trước khi tìm.",
        distance=0.1,
        score=0.9,
    )
    services.retriever.chunks = [chunk]
    services.retriever.fallback_chunks = [chunk]

    question = client.post(
        f"/api/courses/{course_id}/questions/generate", json={}
    ).json()["data"]["questions"][0]
    assert question["source_refs"][0]["doc_id"] == uploaded["doc_id"]
    client.patch(
        f"/api/questions/{question['id']}/review", json={"status": "accepted"}
    )
    assert len(services.questions.list(course_id)) == 1

    response = client.delete(
        f"/api/courses/{course_id}/documents/{uploaded['doc_id']}"
    )
    body = response.json()

    assert response.status_code == 200
    assert body["data"]["questions_deleted"] == 1
    assert services.questions.list(course_id) == []
    assert client.get(f"/api/courses/{course_id}/questions").json()["data"] == []


def test_delete_document_rejects_unknown_or_wrong_course():
    client, _ = make_client()
    first = create_course(client, "Mon A")
    second = create_course(client, "Mon B")
    uploaded = upload(client, first).json()["data"]

    missing = client.delete(f"/api/courses/{first}/documents/doc_missing")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"

    wrong_course = client.delete(
        f"/api/courses/{second}/documents/{uploaded['doc_id']}"
    )
    assert wrong_course.status_code == 404

    unknown_course = client.delete("/api/courses/course_missing/documents/x")
    assert unknown_course.status_code == 404
    assert unknown_course.json()["error"]["code"] == "COURSE_NOT_FOUND"


# --------------------------------------------------------------------------- #
# Draft question editing
# --------------------------------------------------------------------------- #


def generate_one(client, course_id):
    response = client.post(
        f"/api/courses/{course_id}/questions/generate", json={"count": 1}
    )
    assert response.status_code == 200
    return response.json()["data"]["questions"][0]


def test_edit_draft_question_updates_content_but_not_identity():
    client, services = make_client()
    course_id = create_course(client)
    question = generate_one(client, course_id)

    response = client.patch(
        f"/api/questions/{question['id']}",
        json={
            "question": "Dieu kien bat buoc cua tim kiem nhi phan la gi?",
            "options": [
                "Mang da duoc sap xep",
                "Mang rong",
                "Mang chi chua so duong",
                "Mang co dung hai phan tu",
            ],
            "correct_option_id": "B",
            "explanation": "Chi mang da sap xep moi loai duoc nua khoang tim kiem.",
            "difficulty": "hard",
            "bloom_level": "apply",
            "evidence_quote": "mang da duoc sap xep",
        },
    )
    data = response.json()["data"]

    assert response.status_code == 200
    assert data["id"] == question["id"]
    assert data["course_id"] == course_id
    assert data["status"] == "draft"
    assert data["question"].startswith("Dieu kien")
    assert [item["text"] for item in data["options"]][:2] == [
        "Mang da duoc sap xep",
        "Mang rong",
    ]
    assert data["correct_option_id"] == "B"
    assert data["difficulty"] == "hard"
    assert data["bloom_level"] == "apply"
    assert services.questions.get(question["id"]).correct_option_id == "B"


def test_edit_accepted_question_is_rejected():
    client, _ = make_client()
    course_id = create_course(client)
    question = generate_one(client, course_id)
    client.patch(
        f"/api/questions/{question['id']}/review", json={"status": "accepted"}
    )

    response = client.patch(
        f"/api/questions/{question['id']}", json={"question": "Doi cau da duyet?"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "QUESTION_NOT_EDITABLE"


def test_edit_question_rejects_duplicate_stem():
    client, services = make_client()
    course_id = create_course(client)
    first = generate_one(client, course_id)
    services.questions.add(
        TargetMCQuestion(
            id="q_manual",
            course_id=course_id,
            question="Mot cau hoi khac hoan toan ve sap xep?",
            options=[
                {"id": "A", "text": "Dap an A"},
                {"id": "B", "text": "Dap an B"},
                {"id": "C", "text": "Dap an C"},
                {"id": "D", "text": "Dap an D"},
            ],
            correct_option_id="A",
            explanation="Giai thich khac du dai de hop le.",
        )
    )

    response = client.patch(
        "/api/questions/q_manual", json={"question": first["question"]}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DUPLICATE_QUESTION"


def test_edit_question_validates_payload_and_missing_id():
    client, _ = make_client()
    course_id = create_course(client)
    question = generate_one(client, course_id)

    invalid = client.patch(
        f"/api/questions/{question['id']}", json={"options": ["Mot", "Hai"]}
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

    missing = client.patch(
        "/api/questions/q_missing", json={"question": "Cau hoi moi du dai?"}
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "QUESTION_NOT_FOUND"


# --------------------------------------------------------------------------- #
# SQLite persistence through the HTTP layer
# --------------------------------------------------------------------------- #


def make_sqlite_client(path):
    from backend.learning import LearningService
    from backend.storage import (
        SqliteConceptCatalog,
        SqliteCourseCatalog,
        SqliteDatabase,
        SqliteProfileStore,
        SqliteQuestionBank,
        SqliteSessionStore,
    )

    database = SqliteDatabase(path)
    services = AppServices(
        courses=SqliteCourseCatalog(database),
        questions=SqliteQuestionBank(database),
        concepts=SqliteConceptCatalog(database),
        learning=LearningService(
            profile_store=SqliteProfileStore(database),
            session_store=SqliteSessionStore(database),
        ),
        parse_document=fake_parse_document,
        index_document=fake_index_document,
        retriever=FakeRetriever([make_chunk()]),
        llm_client=FakeLLM(llm_output(question_payload())),
        max_upload_bytes=1024,
        storage_backend=f"sqlite:{database.path}",
    )
    return TestClient(create_app(services)), services, database


def test_courses_documents_questions_and_concepts_survive_a_restart(tmp_path):
    path = tmp_path / "app.db"
    client, services, database = make_sqlite_client(path)
    course_id = create_course(client)
    document = upload(client, course_id).json()["data"]
    question = generate_one(client, course_id)
    database.close()

    restarted, _, database = make_sqlite_client(path)
    assert restarted.get("/api/courses").json()["data"][0]["id"] == course_id
    assert (
        restarted.get(f"/api/courses/{course_id}/documents").json()["data"][0][
            "doc_id"
        ]
        == document["doc_id"]
    )
    assert (
        restarted.get(f"/api/courses/{course_id}/questions").json()["data"][0]["id"]
        == question["id"]
    )
    assert restarted.get(f"/api/courses/{course_id}/concepts").json()["data"]
    assert restarted.get("/api/health").json()["data"]["storage"].startswith("sqlite:")
    database.close()


def test_diagnostic_session_survives_app_restart(tmp_path):
    path = tmp_path / "app.db"
    client, services, database = make_sqlite_client(path)
    course_id = create_course(client)
    for index in range(4):
        services.questions.add(
            TargetMCQuestion(
                id=f"q_{index}",
                course_id=course_id,
                question=f"Cau hoi so {index} ve noi dung bai hoc?",
                options=[
                    {"id": option, "text": f"Dap an {option} cua cau {index}"}
                    for option in ("A", "B", "C", "D")
                ],
                correct_option_id="A",
                explanation=f"Giai thich dap an dung cho cau so {index}.",
            )
        )
    started = client.post(
        f"/api/courses/{course_id}/diagnostics",
        json={"learner_id": "sv-01", "question_count": 4},
    )
    assert started.status_code == 201
    session = started.json()["data"]
    session_id = session["session_id"]
    served = session["question"]
    database.close()

    restarted, _, database = make_sqlite_client(path)
    loaded = restarted.get(f"/api/diagnostics/{session_id}")
    assert loaded.status_code == 200
    assert loaded.json()["data"]["question"]["id"] == served["id"]
    assert loaded.json()["data"]["progress"]["answered"] == 0

    answered = restarted.post(
        f"/api/diagnostics/{session_id}/answers",
        json={
            "question_id": served["id"],
            "selected_option_id": served["options"][0]["id"],
        },
    )
    assert answered.status_code == 200
    assert answered.json()["data"]["progress"]["answered"] == 1
    database.close()


def test_from_environment_switches_between_memory_and_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("QUIZFORGE_DB_PATH", "memory")
    memory_services = AppServices.from_environment()
    assert memory_services.storage_backend == "memory"

    monkeypatch.setenv("QUIZFORGE_DB_PATH", str(tmp_path / "env.db"))
    sqlite_services = AppServices.from_environment()
    assert sqlite_services.storage_backend.startswith("sqlite:")

    client = TestClient(create_app(sqlite_services))
    course_id = create_course(client)

    reopened = AppServices.from_environment()
    restarted = TestClient(create_app(reopened))
    assert restarted.get("/api/courses").json()["data"][0]["id"] == course_id


def test_retrieval_max_distance_is_configurable(monkeypatch):
    from backend.app import ApiError, _retrieval_max_distance
    from backend.retrieval import DEFAULT_MAX_DISTANCE

    monkeypatch.delenv("QUIZFORGE_RETRIEVAL_MAX_DISTANCE", raising=False)
    assert _retrieval_max_distance() == DEFAULT_MAX_DISTANCE

    monkeypatch.setenv("QUIZFORGE_RETRIEVAL_MAX_DISTANCE", "0.7")
    assert _retrieval_max_distance() == 0.7

    monkeypatch.setenv("QUIZFORGE_RETRIEVAL_MAX_DISTANCE", "not-a-number")
    with pytest.raises(ApiError):
        _retrieval_max_distance()

    monkeypatch.setenv("QUIZFORGE_RETRIEVAL_MAX_DISTANCE", "-1")
    with pytest.raises(ApiError):
        _retrieval_max_distance()


def test_session_ttl_env_is_validated(monkeypatch):
    from backend.app import DEFAULT_SESSION_TTL_DAYS, _session_ttl_days

    monkeypatch.delenv("QUIZFORGE_SESSION_TTL_DAYS", raising=False)
    assert _session_ttl_days() == DEFAULT_SESSION_TTL_DAYS

    monkeypatch.setenv("QUIZFORGE_SESSION_TTL_DAYS", "3.5")
    assert _session_ttl_days() == 3.5

    monkeypatch.setenv("QUIZFORGE_SESSION_TTL_DAYS", "not-a-number")
    assert _session_ttl_days() == DEFAULT_SESSION_TTL_DAYS

    monkeypatch.setenv("QUIZFORGE_SESSION_TTL_DAYS", "-2")
    assert _session_ttl_days() == DEFAULT_SESSION_TTL_DAYS


def test_unexpected_error_returns_json_envelope():
    class ExplodingRetriever(FakeRetriever):
        def retrieve(self, **kwargs):
            raise RuntimeError("boom")

    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
        retriever=ExplodingRetriever([make_chunk()]),
        llm_client=FakeLLM(llm_output(question_payload())),
    )
    client = TestClient(create_app(services), raise_server_exceptions=False)
    course_id = create_course(client)

    response = client.get(
        f"/api/courses/{course_id}/search", params={"q": "tìm kiếm"}
    )

    assert response.status_code == 500
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INTERNAL_ERROR"
    assert body["error"]["message"]


def test_resource_lock_is_scoped_per_course_and_bucket():
    import asyncio

    from fastapi import FastAPI

    from backend.app import _resource_lock

    app = FastAPI()

    async def scenario():
        first = _resource_lock(app, "upload_locks", "course-a")
        same = _resource_lock(app, "upload_locks", "course-a")
        other_course = _resource_lock(app, "upload_locks", "course-b")
        other_bucket = _resource_lock(app, "exam_locks", "course-a")
        assert first is same
        assert first is not other_course
        assert first is not other_bucket

    asyncio.run(scenario())


def test_concurrent_duplicate_uploads_are_serialized_and_one_is_rejected():
    import asyncio
    import threading
    import time

    import httpx

    active = 0
    max_active = 0
    counter_lock = threading.Lock()

    def slow_parse(path):
        nonlocal active, max_active
        with counter_lock:
            active += 1
            max_active = max(max_active, active)
        try:
            time.sleep(0.05)
            return fake_parse_document(path)
        finally:
            with counter_lock:
                active -= 1

    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
        parse_document=slow_parse,
        index_document=fake_index_document,
        retriever=FakeRetriever([make_chunk()]),
        llm_client=FakeLLM(llm_output(question_payload())),
        max_upload_bytes=1024,
    )
    app = create_app(services)

    async def scenario():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as async_client:
            created = await async_client.post(
                "/api/courses", json={"name": "Môn đồng thời", "description": ""}
            )
            course_id = created.json()["data"]["id"]
            return await asyncio.gather(
                async_client.post(
                    f"/api/courses/{course_id}/documents",
                    files={"file": ("first.txt", b"same-content", "text/plain")},
                ),
                async_client.post(
                    f"/api/courses/{course_id}/documents",
                    files={"file": ("second.txt", b"same-content", "text/plain")},
                ),
            )

    responses = asyncio.run(scenario())
    assert sorted(response.status_code for response in responses) == [201, 409]
    rejected = next(response for response in responses if response.status_code == 409)
    assert rejected.json()["error"]["code"] == "DUPLICATE_DOCUMENT"
    assert max_active == 1


def test_exam_question_cap_is_shared_between_blueprint_and_learning():
    from backend import exam_plan, learning

    assert learning.MAX_EXAM_QUESTIONS == exam_plan.MAX_EXAM_QUESTIONS
