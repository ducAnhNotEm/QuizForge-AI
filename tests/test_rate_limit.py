"""In-process rate limiter and endpoint integration tests."""

from backend.app import AppServices, create_app
from backend.catalog import CourseCatalog
from backend.question_bank import InMemoryQuestionBank
from backend.rate_limit import SlidingWindowRateLimiter
from fastapi.testclient import TestClient


def test_sliding_window_blocks_then_resets_with_clock():
    now = [100.0]
    limiter = SlidingWindowRateLimiter(
        limit_per_minute=2, clock=lambda: now[0]
    )

    assert limiter.check("exams", "ip:1").allowed is True
    assert limiter.check("exams", "ip:1").allowed is True
    blocked = limiter.check("exams", "ip:1")
    assert blocked.allowed is False
    assert 0 < blocked.retry_after_seconds <= 60

    assert limiter.check("exams", "ip:2").allowed is True
    now[0] += 60.1
    assert limiter.check("exams", "ip:1").allowed is True


def test_sliding_window_bounds_key_count():
    now = [0.0]
    limiter = SlidingWindowRateLimiter(
        limit_per_minute=5, clock=lambda: now[0], max_keys=2
    )
    for index in range(4):
        limiter.check("exams", f"ip:{index}")
        now[0] += 1

    assert len(limiter._events) <= 2


def test_rate_limit_is_configurable(monkeypatch):
    from backend.app import DEFAULT_RATE_LIMIT_PER_MINUTE, _rate_limit_per_minute

    monkeypatch.delenv("QUIZFORGE_RATE_LIMIT_PER_MINUTE", raising=False)
    assert _rate_limit_per_minute() == DEFAULT_RATE_LIMIT_PER_MINUTE

    monkeypatch.setenv("QUIZFORGE_RATE_LIMIT_PER_MINUTE", "12")
    assert _rate_limit_per_minute() == 12

    monkeypatch.setenv("QUIZFORGE_RATE_LIMIT_PER_MINUTE", "0")
    assert _rate_limit_per_minute() == 0

    monkeypatch.setenv("QUIZFORGE_RATE_LIMIT_PER_MINUTE", "not-a-number")
    assert _rate_limit_per_minute() == DEFAULT_RATE_LIMIT_PER_MINUTE

    monkeypatch.setenv("QUIZFORGE_RATE_LIMIT_PER_MINUTE", "-5")
    assert _rate_limit_per_minute() == DEFAULT_RATE_LIMIT_PER_MINUTE


def test_exam_endpoint_returns_rate_limited_after_threshold():
    now = [10.0]
    limiter = SlidingWindowRateLimiter(
        limit_per_minute=2, clock=lambda: now[0]
    )
    services = AppServices(
        courses=CourseCatalog(),
        questions=InMemoryQuestionBank(),
        rate_limiter=limiter,
    )
    client = TestClient(create_app(services), raise_server_exceptions=False)
    course = client.post(
        "/api/courses", json={"name": "Môn giới hạn", "description": ""}
    ).json()["data"]

    def create_exam(learner_id):
        return client.post(
            f"/api/courses/{course['id']}/exams",
            json={"learner_id": learner_id},
        )

    assert create_exam("sv-01").status_code != 429
    assert create_exam("sv-01").status_code != 429
    blocked = create_exam("sv-01")

    assert blocked.status_code == 429
    body = blocked.json()
    assert body["error"]["code"] == "RATE_LIMITED"
    assert body["error"]["details"]["scope"] == "exams"
    assert body["error"]["details"]["retry_after_seconds"] >= 1
    assert blocked.headers["Retry-After"] == str(
        body["error"]["details"]["retry_after_seconds"]
    )
    # Other learners have their own bucket.
    assert create_exam("sv-02").status_code != 429

    now[0] += 61
    assert create_exam("sv-01").status_code != 429
