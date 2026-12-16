"""Course-scoped semantic retrieval and citation packaging for M2.C.

The retriever deliberately delegates course filtering to the vector store. A
query is never executed against the whole collection and filtered afterwards;
this keeps course isolation enforced at the database boundary as well as in
Python's defensive validation layer.
"""

from __future__ import annotations

import math
import re
from typing import Any, Protocol, Sequence

from backend.schemas import RetrievalResult, RetrievedChunk


DEFAULT_TOP_K = 5
DEFAULT_MAX_DISTANCE = 0.45
# Conservative default: keep the dense vector signal dominant, but let exact
# technical terms break ties and lift hits the embedding model ranked too low.
DEFAULT_KEYWORD_WEIGHT = 0.25

# ``\w`` is Unicode-aware in Python, so Vietnamese letters survive tokenizing.
_KEYWORD_TOKEN = re.compile(r"\w+", re.UNICODE)


def _keyword_tokens(text: str) -> set[str]:
    return {token.casefold() for token in _KEYWORD_TOKEN.findall(text)}


def keyword_overlap_score(query: str, text: str) -> float:
    """Fraction of distinct query terms that also occur in ``text``.

    Deliberately simple and explainable: it rewards exact technical terms
    (for example "nhị phân", "O(log n)") that a dense vector can miss. An
    empty query scores 0.0 instead of dividing by zero.
    """
    query_terms = _keyword_tokens(query)
    if not query_terms:
        return 0.0
    return len(query_terms & _keyword_tokens(text)) / len(query_terms)


def _validate_keyword_weight(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("keyword_weight must be a finite number between 0.0 and 1.0.")
    weight = float(value)
    if not math.isfinite(weight) or not 0.0 <= weight <= 1.0:
        raise ValueError("keyword_weight must be between 0.0 and 1.0.")
    return weight


def weighted_rerank(
    hits: Sequence[RetrievedChunk],
    *,
    query: str,
    keyword_weight: float = DEFAULT_KEYWORD_WEIGHT,
) -> list[RetrievedChunk]:
    """Blend vector relevance with lexical overlap, one score per hit.

    Adopted from Dify's weight rerank with its alignment invariant intact:

    * every hit contributes exactly one blended score, even when its vector
      score is missing (neighbour chunks set ``score=None``);
    * a missing or non-finite vector score counts as 0.0 instead of producing
      NaN or shifting the score onto the next hit;
    * sorting is stable, so equally scored hits keep the vector store order.

    ``distance`` is left untouched because it still describes the original
    vector distance; only ``score`` becomes the hybrid relevance.
    """
    weight = _validate_keyword_weight(keyword_weight)
    reranked: list[RetrievedChunk] = []
    for hit in hits:
        vector_score = 0.0
        if hit.score is not None:
            raw_score = float(hit.score)
            if math.isfinite(raw_score):
                vector_score = min(1.0, max(0.0, raw_score))
        lexical_score = keyword_overlap_score(query, hit.content)
        blended = (1.0 - weight) * vector_score + weight * lexical_score
        reranked.append(hit.model_copy(update={"score": round(blended, 6)}))
    reranked.sort(key=lambda hit: hit.score or 0.0, reverse=True)
    return reranked


class RetrievalError(RuntimeError):
    """Raised when indexed data cannot be converted into a citation safely."""


class QueryEmbedder(Protocol):
    model_name: str

    def embed_query(self, text: str) -> list[float]: ...


class RetrievalStore(Protocol):
    embedding_model: str

    def query_chunks(
        self,
        *,
        query_embedding: Sequence[float],
        course_id: str,
        top_k: int,
        doc_id: str | None = None,
    ) -> dict[str, Any]: ...

    def search(
        self,
        *,
        query_embedding: Sequence[float],
        course_id: str,
        top_k: int,
        doc_id: str | None = None,
    ) -> list[RetrievedChunk]: ...

    def get_neighbors(
        self,
        *,
        course_id: str,
        doc_id: str,
        chunk_index: int,
        window: int = 1,
        include_self: bool = False,
    ) -> list[RetrievedChunk]: ...


def _expand_neighbors(
    *,
    vector_store: RetrievalStore,
    hits: Sequence[RetrievedChunk],
    course_id: str,
    neighbor_window: int,
) -> list[RetrievedChunk]:
    """Append neighbouring chunks after ``hits``, deduplicated, in reading order."""
    chunks: list[RetrievedChunk] = list(hits)
    if neighbor_window <= 0 or not hits:
        return chunks

    seen = {chunk.chunk_id for chunk in chunks}
    extras: list[RetrievedChunk] = []
    for hit in hits:
        for neighbor in vector_store.get_neighbors(
            course_id=course_id,
            doc_id=hit.doc_id,
            chunk_index=hit.chunk_index,
            window=neighbor_window,
        ):
            if neighbor.chunk_id not in seen:
                seen.add(neighbor.chunk_id)
                extras.append(neighbor)
    extras.sort(key=lambda chunk: (chunk.doc_id, chunk.chunk_index))
    chunks.extend(extras)
    return chunks


class CourseRetriever:
    """Retrieve relevant chunks from exactly one course and cite their origin."""

    def __init__(
        self,
        *,
        embedder: QueryEmbedder,
        vector_store: RetrievalStore,
        default_max_distance: float = DEFAULT_MAX_DISTANCE,
    ) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.default_max_distance = self._validate_distance(
            default_max_distance, name="default_max_distance"
        )

        embedder_model = getattr(embedder, "model_name", None)
        store_model = getattr(vector_store, "embedding_model", None)
        if not isinstance(embedder_model, str) or not embedder_model.strip():
            raise ValueError("embedder.model_name must not be empty.")
        if not isinstance(store_model, str) or not store_model.strip():
            raise ValueError("vector_store.embedding_model must not be empty.")
        if embedder_model != store_model:
            raise ValueError(
                "The query embedder and vector store must use the same embedding model."
            )

    @staticmethod
    def _validate_distance(value: float, *, name: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a finite non-negative number.")
        distance = float(value)
        if not math.isfinite(distance) or distance < 0:
            raise ValueError(f"{name} must be a finite non-negative number.")
        return distance

    @staticmethod
    def _validate_result_rows(raw_results: object) -> tuple[list[Any], list[Any], list[Any]]:
        if not isinstance(raw_results, dict):
            raise RetrievalError("Vector store returned an invalid result object.")

        documents = raw_results.get("documents")
        metadatas = raw_results.get("metadatas")
        distances = raw_results.get("distances")
        if not isinstance(documents, list) or not isinstance(metadatas, list):
            raise RetrievalError("Vector store result is missing documents or metadatas.")

        # Chroma returns one nested list because one query embedding is sent.
        documents = documents[0] if documents and isinstance(documents[0], list) else documents
        metadatas = metadatas[0] if metadatas and isinstance(metadatas[0], list) else metadatas
        if distances is None:
            distances = []
        elif isinstance(distances, list) and distances and isinstance(distances[0], list):
            distances = distances[0]
        if not isinstance(distances, list):
            raise RetrievalError("Vector store returned invalid distances.")
        if len(documents) != len(metadatas):
            raise RetrievalError("Vector store returned mismatched documents and metadata.")
        if distances and len(distances) != len(documents):
            raise RetrievalError("Vector store returned mismatched distances.")
        return documents, metadatas, distances

    def retrieve(
        self,
        *,
        query: str,
        course_id: str,
        top_k: int = DEFAULT_TOP_K,
        max_distance: float | None = None,
        doc_id: str | None = None,
        min_score: float | None = None,
        keyword_weight: float | None = None,
        neighbor_window: int = 0,
    ) -> RetrievalResult:
        """Return course-scoped citations plus the full retrieved chunks.

        ``matches`` keeps the compact citation view used by the UI; ``chunks``
        carries the same hits as ``RetrievedChunk`` objects so generation can
        pass them straight to ``assemble_context`` without a second query.

        - ``min_score``: additionally require the final relevance score (cosine
          similarity, or the blended score when ``keyword_weight`` is set) to
          be at least this value. ``0.0`` is a real threshold, not "unset".
        - ``keyword_weight``: when set, rerank hits by blending the vector
          score with lexical overlap (0.0 = vector only, 1.0 = keywords only).
        - ``neighbor_window``: append that many chunks before/after each hit
          (same document) in reading order with ``score=None``.
        """
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must not be empty.")
        if not isinstance(course_id, str) or not course_id.strip():
            raise ValueError("course_id must not be empty.")
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer.")
        if doc_id is not None and (not isinstance(doc_id, str) or not doc_id.strip()):
            raise ValueError("doc_id must not be empty when provided.")
        if isinstance(neighbor_window, bool) or not isinstance(neighbor_window, int):
            raise ValueError("neighbor_window must be a non-negative integer.")
        if neighbor_window < 0:
            raise ValueError("neighbor_window must not be negative.")
        if min_score is not None and (
            isinstance(min_score, bool)
            or not isinstance(min_score, (int, float))
            or not math.isfinite(float(min_score))
        ):
            raise ValueError("min_score must be a finite number when provided.")
        if keyword_weight is not None:
            keyword_weight = _validate_keyword_weight(keyword_weight)

        threshold = (
            self.default_max_distance
            if max_distance is None
            else self._validate_distance(max_distance, name="max_distance")
        )
        query_embedding = self.embedder.embed_query(query.strip())
        if not isinstance(query_embedding, list) or not query_embedding:
            raise RetrievalError("Embedding provider returned an invalid query vector.")

        raw_results = self.vector_store.query_chunks(
            query_embedding=query_embedding,
            course_id=course_id.strip(),
            top_k=top_k,
            doc_id=doc_id.strip() if doc_id is not None else None,
        )
        documents, metadatas, distances = self._validate_result_rows(raw_results)

        hits: list[RetrievedChunk] = []
        for index, (document, metadata) in enumerate(zip(documents, metadatas)):
            distance = distances[index] if distances else 0.0
            if isinstance(distance, bool) or not isinstance(distance, (int, float)):
                raise RetrievalError("Vector store returned a non-numeric distance.")
            distance = float(distance)
            if not math.isfinite(distance):
                raise RetrievalError("Vector store returned a non-finite distance.")
            if distance > threshold:
                continue
            if not isinstance(document, str) or not document.strip():
                continue
            if not isinstance(metadata, dict):
                continue

            # Defense in depth: the store must filter, and the retriever also
            # refuses to cite a row that claims to belong to another course.
            if metadata.get("course_id") != course_id.strip():
                continue
            source_doc_id = metadata.get("doc_id")
            file_name = metadata.get("file_name")
            if not isinstance(source_doc_id, str) or not source_doc_id.strip():
                continue
            if not isinstance(file_name, str) or not file_name.strip():
                continue

            page = metadata.get("page")
            if page is not None and (
                isinstance(page, bool) or not isinstance(page, int) or page < 1
            ):
                continue

            raw_index = metadata.get("chunk_index")
            chunk_index = (
                raw_index
                if isinstance(raw_index, int) and not isinstance(raw_index, bool) and raw_index >= 0
                else index
            )
            raw_chunk_id = metadata.get("chunk_id")
            chunk_id = (
                raw_chunk_id
                if isinstance(raw_chunk_id, str) and raw_chunk_id.strip()
                else f"{source_doc_id}:{chunk_index}"
            )
            score = 1.0 - distance

            hits.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    doc_id=source_doc_id,
                    course_id=course_id.strip(),
                    file_name=file_name,
                    page=page,
                    chunk_index=chunk_index,
                    content=document.strip(),
                    distance=distance,
                    score=score,
                )
            )

        if keyword_weight is not None and hits:
            hits = weighted_rerank(
                hits, query=query.strip(), keyword_weight=keyword_weight
            )
        if min_score is not None:
            hits = [
                hit
                for hit in hits
                if hit.score is not None and hit.score >= float(min_score)
            ]

        chunks = _expand_neighbors(
            vector_store=self.vector_store,
            hits=hits,
            course_id=course_id.strip(),
            neighbor_window=neighbor_window,
        )

        return RetrievalResult.from_chunks(
            course_id=course_id.strip(),
            query=query.strip(),
            chunks=chunks,
        )

    def retrieve_fallback(
        self,
        *,
        course_id: str,
        top_k: int = DEFAULT_TOP_K,
        doc_id: str | None = None,
    ) -> RetrievalResult:
        """Fetch course chunks without a similarity query.

        Used only for question generation when the similarity query matches
        nothing -- typically because the course name never appears in the
        material -- and for document summaries in the tutor. Chunks are
        sampled evenly so several documents/topics are represented; ``score``
        stays ``None`` because no vector comparison ran. ``doc_id`` narrows the
        sample to one document while still enforcing the course boundary.
        """
        if not isinstance(course_id, str) or not course_id.strip():
            raise ValueError("course_id must not be empty.")
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k must be a positive integer.")
        if doc_id is not None and (not isinstance(doc_id, str) or not doc_id.strip()):
            raise ValueError("doc_id must not be empty when provided.")

        getter = getattr(self.vector_store, "get_chunks", None)
        chunks = getter(course_id=course_id.strip()) if callable(getter) else []
        if doc_id is not None:
            chunks = [
                chunk for chunk in chunks if chunk.doc_id == doc_id.strip()
            ]
        sampled = _sample_evenly(chunks, top_k)
        return RetrievalResult.from_chunks(
            course_id=course_id.strip(),
            query="",
            chunks=sampled,
            total_chunks=len(chunks),
        )


def _sample_evenly(
    chunks: Sequence[RetrievedChunk], limit: int
) -> list[RetrievedChunk]:
    """Pick up to ``limit`` chunks spread across the ordered course chunks."""
    if limit < 1:
        raise ValueError("limit must be positive.")
    if len(chunks) <= limit:
        return list(chunks)
    step = len(chunks) / limit
    return [chunks[int(index * step)] for index in range(limit)]


def retrieve_course_context(
    *,
    query: str,
    course_id: str,
    embedder: QueryEmbedder,
    vector_store: RetrievalStore,
    top_k: int = DEFAULT_TOP_K,
    max_distance: float = DEFAULT_MAX_DISTANCE,
    doc_id: str | None = None,
) -> RetrievalResult:
    """Convenience wrapper for callers that do not need a retriever instance."""
    retriever = CourseRetriever(
        embedder=embedder,
        vector_store=vector_store,
        default_max_distance=max_distance,
    )
    return retriever.retrieve(
        query=query,
        course_id=course_id,
        top_k=top_k,
        doc_id=doc_id,
    )


def retrieve_context(
    *,
    query: str,
    course_id: str,
    embedder: QueryEmbedder,
    vector_store: RetrievalStore,
    top_k: int = 6,
    doc_id: str | None = None,
    min_score: float | None = None,
    keyword_weight: float | None = None,
    neighbor_window: int = 0,
) -> RetrievalResult:
    """Retrieve context chunks for ``query`` inside one course.

    - ``min_score``: drop hits whose final relevance is lower. ``0.0`` is a
      real threshold, matching Dify's ``is not None`` fix.
    - ``keyword_weight``: when set, blend the vector score with lexical
      overlap before applying ``min_score`` and expanding neighbours.
    - ``neighbor_window``: also fetch that many chunks before/after each hit
      (same document). Hits come first in ranking order; neighbours follow in
      reading order with ``score=None``. Useful for higher Bloom levels that
      need more surrounding context than one ~1.100-character chunk.
    """
    if not query.strip():
        raise ValueError("query must not be empty.")
    if neighbor_window < 0:
        raise ValueError("neighbor_window must not be negative.")
    if keyword_weight is not None:
        keyword_weight = _validate_keyword_weight(keyword_weight)
    if vector_store.embedding_model != embedder.model_name:
        raise ValueError(
            "The vector store and embedding provider must use the same model: "
            f"{vector_store.embedding_model!r} != {embedder.model_name!r}."
        )

    query_embedding = embedder.embed_query(query)
    hits = vector_store.search(
        query_embedding=query_embedding,
        course_id=course_id,
        top_k=top_k,
        doc_id=doc_id,
    )
    if keyword_weight is not None and hits:
        hits = weighted_rerank(hits, query=query, keyword_weight=keyword_weight)
    if min_score is not None:
        hits = [hit for hit in hits if hit.score is not None and hit.score >= min_score]

    chunks = _expand_neighbors(
        vector_store=vector_store,
        hits=hits,
        course_id=course_id,
        neighbor_window=neighbor_window,
    )

    return RetrievalResult.from_chunks(course_id=course_id, query=query, chunks=chunks)
