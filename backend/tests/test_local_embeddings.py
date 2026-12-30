import os

import pytest

from app.core.config import settings
from app.modules.documents.embeddings import (
    EmbeddingProviderError,
    GeminiEmbeddingProvider,
    LocalSentenceTransformerEmbeddingProvider,
    OpenAIEmbeddingProvider,
    get_embedding_provider,
)


def test_local_provider_selection_and_switching(monkeypatch):
    # Root .env configures EMBEDDING_PROVIDER=local, all-MiniLM-L6-v2, 384
    provider = get_embedding_provider()
    assert isinstance(provider, LocalSentenceTransformerEmbeddingProvider)
    assert provider.name == "local"
    assert provider.model == "all-MiniLM-L6-v2"
    assert provider.dimensions == 384

    # Explicit switching keeps Gemini and OpenAI working independently
    assert isinstance(get_embedding_provider("gemini"), GeminiEmbeddingProvider)
    assert isinstance(get_embedding_provider("openai"), OpenAIEmbeddingProvider)

    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "local")
    assert isinstance(get_embedding_provider(), LocalSentenceTransformerEmbeddingProvider)


def test_local_embedding_generation_and_dimension_validation(monkeypatch):
    class FakeModel:
        def __init__(self, dim: int):
            self.dim = dim

        def encode(self, texts, normalize_embeddings=True, convert_to_numpy=True):
            assert normalize_embeddings is True
            return [[1.0 / (self.dim**0.5)] * self.dim for _ in texts]

    monkeypatch.setattr(
        "app.modules.documents.embeddings._load_sentence_transformer",
        lambda model_name: FakeModel(384),
    )

    provider = LocalSentenceTransformerEmbeddingProvider(model="all-MiniLM-L6-v2", dimensions=384)
    res = provider.embed_texts(["Explain B-Tree indexing", "What is a Python GIL?"])
    assert res.provider == "local"
    assert res.model == "all-MiniLM-L6-v2"
    assert res.dimensions == 384
    assert len(res.vectors) == 2
    assert len(res.vectors[0]) == 384
    assert len(res.vectors[1]) == 384

    # Empty input returns empty list without loading model
    empty_res = provider.embed_texts([])
    assert empty_res.vectors == []

    # Dimension mismatch rejected
    monkeypatch.setattr(
        "app.modules.documents.embeddings._load_sentence_transformer",
        lambda model_name: FakeModel(768),
    )
    with pytest.raises(EmbeddingProviderError, match="dimension mismatch"):
        provider.embed_texts(["test"])


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LOCAL_MODEL_TEST") != "1",
    reason="Set RUN_LIVE_LOCAL_MODEL_TEST=1 to download/load real all-MiniLM-L6-v2 weights",
)
def test_real_all_minilm_l6_v2_384_dimensions_no_api_keys(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")

    provider = get_embedding_provider("local")
    res = provider.embed_texts(
        [
            "Database B-Tree index speeds up SQL range lookups.",
            "Relational indexing improves query performance.",
        ]
    )
    assert res.provider == "local"
    assert res.model == "all-MiniLM-L6-v2"
    assert res.dimensions == 384
    assert len(res.vectors) == 2
    assert len(res.vectors[0]) == 384
    assert len(res.vectors[1]) == 384
