import json

import httpx
import pytest

from backend.embeddings import (
    EmbeddingError,
    GeminiEmbeddingProvider,
    OllamaEmbeddingProvider,
    create_embedding_provider,
)


def provider_with(handler, **kwargs):
    return OllamaEmbeddingProvider(transport=httpx.MockTransport(handler), **kwargs)


def echo_handler(seen):
    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3] for _ in body["input"]]})
    return handler


def test_embeddinggemma_uses_different_prefixes_for_documents_and_queries():
    seen = []
    p = provider_with(echo_handler(seen))
    p.embed_documents(["nội dung"])
    p.embed_query("câu hỏi")
    assert seen[0]["input"] == ["title: none | text: nội dung"]
    assert seen[1]["input"] == ["task: search result | query: câu hỏi"]
    assert seen[0]["truncate"] is False


def test_unknown_model_has_no_prefix_and_plain_name():
    seen = []
    p = provider_with(echo_handler(seen), model="bge-m3")
    p.embed_documents(["abc"])
    assert seen[0]["input"] == ["abc"]
    assert p.model_name == "ollama:bge-m3"


def test_explicit_empty_prefix_overrides_known_model():
    seen = []
    p = provider_with(echo_handler(seen), query_prefix="", document_prefix="")
    p.embed_query("q")
    assert seen[0]["input"] == ["q"]
    assert p.model_name == "ollama:embeddinggemma"


def test_model_name_changes_with_prompts():
    a = OllamaEmbeddingProvider()
    b = OllamaEmbeddingProvider(document_prefix="doc: ")
    assert a.model_name != b.model_name and a.model_name.startswith("ollama:embeddinggemma#p")


def test_http_error_includes_response_body():
    def handler(request):
        return httpx.Response(400, text="the input length exceeds the context length")
    with pytest.raises(EmbeddingError, match="context length"):
        provider_with(handler).embed_documents(["x"])


def test_batches_are_split():
    seen = []
    p = provider_with(echo_handler(seen), batch_size=2)
    vectors = p.embed_documents(["a", "b", "c", "d", "e"])
    assert len(vectors) == 5 and [len(b["input"]) for b in seen] == [2, 2, 1]


def test_wrong_vector_count_is_rejected():
    def handler(request):
        return httpx.Response(200, json={"embeddings": [[0.1]]})
    with pytest.raises(EmbeddingError):
        provider_with(handler).embed_documents(["a", "b"])


def test_empty_inputs_rejected():
    p = OllamaEmbeddingProvider()
    with pytest.raises(ValueError):
        p.embed_documents(["ok", "  "])
    with pytest.raises(ValueError):
        p.embed_query(" ")


def test_bad_env_number_names_the_variable(monkeypatch):
    monkeypatch.setenv("QUIZFORGE_EMBEDDING_BATCH_SIZE", "abc")
    with pytest.raises(ValueError, match="QUIZFORGE_EMBEDDING_BATCH_SIZE"):
        create_embedding_provider()


def test_env_prefix_override(monkeypatch):
    monkeypatch.setenv("QUIZFORGE_EMBEDDING_QUERY_PREFIX", "")
    assert create_embedding_provider().resolved_query_prefix == ""


# --------------------------------------------------------------------------- #
# Gemini retry/backoff
# --------------------------------------------------------------------------- #


def gemini_provider(handler, **kwargs):
    return GeminiEmbeddingProvider(
        api_key="test-key",
        transport=httpx.MockTransport(handler),
        backoff_base_seconds=0.0,
        **kwargs,
    )


def test_gemini_retries_429_then_succeeds():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        if len(calls) < 3:
            return httpx.Response(429, text="quota")
        return httpx.Response(200, json={"embeddings": [{"values": [0.25, 0.5]}]})

    provider = gemini_provider(handler)

    assert provider.embed_documents(["một đoạn"]) == [[0.25, 0.5]]
    assert len(calls) == 3


def test_gemini_gives_up_after_max_retries():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(503, text="down")

    provider = gemini_provider(handler, max_retries=2)

    with pytest.raises(EmbeddingError, match="Gemini embedding failed"):
        provider.embed_documents(["x"])
    assert len(calls) == 3


def test_gemini_does_not_retry_client_errors():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, text="bad request")

    provider = gemini_provider(handler, max_retries=3)

    with pytest.raises(EmbeddingError):
        provider.embed_documents(["x"])
    assert len(calls) == 1


def test_gemini_query_retries_429():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, text="quota")
        return httpx.Response(200, json={"embedding": {"values": [0.1, 0.3]}})

    provider = gemini_provider(handler)

    assert provider.embed_query("câu hỏi") == [0.1, 0.3]
    assert len(calls) == 2


def test_gemini_retry_settings_come_from_env(monkeypatch):
    monkeypatch.setenv("QUIZFORGE_EMBEDDING_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("QUIZFORGE_EMBEDDING_MAX_RETRIES", "5")
    monkeypatch.setenv("QUIZFORGE_EMBEDDING_BACKOFF_SECONDS", "0.5")

    provider = create_embedding_provider()

    assert isinstance(provider, GeminiEmbeddingProvider)
    assert provider.max_retries == 5
    assert provider.backoff_base_seconds == 0.5


# --------------------------------------------------------------------------- #
# Duplicate-text dedupe (ported from Dify's cached embedding layer)
# --------------------------------------------------------------------------- #


def length_handler(seen):
    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(
            200,
            json={"embeddings": [[float(len(text)), 0.0] for text in body["input"]]},
        )

    return handler


def test_duplicate_document_texts_are_embedded_once_and_fanned_back_out():
    seen = []
    p = provider_with(length_handler(seen), model="bge-m3")

    vectors = p.embed_documents(["aa", "bbbb", "aa"])

    assert [body["input"] for body in seen] == [["aa", "bbbb"]]
    assert len(vectors) == 3
    assert vectors[0] == vectors[2] == [2.0, 0.0]
    assert vectors[1] == [4.0, 0.0]


def test_duplicate_texts_do_not_consume_extra_provider_batches():
    seen = []
    p = provider_with(length_handler(seen), model="bge-m3", batch_size=2)

    vectors = p.embed_documents(["a", "a", "b", "b", "a"])

    assert [len(body["input"]) for body in seen] == [2]
    assert len(vectors) == 5


def test_unique_with_positions_preserves_alignment():
    from backend.embeddings import _unique_with_positions

    unique, positions = _unique_with_positions(["a", "b", "a", "c", "b"])

    assert unique == ["a", "b", "c"]
    assert positions == [0, 1, 0, 2, 1]
