"""SQLite repositories: persistence, uniqueness rules and review semantics."""

import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import pytest

from backend.catalog import (
    CourseNotFoundError,
    DocumentNotFoundInCatalogError,
    DuplicateDocumentError,
)
from backend.concepts import ConceptConflictError
from backend.learning import (
    LINEAR_STRATEGY,
    DiagnosticCompletedError,
    DiagnosticNotFoundError,
    LearningService,
)
from backend.question_bank import (
    DuplicateQuestionError,
    QuestionNotEditableError,
    QuestionNotFoundError,
)
from backend.schemas import (
    BloomLevel,
    DocumentChunk,
    QuestionStatus,
    TargetMCQuestion,
)
from backend.storage import (
    SCHEMA_VERSION,
    SqliteConceptCatalog,
    SqliteCourseCatalog,
    SqliteDatabase,
    SqliteProfileStore,
    SqliteQuestionBank,
    SqliteSessionStore,
)

SHA = "ab" * 32


def make_question(question_id, course_id, *, stem=None, correct="A", doc_id="doc-1"):
    stem = stem or f"Câu hỏi {question_id} về cấu trúc dữ liệu?"
    return TargetMCQuestion(
        id=question_id,
        course_id=course_id,
        question=stem,
        options=[
            {"id": "A", "text": f"Phương án A của {question_id}"},
            {"id": "B", "text": f"Phương án B của {question_id}"},
            {"id": "C", "text": f"Phương án C của {question_id}"},
            {"id": "D", "text": f"Phương án D của {question_id}"},
        ],
        correct_option_id=correct,
        explanation=f"Giải thích cho câu {question_id}, đủ dài để hợp lệ.",
        source_refs=[
            {
                "doc_id": doc_id,
                "file_name": "lesson.pdf",
                "snippet": "đoạn trích nguồn",
            }
        ],
        concept_ids=["concept_a"],
    )


def test_courses_and_documents_survive_reopen(tmp_path):
    path = tmp_path / "quizforge.db"

    db = SqliteDatabase(path)
    catalog = SqliteCourseCatalog(db)
    course = catalog.create_course("Cấu trúc dữ liệu", "Môn mẫu")
    document = catalog.register_document(
        course_id=course.id,
        file_name="lesson.pdf",
        sha256=SHA.upper(),
        page_count=3,
        chunk_count=7,
    )
    db.close()

    db = SqliteDatabase(path)
    catalog = SqliteCourseCatalog(db)

    assert [item.id for item in catalog.list_courses()] == [course.id]
    stored = catalog.list_documents(course.id)
    assert [item.doc_id for item in stored] == [document.doc_id]
    assert stored[0].sha256 == SHA
    assert stored[0].page_count == 3
    assert catalog.find_document_by_hash(course.id, SHA) is not None

    with pytest.raises(DuplicateDocumentError):
        catalog.register_document(
            course_id=course.id,
            file_name="copy.pdf",
            sha256=SHA,
            page_count=3,
            chunk_count=7,
        )

    deleted = catalog.delete_document(course.id, document.doc_id)
    assert deleted.doc_id == document.doc_id
    assert catalog.list_documents(course.id) == []
    # The hash is free again, so the same file can be re-uploaded.
    catalog.register_document(
        course_id=course.id,
        file_name="lesson.pdf",
        sha256=SHA,
        page_count=3,
        chunk_count=7,
    )

    with pytest.raises(DocumentNotFoundInCatalogError):
        catalog.delete_document(course.id, "doc_missing")
    with pytest.raises(CourseNotFoundError):
        catalog.list_documents("course_missing")
    db.close()


def test_questions_survive_reopen_with_review_and_edits(tmp_path):
    path = tmp_path / "quizforge.db"
    course_id = "course_1"

    db = SqliteDatabase(path)
    bank = SqliteQuestionBank(db)
    first = make_question("q_1", course_id)
    second = make_question("q_2", course_id)
    bank.add_many([first, second])

    with pytest.raises(DuplicateQuestionError):
        bank.add(make_question("q_3", course_id, stem=first.question))
    with pytest.raises(QuestionNotFoundError):
        bank.get("q_missing")

    bank.review("q_1", "accepted")
    edited = bank.update(
        "q_2",
        {
            "question": "Câu hỏi đã được giảng viên sửa lại cho rõ nghĩa?",
            "options": ["Một", "Hai", "Ba", "Bốn"],
            "correct_option_id": "C",
            "explanation": "Giải thích mới sau khi sửa, vẫn đủ dài.",
        },
    )
    assert edited.correct_option_id == "C"
    db.close()

    db = SqliteDatabase(path)
    bank = SqliteQuestionBank(db)

    assert len(bank) == 2
    assert bank.get("q_1").status == QuestionStatus.ACCEPTED
    stored = bank.get("q_2")
    assert stored.question.startswith("Câu hỏi đã được")
    assert [option.text for option in stored.options] == ["Một", "Hai", "Ba", "Bốn"]
    assert stored.correct_option_id == "C"
    assert bank.get("q_2").status == QuestionStatus.DRAFT

    with pytest.raises(QuestionNotEditableError):
        bank.update("q_1", {"question": "Đổi câu đã duyệt?"})
    with pytest.raises(DuplicateQuestionError):
        bank.update("q_2", {"question": first.question})

    assert bank.stems(course_id) == [first.question, stored.question]
    db.close()


def test_sqlite_question_bank_forgets_questions_of_a_deleted_document(tmp_path):
    path = tmp_path / "quizforge.db"
    db = SqliteDatabase(path)
    bank = SqliteQuestionBank(db)
    bank.add(make_question("q_1", "course_1"))
    bank.add(
        make_question(
            "q_2",
            "course_1",
            stem="Câu hỏi khác đủ dài để hợp lệ?",
            doc_id="doc-2",
        )
    )
    bank.add(
        make_question(
            "q_3",
            "course_2",
            stem="Câu hỏi của môn khác đủ dài?",
        )
    )

    removed = bank.delete_document("course_1", "doc-1")

    assert removed == 1
    assert [q.id for q in bank.list("course_1")] == ["q_2"]
    assert [q.id for q in bank.list("course_2")] == ["q_3"]
    with pytest.raises(QuestionNotFoundError):
        bank.get("q_1")
    db.close()

    # Deletion is persisted, not just applied to the in-process cache.
    db = SqliteDatabase(path)
    bank = SqliteQuestionBank(db)
    assert [q.id for q in bank.list("course_1")] == ["q_2"]
    assert len(bank) == 2
    db.close()


def test_sqlite_add_many_is_atomic_even_for_in_batch_duplicates(tmp_path):
    db = SqliteDatabase(tmp_path / "quizforge.db")
    bank = SqliteQuestionBank(db)

    with pytest.raises(DuplicateQuestionError):
        bank.add_many(
            [
                make_question("q_1", "course_1"),
                make_question("q_1", "course_1", stem="Câu khác đủ dài để hợp lệ?"),
            ]
        )
    with pytest.raises(DuplicateQuestionError):
        bank.add_many(
            [
                make_question("q_1", "course_1"),
                make_question("q_2", "course_1", stem="Câu hỏi q_1 về cấu trúc dữ liệu?"),
            ]
        )

    assert len(bank) == 0
    db.close()


def test_concepts_survive_reopen_and_forget_deleted_documents(tmp_path):
    path = tmp_path / "quizforge.db"
    course_id = "course_1"

    db = SqliteDatabase(path)
    catalog = SqliteConceptCatalog(db)
    chunks = [
        DocumentChunk(
            chunk_id="chunk-1",
            doc_id="doc-1",
            course_id=course_id,
            file_name="lesson.txt",
            page=None,
            content=(
                ("Cây nhị phân tìm kiếm cho phép tìm nhanh. " * 3)
                + ("Sắp xếp nhanh chia mảng thành hai phần. " * 3)
            ),
            chunk_index=0,
        )
    ]
    concepts = catalog.add_extracted(course_id, chunks)
    assert len(concepts) >= 2
    target = next(
        item for item in concepts if "sắp xếp nhanh" in item.name.casefold()
    )
    renamed = catalog.update(
        target.concept_id, name="Sắp xếp nhanh (quicksort)", aliases=["QS"]
    )
    assert renamed.aliases == ("QS",)
    db.close()

    db = SqliteDatabase(path)
    catalog = SqliteConceptCatalog(db)
    assert catalog.count(course_id) >= 2
    assert catalog.get(target.concept_id).name == "Sắp xếp nhanh (quicksort)"

    other = next(
        item for item in catalog.list(course_id) if item.concept_id != target.concept_id
    )
    with pytest.raises(ConceptConflictError):
        catalog.update(other.concept_id, name="Sắp xếp nhanh (quicksort)")

    catalog.remove_document(course_id, "doc-1")
    assert catalog.list(course_id) == []
    db.close()


def test_learner_profile_survives_service_restart(tmp_path):
    path = tmp_path / "quizforge.db"
    course_id = "course_1"
    questions = [make_question(f"q_{index}", course_id) for index in range(4)]

    db = SqliteDatabase(path)
    store = SqliteProfileStore(db)
    service = LearningService(profile_store=store)
    session = service.start_diagnostic(
        course_id=course_id,
        learner_id="sv-01",
        questions=questions,
        question_count=4,
    )

    current = next(item for item in questions if item.id == session.question.id)
    service.answer(
        session_id=session.session_id,
        question_id=current.id,
        selected_option_id=current.correct_option_id,
    )
    db.close()

    db = SqliteDatabase(path)
    restarted = LearningService(profile_store=SqliteProfileStore(db))
    profile = restarted.profile(
        course_id=course_id, learner_id="sv-01", questions=questions
    )

    assert profile.assessed is True
    assert profile.answered == 1
    assert profile.topics[0].attempts == 1
    assert profile.topics[0].correct == 1
    assert profile.updated_at is not None
    db.close()


def test_learner_profile_persists_the_unlocked_bloom_level(tmp_path):
    path = tmp_path / "quizforge.db"
    course_id = "course_1"
    questions = [
        make_question(f"q_{index}", course_id).model_copy(
            update={"bloom_level": BloomLevel.APPLY}
        )
        for index in range(4)
    ]

    db = SqliteDatabase(path)
    service = LearningService(profile_store=SqliteProfileStore(db))
    session = service.start_diagnostic(
        course_id=course_id,
        learner_id="sv-01",
        questions=questions,
        question_count=4,
        strategy=LINEAR_STRATEGY,
        question_ids=[question.id for question in questions],
    )
    while session.status == "in_progress":
        session = service.answer(
            session_id=session.session_id,
            question_id=session.question.id,
            selected_option_id=session.question.options[0].id,
        )

    assert session.result is not None
    assert session.result.bloom_gate.unlocked_level == BloomLevel.ANALYZE
    db.close()

    db = SqliteDatabase(path)
    restarted = LearningService(profile_store=SqliteProfileStore(db))
    profile = restarted.profile(
        course_id=course_id, learner_id="sv-01", questions=questions
    )

    assert profile.bloom_gate.unlocked_level == BloomLevel.ANALYZE
    assert profile.bloom_gate.next_level == BloomLevel.EVALUATE
    db.close()


def test_database_backs_up_old_schema_and_records_version(tmp_path):
    path = tmp_path / "quizforge.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE courses (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, "
        "payload TEXT NOT NULL);"
        "INSERT INTO courses VALUES ('c1', '2025-01-01T00:00:00+00:00', '{}');"
    )
    old.commit()
    old.close()

    db = SqliteDatabase(path)
    try:
        assert db.schema_version == SCHEMA_VERSION
        backups = list(tmp_path.glob("quizforge.db.bak-*"))
        assert len(backups) == 1
        backup = sqlite3.connect(backups[0])
        try:
            tables = {
                row[0]
                for row in backup.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            assert "courses" in tables
            assert "schema_version" not in tables
        finally:
            backup.close()
    finally:
        db.close()

    reopened = SqliteDatabase(path)
    try:
        assert reopened.schema_version == SCHEMA_VERSION
    finally:
        reopened.close()
    assert len(list(tmp_path.glob("quizforge.db.bak-*"))) == 1


def test_diagnostic_session_survives_restart_and_rejects_replay(tmp_path):
    path = tmp_path / "quizforge.db"
    course_id = "course_1"
    questions = [make_question(f"q_{index}", course_id) for index in range(4)]

    db = SqliteDatabase(path)
    service = LearningService(
        profile_store=SqliteProfileStore(db),
        session_store=SqliteSessionStore(db),
    )
    session = service.start_diagnostic(
        course_id=course_id,
        learner_id="sv-01",
        questions=questions,
        question_count=4,
    )
    first_question = session.question.id
    answered = service.answer(
        session_id=session.session_id,
        question_id=first_question,
        selected_option_id=session.question.options[0].id,
    )
    second_question = answered.question.id
    db.close()

    db = SqliteDatabase(path)
    restarted = LearningService(
        profile_store=SqliteProfileStore(db),
        session_store=SqliteSessionStore(db),
    )
    resumed = restarted.get_session(session.session_id)
    assert resumed.status == "in_progress"
    assert resumed.progress.answered == 1
    assert resumed.question is not None
    assert resumed.question.id == second_question

    while resumed.status == "in_progress":
        resumed = restarted.answer(
            session_id=resumed.session_id,
            question_id=resumed.question.id,
            selected_option_id=resumed.question.options[0].id,
        )
    assert resumed.result is not None
    with pytest.raises(DiagnosticCompletedError):
        restarted.answer(
            session_id=resumed.session_id,
            question_id=second_question,
            selected_option_id="A",
        )
    db.close()


def test_expired_sessions_are_removed_from_store_and_service(tmp_path):
    path = tmp_path / "quizforge.db"
    db = SqliteDatabase(path)
    store = SqliteSessionStore(db)
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    store.save(
        "diag_expired",
        course_id="course_1",
        learner_id="sv-01",
        status="in_progress",
        payload={"session_id": "diag_expired"},
        updated_at=past,
        expires_at=past,
    )
    assert store.load("diag_expired") is None
    assert store.cleanup_expired() == 1

    questions = [make_question(f"q_{index}", "course_1") for index in range(4)]
    service = LearningService(session_store=store, session_ttl_days=0)
    session = service.start_diagnostic(
        course_id="course_1",
        learner_id="sv-01",
        questions=questions,
        question_count=4,
    )
    assert store.load(session.session_id) is None
    assert service.cleanup_expired_sessions() == 1
    with pytest.raises(DiagnosticNotFoundError):
        service.get_session(session.session_id)
    db.close()


def test_failed_session_save_rolls_back_in_memory_answer(tmp_path):
    db = SqliteDatabase(tmp_path / "quizforge.db")
    store = SqliteSessionStore(db)
    service = LearningService(
        profile_store=SqliteProfileStore(db),
        session_store=store,
    )
    questions = [make_question(f"q_{index}", "course_1") for index in range(4)]
    session = service.start_diagnostic(
        course_id="course_1",
        learner_id="sv-01",
        questions=questions,
        question_count=4,
    )
    served_id = session.question.id
    original_save = store.save

    def fail_save(*args, **kwargs):
        raise RuntimeError("disk full")

    store.save = fail_save
    with pytest.raises(RuntimeError, match="disk full"):
        service.answer(
            session_id=session.session_id,
            question_id=served_id,
            selected_option_id=session.question.options[0].id,
        )
    store.save = original_save

    restored = service.get_session(session.session_id)
    assert restored.progress.answered == 0
    assert restored.question is not None
    assert restored.question.id == served_id
    profile = service.profile(
        course_id="course_1", learner_id="sv-01", questions=questions
    )
    assert profile.answered == 0
    db.close()


def test_concurrent_final_answer_is_applied_once(tmp_path):
    db = SqliteDatabase(tmp_path / "quizforge.db")
    service = LearningService(
        profile_store=SqliteProfileStore(db),
        session_store=SqliteSessionStore(db),
    )
    questions = [make_question(f"q_{index}", "course_1") for index in range(4)]
    session = service.start_diagnostic(
        course_id="course_1",
        learner_id="sv-01",
        questions=questions,
        question_count=4,
        strategy=LINEAR_STRATEGY,
        question_ids=[question.id for question in questions],
    )
    while session.progress.answered < 3:
        session = service.answer(
            session_id=session.session_id,
            question_id=session.question.id,
            selected_option_id=session.question.options[0].id,
        )
    final_question = session.question

    barrier = threading.Barrier(2)
    outcomes: list[object] = []

    def submit():
        barrier.wait()
        try:
            outcomes.append(
                service.answer(
                    session_id=session.session_id,
                    question_id=final_question.id,
                    selected_option_id=final_question.options[0].id,
                )
            )
        except Exception as exc:  # noqa: BLE001 - asserted below
            outcomes.append(exc)

    threads = [threading.Thread(target=submit) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    successes = [item for item in outcomes if not isinstance(item, Exception)]
    errors = [item for item in outcomes if isinstance(item, Exception)]
    assert len(successes) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], DiagnosticCompletedError)
    profile = service.profile(
        course_id="course_1", learner_id="sv-01", questions=questions
    )
    assert profile.answered == 4
    db.close()
