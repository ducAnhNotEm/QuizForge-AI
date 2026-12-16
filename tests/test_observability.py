"""Request ID, structured logging, and redaction behavior through HTTP."""

import logging
import re

from fastapi.testclient import TestClient

from backend.app import AppServices, create_app
from backend.catalog import CourseCatalog
from backend.question_bank import InMemoryQuestionBank


def make_client(retriever=None):
    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
        retriever=retriever,
    )
    return TestClient(create_app(services), raise_server_exceptions=False)


def test_request_id_is_echoed_and_logged_without_query_secrets(caplog):
    client = make_client()

    with caplog.at_level(logging.INFO, logger="backend.app"):
        response = client.get(
            "/api/health?token=SUPERSECRET",
            headers={"X-Request-ID": "req-12345678"},
        )

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-12345678"
    entries = [
        record.getMessage()
        for record in caplog.records
        if "http_request" in record.getMessage()
    ]
    assert len(entries) == 1
    assert "req-12345678" in entries[0]
    assert '"status": 200' in entries[0]
    assert "SUPERSECRET" not in entries[0]
    assert "token=" not in entries[0]


def test_unsafe_request_id_is_replaced_with_generated_id(caplog):
    client = make_client()

    with caplog.at_level(logging.INFO, logger="backend.app"):
        response = client.get(
            "/api/health",
            headers={"X-Request-ID": "bad value!\nsecond-line"},
        )

    request_id = response.headers["X-Request-ID"]
    assert request_id != "bad value!\nsecond-line"
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    assert all("second-line" not in record.getMessage() for record in caplog.records)


def test_unexpected_error_returns_request_id_and_redacts_logs(
    monkeypatch, caplog
):
    secret = "sk-supersecret-1234567890"

    class ExplodingRetriever:
        def retrieve(self, **kwargs):
            raise RuntimeError(
                f"provider failed Authorization: Bearer {secret} "
                f"at https://example.invalid?key={secret}"
            )

    monkeypatch.setenv("OPENAI_API_KEY", secret)
    client = make_client(ExplodingRetriever())
    course = client.post(
        "/api/courses", json={"name": "Môn lỗi", "description": ""}
    ).json()["data"]

    with caplog.at_level(logging.INFO, logger="backend.app"):
        response = client.get(
            f"/api/courses/{course['id']}/search", params={"q": "hello"}
        )

    assert response.status_code == 500
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "INTERNAL_ERROR"
    request_id = body["error"]["details"]["request_id"]
    assert request_id
    assert response.headers["X-Request-ID"] == request_id
    assert secret not in response.text
    assert "boom" not in body["error"]["message"]

    log_text = "\n".join(record.getMessage() for record in caplog.records)
    assert request_id in log_text
    assert "unhandled_error" in log_text
    assert secret not in log_text
    assert "[REDACTED]" in log_text


def test_client_error_envelopes_include_request_id():
    client = make_client()

    response = client.get("/api/courses/course_missing/documents")

    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "COURSE_NOT_FOUND"
    assert body["error"]["details"]["request_id"] == response.headers[
        "X-Request-ID"
    ]
