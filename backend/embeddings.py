"""Embedding providers used by the document indexing pipeline."""

from __future__ import annotations

import hashlib
import math
import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol, Sequence

import httpx

from backend.redaction import redact_secrets


class EmbeddingError(RuntimeError):
    """Raised when an embedding provider cannot return valid vectors."""


class EmbeddingProvider(Protocol):
    """Small interface shared by document and query embedding providers."""

    @property
    def model_name(self) -> str: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


# Asymmetric retrieval models expect different prompts for queries and
# documents. Keys are the model base name (no namespace, no ":tag").
# Verify against the model card of the exact build you pull with Ollama.
_KNOWN_PROMPTS: dict[str, tuple[str, str]] = {
    # (query_prefix, document_prefix)
    "embeddinggemma": ("task: search result | query: ", "title: none | text: "),
    "nomic-embed-text": ("search_query: ", "search_document: "),
    "mxbai-embed-large": ("Represent this sentence for searching relevant passages: ", ""),
}

_ERROR_BODY_LIMIT = 500


def _model_key(model: str) -> str:
    return model.strip().lower().split("/")[-1].split(":")[0]


def _unique_with_positions(values: Sequence[str]) -> tuple[list[str], list[int]]:
    """Return unique values in first-seen order plus each input's unique index.

    Course PDFs repeat headings, footers and figure captions across pages, so
    many chunks are byte-identical before embedding. Sending each distinct
    text to the provider once (and fanning the vector back out) keeps indexing
    cost proportional to distinct content, the same idea as Dify's cached
    embedding layer. The position list keeps the result aligned one-to-one
    with the caller's input, including duplicates.
    """
    index_by_value: dict[str, int] = {}
    unique: list[str] = []
    positions: list[int] = []
    for value in values:
        position = index_by_value.get(value)
        if position is None:
            position = len(unique)
            index_by_value[value] = position
            unique.append(value)
        positions.append(position)
    return unique, positions


def _validated_vectors(raw_vectors: object, expected_count: int) -> list[list[float]]:
    if not isinstance(raw_vectors, list) or len(raw_vectors) != expected_count:
        raise EmbeddingError(
            f"Embedding provider returned {len(raw_vectors) if isinstance(raw_vectors, list) else 'an invalid number of'} "
            f"vectors; expected {expected_count}."
        )

    vectors: list[list[float]] = []
    dimensions: int | None = None
    for raw_vector in raw_vectors:
        if not isinstance(raw_vector, list) or not raw_vector:
            raise EmbeddingError("Embedding provider returned an empty or invalid vector.")
        vector: list[float] = []
        for value in raw_vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise EmbeddingError("Embedding vectors must contain only numeric values.")
            numeric_value = float(value)
            if not math.isfinite(numeric_value):
                raise EmbeddingError("Embedding vectors cannot contain NaN or infinity.")
            vector.append(numeric_value)

        if dimensions is None:
            dimensions = len(vector)
        elif len(vector) != dimensions:
            raise EmbeddingError("Embedding provider returned vectors with mixed dimensions.")
        vectors.append(vector)
    return vectors


@dataclass(frozen=True)
class OllamaEmbeddingProvider:
    """Embedding adapter for Ollama's ``POST /api/embed`` endpoint.

    ``query_prefix`` / ``document_prefix``:
      * ``None``  -> use the built-in prompt for known models (default);
      * ``""``    -> explicitly no prefix;
      * any text  -> use it verbatim.
    """

    model: str = "embeddinggemma"
    base_url: str = "http://127.0.0.1:11434"
    batch_size: int = 16
    timeout_seconds: float = 90.0
    query_prefix: str | None = None
    document_prefix: str | None = None
    # Test hook (e.g. ``httpx.MockTransport``); not part of equality or repr.
    transport: Any = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("Ollama embedding model must not be empty.")
        if self.batch_size < 1:
            raise ValueError("Embedding batch_size must be at least 1.")
        if self.timeout_seconds <= 0:
            raise ValueError("Embedding timeout_seconds must be positive.")

    @property
    def resolved_query_prefix(self) -> str:
        if self.query_prefix is not None:
            return self.query_prefix
        return _KNOWN_PROMPTS.get(_model_key(self.model), ("", ""))[0]

    @property
    def resolved_document_prefix(self) -> str:
        if self.document_prefix is not None:
            return self.document_prefix
        return _KNOWN_PROMPTS.get(_model_key(self.model), ("", ""))[1]

    @property
    def model_name(self) -> str:
        """Identity of the *embedding space*, used to guard vector stores.

        The prompts change the vectors, so a short digest of them is part of
        the name: indexing with different prefixes must not silently share a
        collection.
        """
        query_prefix = self.resolved_query_prefix
        document_prefix = self.resolved_document_prefix
        if not query_prefix and not document_prefix:
            return f"ollama:{self.model}"
        digest = hashlib.sha256(
            f"{query_prefix}\x1f{document_prefix}".encode("utf-8")
        ).hexdigest()[:8]
        return f"ollama:{self.model}#p{digest}"

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise ValueError("Embedding input text must not be empty.")
        prefix = self.resolved_document_prefix
        return self._embed([f"{prefix}{text}" for text in texts])

    def embed_query(self, text: str) -> list[float]:
        if not text.strip():
            raise ValueError("Embedding query must not be empty.")
        return self._embed([f"{self.resolved_query_prefix}{text}"])[0]

    def _embed(self, inputs: Sequence[str]) -> list[list[float]]:
        """Embed inputs, calling the provider once per distinct text.

        Duplicate chunk text is common in course PDFs (headings, footers,
        repeated figure captions). Dify's cached embedding layer dedupes text
        before it reaches the provider; the same idea keeps indexing cost
        proportional to distinct content here. ``_unique_with_positions``
        restores one vector per original input, index-for-index.
        """
        unique_inputs, positions = _unique_with_positions(list(inputs))
        unique_vectors = self._embed_unique(unique_inputs)
        return [unique_vectors[position] for position in positions]

    def _embed_unique(self, inputs: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        base_url = self.base_url.rstrip("/")
        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                for offset in range(0, len(inputs), self.batch_size):
                    batch = list(inputs[offset:offset + self.batch_size])
                    response = client.post(
                        f"{base_url}/api/embed",
                        json={
                            "model": self.model,
                            "input": batch,
                            # Fail on model context overflow instead of silently
                            # embedding a truncated chunk.
                            "truncate": False,
                        },
                    )
                    response.raise_for_status()
                    payload = response.json()
                    if not isinstance(payload, dict):
                        raise EmbeddingError("Ollama returned an invalid JSON response.")
                    batch_vectors = _validated_vectors(
                        payload.get("embeddings"), expected_count=len(batch)
                    )
                    if vectors and len(batch_vectors[0]) != len(vectors[0]):
                        raise EmbeddingError(
                            "Ollama returned different vector dimensions across batches."
                        )
                    vectors.extend(batch_vectors)
        except httpx.HTTPStatusError as exc:
            # The body usually says *why* (unknown model, input longer than the
            # context window with truncate=False, ...). Surface it, redacted.
            body = redact_secrets(
                exc.response.text.strip()[:_ERROR_BODY_LIMIT]
            )
            raise EmbeddingError(
                f"Ollama model '{self.model}' returned HTTP "
                f"{exc.response.status_code}: {body or redact_secrets(exc)}"
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(
                f"Could not create embeddings with Ollama model '{self.model}': "
                f"{redact_secrets(exc)}"
            ) from exc
        except ValueError as exc:
            # Includes a non-JSON HTTP body from an unavailable/incompatible
            # Ollama server.
            raise EmbeddingError(
                f"Ollama returned an invalid response for model '{self.model}': "
                f"{redact_secrets(exc)}"
            ) from exc

        return vectors


@dataclass(frozen=True)
class GeminiEmbeddingProvider:
    """Embedding provider using Google Gemini's embedding API.

    The free tier answers 429 when a course is indexed in quick succession, so
    requests are retried with exponential backoff (honouring ``Retry-After``)
    instead of failing the whole upload on the first quota hiccup.
    """

    model: str = "gemini-embedding-001"
    api_key: Optional[str] = None
    base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    batch_size: int = 50
    timeout_seconds: float = 60.0
    max_retries: int = 3
    backoff_base_seconds: float = 1.0
    backoff_max_seconds: float = 8.0
    # Test hook (e.g. ``httpx.MockTransport``); not part of equality or repr.
    transport: Any = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("Gemini embedding model must not be empty.")
        if self.batch_size < 1:
            raise ValueError("Gemini embedding batch_size must be positive.")
        if self.max_retries < 0:
            raise ValueError("Gemini embedding max_retries must be zero or positive.")
        if self.backoff_base_seconds < 0 or self.backoff_max_seconds < 0:
            raise ValueError("Gemini embedding backoff values must be zero or positive.")

    @property
    def model_name(self) -> str:
        return self.model

    @property
    def resolved_query_prefix(self) -> str:
        return ""

    @property
    def resolved_document_prefix(self) -> str:
        return ""

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.timeout_seconds, transport=self.transport)

    def _sleep_before_retry(self, attempt: int, response: Optional[httpx.Response]) -> None:
        delay = min(
            self.backoff_base_seconds * (2**attempt), self.backoff_max_seconds
        )
        if response is not None:
            retry_after = response.headers.get("retry-after")
            if retry_after:
                try:
                    delay = max(delay, float(retry_after))
                except ValueError:
                    pass
        if delay > 0:
            time.sleep(delay)

    def _post_json(
        self, client: httpx.Client, url: str, body: dict
    ) -> dict:
        for attempt in range(self.max_retries + 1):
            try:
                response = client.post(url, json=body)
                retryable = response.status_code == 429 or response.status_code >= 500
                if retryable and attempt < self.max_retries:
                    self._sleep_before_retry(attempt, response)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
                self._sleep_before_retry(attempt, None)
        raise AssertionError("retry loop exhausted without a result")

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        key = self.api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise EmbeddingError("GEMINI_API_KEY is required for Gemini embedding")

        url = f"{self.base_url.rstrip('/')}/models/{self.model}:batchEmbedContents?key={key}"
        # Same dedupe as the Ollama provider: repeated chunk text is embedded
        # once per call, then fanned back out to its original positions.
        unique_texts, positions = _unique_with_positions(list(texts))
        unique_vectors: list[list[float]] = []
        with self._client() as client:
            for i in range(0, len(unique_texts), self.batch_size):
                batch = unique_texts[i : i + self.batch_size]
                body = {
                    "requests": [
                        {
                            "model": f"models/{self.model}",
                            "content": {"parts": [{"text": t}]},
                        }
                        for t in batch
                    ]
                }
                try:
                    data = self._post_json(client, url, body)
                except Exception as exc:
                    raise EmbeddingError(
                        f"Gemini embedding failed: {redact_secrets(exc)}"
                    ) from exc

                raw = data.get("embeddings") or []
                for item in raw:
                    unique_vectors.append(item.get("values", []))
        validated = _validated_vectors(unique_vectors, len(unique_texts))
        return [validated[position] for position in positions]

    def embed_query(self, text: str) -> list[float]:
        if not text.strip():
            raise ValueError("Query text must not be empty.")
        key = self.api_key or os.getenv("GEMINI_API_KEY")
        if not key:
            raise EmbeddingError("GEMINI_API_KEY is required for Gemini embedding")
        url = f"{self.base_url.rstrip('/')}/models/{self.model}:embedContent?key={key}"
        body = {"content": {"parts": [{"text": text}]}}
        with self._client() as client:
            try:
                data = self._post_json(client, url, body)
            except Exception as exc:
                raise EmbeddingError(
                    f"Gemini query embedding failed: {redact_secrets(exc)}"
                ) from exc

            vec = data.get("embedding", {}).get("values")
            if not vec:
                raise EmbeddingError("Gemini returned empty embedding for query.")
            return vec


@dataclass(frozen=True)
class OpenAIEmbeddingProvider:
    """Embedding adapter for OpenAI-compatible ``POST /embeddings`` APIs.

    OpenAI, XAH, DeepSeek-compatible gateways and many other providers expose
    the same request shape, so one adapter covers them all. The API key is
    resolved lazily at call time, which keeps the dataclass usable in tests and
    configuration inspection without credentials.
    """

    model: str = "text-embedding-3-small"
    api_key: Optional[str] = None
    base_url: str = "https://api.openai.com/v1"
    batch_size: int = 64
    timeout_seconds: float = 60.0
    max_retries: int = 3
    backoff_base_seconds: float = 1.0
    backoff_max_seconds: float = 8.0
    # Test hook (e.g. ``httpx.MockTransport``); not part of equality or repr.
    transport: Any = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("OpenAI embedding model must not be empty.")
        if self.batch_size < 1:
            raise ValueError("Embedding batch_size must be at least 1.")
        if self.timeout_seconds <= 0:
            raise ValueError("Embedding timeout_seconds must be positive.")
        if self.max_retries < 0:
            raise ValueError("Embedding max_retries must be zero or positive.")
        if self.backoff_base_seconds < 0 or self.backoff_max_seconds < 0:
            raise ValueError("Embedding backoff values must be zero or positive.")
        if self.backoff_max_seconds < self.backoff_base_seconds:
            raise ValueError(
                "Embedding backoff_max_seconds must be >= backoff_base_seconds."
            )

    @property
    def model_name(self) -> str:
        # The provider namespace keeps OpenAI-compatible vectors separate from
        # Ollama/Gemini collections even when the model name is identical.
        return f"openai:{self.model}"

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self.timeout_seconds, transport=self.transport)

    def _api_key(self) -> str:
        key = self.api_key or os.getenv("OPENAI_API_KEY")
        if not key:
            raise EmbeddingError(
                "OPENAI_API_KEY is required for the OpenAI-compatible embedding provider"
            )
        return key

    def _sleep_before_retry(
        self, attempt: int, response: Optional[httpx.Response]
    ) -> None:
        delay = min(
            self.backoff_base_seconds * (2**attempt), self.backoff_max_seconds
        )
        if response is not None:
            retry_after = response.headers.get("retry-after")
            if retry_after:
                try:
                    delay = max(delay, float(retry_after))
                except ValueError:
                    pass
        if delay > 0:
            time.sleep(delay)

    def _post_json(
        self,
        client: httpx.Client,
        url: str,
        body: dict,
        headers: dict[str, str],
    ) -> dict:
        for attempt in range(self.max_retries + 1):
            try:
                response = client.post(url, json=body, headers=headers)
                retryable = response.status_code == 429 or response.status_code >= 500
                if retryable and attempt < self.max_retries:
                    self._sleep_before_retry(attempt, response)
                    continue
                response.raise_for_status()
                return response.json()
            except httpx.TransportError:
                if attempt >= self.max_retries:
                    raise
                self._sleep_before_retry(attempt, None)
        raise AssertionError("retry loop exhausted without a result")

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise ValueError("Embedding input text must not be empty.")
        # Same dedupe as the Ollama provider: repeated chunk text is embedded
        # once per call, then fanned back out to its original positions.
        unique_texts, positions = _unique_with_positions(list(texts))
        vectors = self._embed(unique_texts)
        return [vectors[position] for position in positions]

    def embed_query(self, text: str) -> list[float]:
        if not text.strip():
            raise ValueError("Embedding query must not be empty.")
        return self._embed([text])[0]

    def _embed(self, texts: Sequence[str]) -> list[list[float]]:
        key = self._api_key()
        url = f"{self.base_url.rstrip('/')}/embeddings"
        headers = {"Authorization": f"Bearer {key}"}
        vectors: list[list[float]] = []
        with self._client() as client:
            for offset in range(0, len(texts), self.batch_size):
                batch = list(texts[offset : offset + self.batch_size])
                body = {"model": self.model, "input": batch}
                try:
                    data = self._post_json(client, url, body, headers)
                except httpx.HTTPStatusError as exc:
                    # Surface the provider's explanation (unknown model, input
                    # too long, quota, ...) instead of only "400 Bad Request".
                    details = redact_secrets(
                        (exc.response.text or "").strip()[:_ERROR_BODY_LIMIT]
                    )
                    message = (
                        f"HTTP {exc.response.status_code}: {details}"
                        if details
                        else redact_secrets(exc)
                    )
                    raise EmbeddingError(
                        f"OpenAI-compatible embedding failed: {message}"
                    ) from exc
                except Exception as exc:
                    raise EmbeddingError(
                        f"OpenAI-compatible embedding failed: {redact_secrets(exc)}"
                    ) from exc

                raw = data.get("data") or []
                if not isinstance(raw, list):
                    raise EmbeddingError(
                        "OpenAI-compatible provider returned an invalid embedding list."
                    )
                # The API promises ``index`` per input; sort defensively so a
                # provider that reorders results cannot misalign vectors.
                def _index(item: dict) -> int:
                    value = item.get("index")
                    return (
                        value
                        if isinstance(value, int) and not isinstance(value, bool)
                        else 0
                    )

                ordered = sorted(
                    (item for item in raw if isinstance(item, dict)),
                    key=_index,
                )
                vectors.extend(item.get("embedding") for item in ordered)

        return _validated_vectors(vectors, len(texts))


def _env_number(name: str, default: str, cast: type) -> Any:
    raw = os.getenv(name, default).strip()
    try:
        return cast(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name}={raw!r} must be a valid {cast.__name__}.") from exc


def _env_optional_text(name: str) -> str | None:
    """Unset -> None (auto); set (even to "") -> that exact value."""
    return os.environ.get(name)


def create_embedding_provider() -> EmbeddingProvider:
    """Build the configured provider (gemini, ollama or openai)."""
    provider_name = os.getenv("QUIZFORGE_EMBEDDING_PROVIDER", "ollama").strip().lower()
    if provider_name == "gemini":
        return GeminiEmbeddingProvider(
            model=os.getenv("QUIZFORGE_EMBEDDING_MODEL", "gemini-embedding-001").strip(),
            api_key=os.getenv("GEMINI_API_KEY"),
            batch_size=_env_number("QUIZFORGE_EMBEDDING_BATCH_SIZE", "50", int),
            timeout_seconds=_env_number("QUIZFORGE_EMBEDDING_TIMEOUT_SECONDS", "60", float),
            max_retries=_env_number("QUIZFORGE_EMBEDDING_MAX_RETRIES", "3", int),
            backoff_base_seconds=_env_number(
                "QUIZFORGE_EMBEDDING_BACKOFF_SECONDS", "1.0", float
            ),
            backoff_max_seconds=_env_number(
                "QUIZFORGE_EMBEDDING_BACKOFF_MAX_SECONDS", "8.0", float
            ),
        )
    if provider_name == "openai":
        return OpenAIEmbeddingProvider(
            model=os.getenv(
                "QUIZFORGE_EMBEDDING_MODEL", "text-embedding-3-small"
            ).strip(),
            api_key=(
                os.getenv("QUIZFORGE_EMBEDDING_API_KEY")
                or os.getenv("OPENAI_API_KEY")
            ),
            base_url=(
                os.getenv("QUIZFORGE_OPENAI_EMBEDDING_BASE_URL")
                or os.getenv("OPENAI_API_BASE_URL")
                or "https://api.openai.com/v1"
            ).strip(),
            batch_size=_env_number("QUIZFORGE_EMBEDDING_BATCH_SIZE", "64", int),
            timeout_seconds=_env_number("QUIZFORGE_EMBEDDING_TIMEOUT_SECONDS", "60", float),
            max_retries=_env_number("QUIZFORGE_EMBEDDING_MAX_RETRIES", "3", int),
            backoff_base_seconds=_env_number(
                "QUIZFORGE_EMBEDDING_BACKOFF_SECONDS", "1.0", float
            ),
            backoff_max_seconds=_env_number(
                "QUIZFORGE_EMBEDDING_BACKOFF_MAX_SECONDS", "8.0", float
            ),
        )
    if provider_name != "ollama":
        raise ValueError(
            f"Unsupported embedding provider '{provider_name}'. "
            "Currently supported: gemini, ollama, openai."
        )

    return OllamaEmbeddingProvider(
        model=os.getenv("QUIZFORGE_EMBEDDING_MODEL", "embeddinggemma").strip(),
        base_url=os.getenv(
            "QUIZFORGE_OLLAMA_BASE_URL", "http://127.0.0.1:11434"
        ).strip(),
        batch_size=_env_number("QUIZFORGE_EMBEDDING_BATCH_SIZE", "16", int),
        timeout_seconds=_env_number("QUIZFORGE_EMBEDDING_TIMEOUT_SECONDS", "90", float),
        query_prefix=_env_optional_text("QUIZFORGE_EMBEDDING_QUERY_PREFIX"),
        document_prefix=_env_optional_text("QUIZFORGE_EMBEDDING_DOCUMENT_PREFIX"),
    )
