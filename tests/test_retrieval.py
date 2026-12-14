"""Unit tests for SV3 course-scoped retrieval and citation packaging."""

from __future__ import annotations

import pytest

from backend.retrieval import CourseRetriever, RetrievalError
from backend.vector_store import ChromaVectorStore


class FakeEmbedder:
    model_name = "test-embedding-v1"

    def __init__(self) -> None:
        self.queries: list[str] = []

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return [0.1, 0.2, 0.3]


class FakeStore:
    embedding_model = "test-embedding-v1"

    def __init__(self, result: dict) -> None:
        self.result = result
        self.calls: list[dict] = []

    def query_chunks(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


def _result(*rows: tuple[str, dict, float]) -> dict:
    return {
        "documents": [[row[0] for row in rows]],
        "metadatas": [[row[1] for row in rows]],
        "distances": [[row[2] for row in rows]],
    }


def _retriever(result: dict) -> tuple[CourseRetriever, FakeEmbedder, FakeStore]:
    embedder = FakeEmbedder()
    store = FakeStore(result)
    return CourseRetriever(embedder=embedder, vector_store=store), embedder, store


def test_retrieval_applies_course_scope_and_builds_citations() -> None:
    retriever, embedder, store = _retriever(
        _result(
            (
                "Binary search has O(log n) complexity.",
                {
                    "course_id": "algorithms",
                    "doc_id": "doc-1",
                    "file_name": "algorithms.pdf",
                    "page": 12,
                },
                0.18,
            ),
            (
                "This row must be rejected defensively.",
                {
                    "course_id": "databases",
                    "doc_id": "doc-2",
                    "file_name": "databases.pdf",
                    "page": 4,
                },
                0.10,
            ),
        )
    )

    result = retriever.retrieve(
        query="What is binary search complexity?",
        course_id="algorithms",
        top_k=3,
        max_distance=0.45,
    )

    assert embedder.queries == ["What is binary search complexity?"]
    assert len(store.calls) == 1
    assert store.calls[0]["course_id"] == "algorithms"
    assert store.calls[0]["top_k"] == 3
    assert store.calls[0]["query_embedding"] == [0.1, 0.2, 0.3]
    assert len(result.matches) == 1
    assert result.matches[0].doc_id == "doc-1"
    assert result.matches[0].file_name == "algorithms.pdf"
    assert result.matches[0].page == 12
    assert result.matches[0].snippet == "Binary search has O(log n) complexity."


def test_retrieval_filters_distance_and_preserves_store_order() -> None:
    retriever, _, _ = _retriever(
        _result(
            (
                "nearest",
                {"course_id": "course-a", "doc_id": "a", "file_name": "a.txt"},
                0.10,
            ),
            (
                "outside threshold",
                {"course_id": "course-a", "doc_id": "b", "file_name": "b.txt"},
                0.51,
            ),
            (
                "second accepted",
                {"course_id": "course-a", "doc_id": "c", "file_name": "c.txt"},
                0.40,
            ),
        )
    )

    result = retriever.retrieve(
        query="query", course_id="course-a", max_distance=0.50
    )

    assert [match.doc_id for match in result.matches] == ["a", "c"]
    assert all(match.page is None for match in result.matches)


def test_retrieval_can_scope_to_a_single_document() -> None:
    retriever, _, store = _retriever(_result())

    retriever.retrieve(
        query="query",
        course_id="course-a",
        doc_id="doc-7",
    )

    assert store.calls[0]["doc_id"] == "doc-7"


def test_retrieval_returns_empty_matches_when_nothing_passes_threshold() -> None:
    retriever, _, _ = _retriever(
        _result(
            (
                "unrelated",
                {"course_id": "course-a", "doc_id": "doc", "file_name": "x.pdf"},
                0.99,
            )
        )
    )

    result = retriever.retrieve(query="query", course_id="course-a")

    assert result.course_id == "course-a"
    assert result.query == "query"
    assert result.matches == []


@pytest.mark.parametrize(
    ("query", "course_id"),
    [("", "course-a"), ("   ", "course-a"), ("query", ""), ("query", "   ")],
)
def test_retrieval_rejects_empty_query_or_course(query: str, course_id: str) -> None:
    retriever, _, _ = _retriever(_result())

    with pytest.raises(ValueError):
        retriever.retrieve(query=query, course_id=course_id)


def test_retrieval_rejects_invalid_parameters() -> None:
    retriever, _, _ = _retriever(_result())

    with pytest.raises(ValueError):
        retriever.retrieve(query="q", course_id="course-a", top_k=0)
    with pytest.raises(ValueError):
        retriever.retrieve(query="q", course_id="course-a", max_distance=-0.1)
    with pytest.raises(ValueError):
        retriever.retrieve(query="q", course_id="course-a", doc_id=" ")


def test_retrieval_requires_same_embedding_model() -> None:
    embedder = FakeEmbedder()
    store = FakeStore(_result())
    store.embedding_model = "different-model"

    with pytest.raises(ValueError, match="same embedding model"):
        CourseRetriever(embedder=embedder, vector_store=store)


def test_retrieval_skips_malformed_rows_without_fabricating_citations() -> None:
    retriever, _, _ = _retriever(
        _result(
            (
                "valid",
                {"course_id": "course-a", "doc_id": "doc", "file_name": "x.txt"},
                0.1,
            ),
            (
                "missing document id",
                {"course_id": "course-a", "file_name": "x.txt"},
                0.1,
            ),
            (
                "bad page",
                {
                    "course_id": "course-a",
                    "doc_id": "doc-2",
                    "file_name": "x.txt",
                    "page": 0,
                },
                0.1,
            ),
        )
    )

    result = retriever.retrieve(query="query", course_id="course-a")

    assert [match.doc_id for match in result.matches] == ["doc"]


def test_retrieve_returns_full_chunks_for_generation() -> None:
    retriever, _, _ = _retriever(
        _result(
            (
                "Binary search has O(log n) complexity.",
                {
                    "course_id": "course-a",
                    "doc_id": "doc-1",
                    "chunk_id": "chunk-7",
                    "chunk_index": 3,
                    "file_name": "algorithms.pdf",
                    "page": 12,
                },
                0.18,
            )
        )
    )

    result = retriever.retrieve(query="q", course_id="course-a")

    assert len(result.chunks) == 1
    chunk = result.chunks[0]
    assert chunk.chunk_id == "chunk-7"
    assert chunk.chunk_index == 3
    assert chunk.content.startswith("Binary search")
    assert chunk.score == pytest.approx(0.82)
    assert result.matches[0].chunk_id == "chunk-7"


def test_retrieve_supports_min_score_and_neighbor_expansion() -> None:
    class NeighborStore(FakeStore):
        def get_neighbors(
            self, *, course_id, doc_id, chunk_index, window=1, include_self=False
        ):
            return [
                RetrievedChunk(
                    chunk_id=f"{doc_id}-{chunk_index + 1}",
                    doc_id=doc_id,
                    course_id=course_id,
                    file_name="algorithms.pdf",
                    page=None,
                    chunk_index=chunk_index + 1,
                    content="Neighbour context.",
                )
            ]

    store = NeighborStore(
        _result(
            (
                "strong hit",
                {
                    "course_id": "course-a",
                    "doc_id": "doc-1",
                    "chunk_id": "chunk-1",
                    "chunk_index": 0,
                    "file_name": "algorithms.pdf",
                },
                0.10,
            ),
            (
                "weak hit",
                {
                    "course_id": "course-a",
                    "doc_id": "doc-1",
                    "chunk_id": "chunk-2",
                    "chunk_index": 1,
                    "file_name": "algorithms.pdf",
                },
                0.90,
            ),
        )
    )
    retriever = CourseRetriever(embedder=FakeEmbedder(), vector_store=store)

    result = retriever.retrieve(
        query="q", course_id="course-a", min_score=0.5, neighbor_window=1
    )

    assert [chunk.chunk_id for chunk in result.chunks] == ["chunk-1", "doc-1-1"]
    assert result.chunks[1].score is None


def test_retrieve_rejects_invalid_neighbor_window() -> None:
    retriever, _, _ = _retriever(_result())
    with pytest.raises(ValueError):
        retriever.retrieve(query="q", course_id="course-a", neighbor_window=-1)


def test_retrieval_reports_malformed_vector_store_shape() -> None:
    retriever, _, _ = _retriever(
        {
            "documents": [["text"]],
            "metadatas": [[]],
            "distances": [[0.1]],
        }
    )

    with pytest.raises(RetrievalError, match="mismatched"):
        retriever.retrieve(query="query", course_id="course-a")


def test_vector_store_query_delegates_course_filter_and_options() -> None:
    class Collection:
        def __init__(self) -> None:
            self.arguments = None

        def query(self, **kwargs):
            self.arguments = kwargs
            return {"documents": [[]], "metadatas": [[]], "distances": [[]]}

    collection = Collection()
    store = object.__new__(ChromaVectorStore)
    store.collection = collection

    store.query_chunks(
        query_embedding=[0.1, 0.2],
        course_id="course-a",
        top_k=4,
    )
    assert collection.arguments["where"] == {"course_id": "course-a"}
    assert collection.arguments["n_results"] == 4
    assert collection.arguments["include"] == ["documents", "metadatas", "distances"]

    store.query_chunks(
        query_embedding=[0.1, 0.2],
        course_id="course-a",
        doc_id="doc-1",
        top_k=2,
    )
    assert collection.arguments["where"] == {
        "$and": [{"course_id": "course-a"}, {"doc_id": "doc-1"}]
    }


# ==============================================================================
# Tests for retrieve_context (Context expansion & min_score filtering)
# ==============================================================================

from backend.retrieval import retrieve_context
from backend.schemas import RetrievedChunk


def _rc(i, score=None, doc="d1"):
    return RetrievedChunk(
        chunk_id=f"{doc}-{i}",
        doc_id=doc,
        course_id="c",
        file_name="f.pdf",
        page=None,
        chunk_index=i,
        content=f"nội dung đoạn {i}",
        score=score,
        distance=None if score is None else 1 - score,
    )


class ContextStore:
    embedding_model = "m"

    def __init__(self, hits):
        self.hits = hits

    def search(self, **kwargs):
        return list(self.hits)

    def get_neighbors(self, *, course_id, doc_id, chunk_index, window=1, include_self=False):
        return [
            _rc(i, doc=doc_id)
            for i in range(chunk_index - window, chunk_index + window + 1)
            if i >= 0 and i != chunk_index
        ]


def test_retrieve_fallback_samples_evenly_across_course_chunks():
    class StoreWithGetChunks:
        embedding_model = "test-embedding-v1"

        def __init__(self, chunks):
            self.chunks = chunks

        def get_chunks(self, *, course_id):
            assert course_id == "c"
            return list(self.chunks)

    chunks = [_rc(i) for i in range(10)]
    retriever = CourseRetriever(
        embedder=FakeEmbedder(), vector_store=StoreWithGetChunks(chunks)
    )

    result = retriever.retrieve_fallback(course_id="c", top_k=3)

    assert [chunk.chunk_index for chunk in result.chunks] == [0, 3, 6]
    assert all(chunk.score is None for chunk in result.chunks)
    assert len(result.matches) == 3
    assert result.total_chunks == 10


def test_retrieve_fallback_returns_empty_when_store_cannot_list_chunks():
    retriever, _, _ = _retriever(_result())

    result = retriever.retrieve_fallback(course_id="course-a", top_k=5)

    assert result.chunks == []
    assert result.matches == []


def test_min_score_filters_weak_hits():
    class DummyEmbedder:
        model_name = "m"

        def embed_query(self, text):
            return [1.0, 0.0]

    store = ContextStore([_rc(1, 0.9), _rc(5, 0.3)])
    result = retrieve_context(
        query="q",
        course_id="c",
        embedder=DummyEmbedder(),
        vector_store=store,
        min_score=0.5,
    )
    assert [c.chunk_index for c in result.chunks] == [1]
    assert len(result.matches) == 1 and result.matches[0].chunk_id == "d1-1"


def test_neighbors_are_deduped_and_follow_hits_in_reading_order():
    class DummyEmbedder:
        model_name = "m"

        def embed_query(self, text):
            return [1.0, 0.0]

    store = ContextStore([_rc(5, 0.9), _rc(6, 0.8)])
    result = retrieve_context(
        query="q",
        course_id="c",
        embedder=DummyEmbedder(),
        vector_store=store,
        neighbor_window=1,
    )
    assert [c.chunk_index for c in result.chunks] == [5, 6, 4, 7]
    assert [c.score for c in result.chunks][2:] == [None, None]


def test_model_mismatch_and_empty_query():
    class DummyEmbedder:
        model_name = "m"

        def embed_query(self, text):
            return [1.0, 0.0]

    with pytest.raises(ValueError):
        retrieve_context(
            query="q",
            course_id="c",
            embedder=DummyEmbedder(),
            vector_store=type("S", (ContextStore,), {"embedding_model": "z"})([]),
        )
    with pytest.raises(ValueError):
        retrieve_context(
            query="  ",
            course_id="c",
            embedder=DummyEmbedder(),
            vector_store=ContextStore([]),
        )


# ==============================================================================
# Hybrid weighted rerank (ported from Dify's weight rerank, alignment kept)
# ==============================================================================

from backend.retrieval import keyword_overlap_score, weighted_rerank


def test_keyword_overlap_score_matches_whole_terms_case_insensitively():
    assert (
        keyword_overlap_score("Tìm kiếm nhị phân", "Thuật toán TÌM KIẾM nhị phân")
        == 1.0
    )
    assert keyword_overlap_score("tìm kiếm", "sắp xếp nhanh") == 0.0
    assert keyword_overlap_score("   ", "bất kỳ") == 0.0


def test_weighted_rerank_promotes_exact_terms_and_keeps_one_score_per_hit():
    exact = _rc(1, score=0.60, doc="d1").model_copy(
        update={"content": "tìm kiếm nhị phân"}
    )
    strong_but_unrelated = _rc(2, score=0.80, doc="d2").model_copy(
        update={"content": "sắp xếp nhanh"}
    )

    reranked = weighted_rerank(
        [strong_but_unrelated, exact], query="tìm kiếm nhị phân", keyword_weight=0.5
    )

    assert [hit.chunk_id for hit in reranked] == ["d1-1", "d2-2"]
    assert reranked[0].score == pytest.approx(0.8)
    assert reranked[1].score == pytest.approx(0.4)


def test_weighted_rerank_treats_missing_vector_score_as_zero():
    hit = _rc(3, score=None).model_copy(update={"content": "tìm kiếm"})

    [reranked] = weighted_rerank([hit], query="tìm kiếm", keyword_weight=0.25)

    assert reranked.score == pytest.approx(0.25)


def test_weighted_rerank_rejects_invalid_weight():
    with pytest.raises(ValueError):
        weighted_rerank([], query="q", keyword_weight=1.5)


def test_retrieve_with_keyword_weight_can_beat_a_higher_vector_score():
    retriever, _, _ = _retriever(
        _result(
            (
                "tìm kiếm nhị phân trên mảng đã sắp xếp",
                {
                    "course_id": "course-a",
                    "doc_id": "doc-1",
                    "chunk_id": "chunk-1",
                    "chunk_index": 0,
                    "file_name": "algorithms.pdf",
                },
                0.40,  # vector score 0.60
            ),
            (
                "sắp xếp nhanh chia để trị",
                {
                    "course_id": "course-a",
                    "doc_id": "doc-2",
                    "chunk_id": "chunk-2",
                    "chunk_index": 0,
                    "file_name": "algorithms.pdf",
                },
                0.20,  # vector score 0.80
            ),
        )
    )

    result = retriever.retrieve(
        query="tìm kiếm nhị phân", course_id="course-a", keyword_weight=0.5
    )

    assert [chunk.chunk_id for chunk in result.chunks] == ["chunk-1", "chunk-2"]
    assert result.chunks[0].score == pytest.approx(0.8)
    assert result.chunks[1].score == pytest.approx(0.4)


def test_retrieve_rejects_invalid_keyword_weight():
    retriever, _, _ = _retriever(_result())

    with pytest.raises(ValueError):
        retriever.retrieve(query="q", course_id="course-a", keyword_weight=2)


def test_min_score_zero_is_a_real_threshold_not_unset():
    class DummyEmbedder:
        model_name = "m"

        def embed_query(self, text):
            return [1.0, 0.0]

    keep = retrieve_context(
        query="q",
        course_id="c",
        embedder=DummyEmbedder(),
        vector_store=ContextStore([_rc(1, 0.0)]),
        min_score=0.0,
    )
    drop = retrieve_context(
        query="q",
        course_id="c",
        embedder=DummyEmbedder(),
        vector_store=ContextStore([_rc(1, 0.0)]),
        min_score=0.01,
    )

    assert len(keep.chunks) == 1
    assert drop.chunks == []

