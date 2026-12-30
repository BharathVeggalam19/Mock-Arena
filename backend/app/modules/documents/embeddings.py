from abc import ABC, abstractmethod
from dataclasses import dataclass
import math
import threading
import time
from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import logger


class EmbeddingProviderError(Exception):
    """Structured error raised when an embedding provider call fails."""

    def __init__(self, message: str, provider: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


@dataclass
class EmbeddingBatchResult:
    vectors: list[list[float]]
    provider: str
    model: str
    dimensions: int
    total_tokens: int = 0


def validate_embedding_vectors(
    vectors: list[list[float]],
    *,
    expected_count: int,
    expected_dim: int | None,
    provider: str,
) -> int:
    """Validate vector count, finiteness, and uniform dimensionality."""
    if len(vectors) != expected_count:
        raise EmbeddingProviderError(
            f"Expected {expected_count} embedding vectors, got {len(vectors)}.",
            provider=provider,
            retryable=False,
        )
    if not vectors:
        return expected_dim or 0

    dim = len(vectors[0])
    if dim == 0:
        raise EmbeddingProviderError(
            "Provider returned an empty embedding vector.", provider=provider, retryable=False
        )
    if expected_dim is not None and expected_dim > 0 and dim != expected_dim:
        raise EmbeddingProviderError(
            f"Embedding dimension mismatch: expected {expected_dim}, got {dim}.",
            provider=provider,
            retryable=False,
        )

    for vec in vectors:
        if len(vec) != dim:
            raise EmbeddingProviderError(
                "Inconsistent embedding vector dimensions within batch.",
                provider=provider,
                retryable=False,
            )
        if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in vec):
            raise EmbeddingProviderError(
                "Embedding vector contains non-finite values.",
                provider=provider,
                retryable=False,
            )

    return dim


class EmbeddingProvider(ABC):
    name: str
    model: str
    dimensions: int

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        """Generate semantic embeddings for a batch of texts."""

    def embed_query(self, text: str) -> list[float]:
        """Generate a semantic embedding for a single query string."""
        res = self.embed_texts([text])
        return res.vectors[0]

    def _run_with_retries(self, fn) -> EmbeddingBatchResult:
        last_exc: Exception | None = None
        for attempt in range(settings.EMBEDDING_MAX_RETRIES + 1):
            try:
                return fn()
            except EmbeddingProviderError as exc:
                last_exc = exc
                if not exc.retryable or attempt >= settings.EMBEDDING_MAX_RETRIES:
                    raise
                sleep_s = 0.5 * (2**attempt)
                logger.warning(
                    "Retrying %s embedding provider (attempt %d/%d) after error: %s",
                    self.name,
                    attempt + 1,
                    settings.EMBEDDING_MAX_RETRIES,
                    str(exc),
                )
                time.sleep(sleep_s)
        raise EmbeddingProviderError(str(last_exc or "Embedding request failed"), self.name)


class OpenAIEmbeddingProvider(EmbeddingProvider):
    name = "openai"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        dimensions: int | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else settings.OPENAI_API_KEY).strip()
        self.model = (model or settings.EMBEDDING_MODEL or "text-embedding-3-small").strip()
        self.dimensions = dimensions if dimensions is not None else settings.EMBEDDING_DIMENSIONS

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        if not texts:
            return EmbeddingBatchResult(
                vectors=[], provider=self.name, model=self.model, dimensions=self.dimensions
            )
        if not self.api_key:
            raise EmbeddingProviderError(
                "OpenAI API key is not configured for embeddings.",
                provider=self.name,
                retryable=False,
            )

        def _call() -> EmbeddingBatchResult:
            body: dict = {"model": self.model, "input": texts}
            if self.dimensions > 0 and self.model.startswith("text-embedding-3"):
                body["dimensions"] = self.dimensions

            try:
                with httpx.Client(timeout=settings.EMBEDDING_TIMEOUT_SECONDS) as client:
                    res = client.post(
                        "https://api.openai.com/v1/embeddings",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json=body,
                    )
            except httpx.TimeoutException as exc:
                raise EmbeddingProviderError(
                    "OpenAI embedding request timed out.", provider=self.name, retryable=True
                ) from exc
            except httpx.HTTPError as exc:
                raise EmbeddingProviderError(
                    "Network error communicating with OpenAI embeddings API.",
                    provider=self.name,
                    retryable=True,
                ) from exc

            if res.status_code in (429, 500, 502, 503, 504):
                raise EmbeddingProviderError(
                    f"OpenAI embeddings temporary error (HTTP {res.status_code}).",
                    provider=self.name,
                    retryable=True,
                )
            if res.status_code >= 400:
                raise EmbeddingProviderError(
                    f"OpenAI embeddings rejected request (HTTP {res.status_code}).",
                    provider=self.name,
                    retryable=False,
                )

            data = res.json()
            try:
                ordered = sorted(data["data"], key=lambda item: int(item["index"]))
                vectors = [[float(x) for x in item["embedding"]] for item in ordered]
            except (KeyError, TypeError, ValueError) as exc:
                raise EmbeddingProviderError(
                    "Malformed embedding payload from OpenAI.", provider=self.name, retryable=False
                ) from exc

            actual_dim = validate_embedding_vectors(
                vectors,
                expected_count=len(texts),
                expected_dim=self.dimensions if self.dimensions > 0 else None,
                provider=self.name,
            )
            usage = data.get("usage") or {}
            return EmbeddingBatchResult(
                vectors=vectors,
                provider=self.name,
                model=self.model,
                dimensions=actual_dim,
                total_tokens=int(usage.get("total_tokens", 0)),
            )

        return self._run_with_retries(_call)


class GeminiEmbeddingProvider(EmbeddingProvider):
    name = "gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        dimensions: int | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else settings.GEMINI_API_KEY).strip()
        self.model = (model or settings.EMBEDDING_MODEL or "text-embedding-004").strip()
        self.dimensions = dimensions if dimensions is not None else settings.EMBEDDING_DIMENSIONS

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        if not texts:
            return EmbeddingBatchResult(
                vectors=[], provider=self.name, model=self.model, dimensions=self.dimensions
            )
        if not self.api_key:
            raise EmbeddingProviderError(
                "Gemini API key is not configured for embeddings.",
                provider=self.name,
                retryable=False,
            )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:batchEmbedContents"
        )

        def _call() -> EmbeddingBatchResult:
            requests_payload = []
            for t in texts:
                req: dict = {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": t}]},
                }
                if self.dimensions > 0:
                    req["outputDimensionality"] = self.dimensions
                requests_payload.append(req)

            try:
                with httpx.Client(timeout=settings.EMBEDDING_TIMEOUT_SECONDS) as client:
                    res = client.post(
                        url,
                        headers={
                            "Content-Type": "application/json",
                            "x-goog-api-key": self.api_key,
                        },
                        json={"requests": requests_payload},
                    )
            except httpx.TimeoutException as exc:
                raise EmbeddingProviderError(
                    "Gemini embedding request timed out.", provider=self.name, retryable=True
                ) from exc
            except httpx.HTTPError as exc:
                raise EmbeddingProviderError(
                    "Network error communicating with Gemini embeddings API.",
                    provider=self.name,
                    retryable=True,
                ) from exc

            if res.status_code in (429, 500, 502, 503, 504):
                raise EmbeddingProviderError(
                    f"Gemini embeddings temporary error (HTTP {res.status_code}).",
                    provider=self.name,
                    retryable=True,
                )
            if res.status_code >= 400:
                raise EmbeddingProviderError(
                    f"Gemini embeddings rejected request (HTTP {res.status_code}).",
                    provider=self.name,
                    retryable=False,
                )

            data = res.json()
            try:
                vectors = [[float(x) for x in emb["values"]] for emb in data["embeddings"]]
            except (KeyError, TypeError, ValueError) as exc:
                raise EmbeddingProviderError(
                    "Malformed embedding payload from Gemini.", provider=self.name, retryable=False
                ) from exc

            actual_dim = validate_embedding_vectors(
                vectors,
                expected_count=len(texts),
                expected_dim=self.dimensions if self.dimensions > 0 else None,
                provider=self.name,
            )
            return EmbeddingBatchResult(
                vectors=vectors,
                provider=self.name,
                model=self.model,
                dimensions=actual_dim,
            )

        return self._run_with_retries(_call)


_LOCAL_MODEL_LOCK = threading.Lock()
_LOCAL_MODEL_CACHE: dict[str, Any] = {}


def _load_sentence_transformer(model_name: str) -> Any:
    """Load and cache a local SentenceTransformer model in a thread-safe manner."""
    with _LOCAL_MODEL_LOCK:
        cached = _LOCAL_MODEL_CACHE.get(model_name)
        if cached is not None:
            return cached
        try:
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(model_name)
        except Exception as exc:
            raise EmbeddingProviderError(
                f"Failed to load local SentenceTransformer model '{model_name}': {exc}",
                provider="local",
                retryable=False,
            ) from exc
        _LOCAL_MODEL_CACHE[model_name] = model
        return model


class LocalSentenceTransformerEmbeddingProvider(EmbeddingProvider):
    name = "local"

    def __init__(
        self,
        model: str | None = None,
        dimensions: int | None = None,
    ) -> None:
        self.model = (model or settings.EMBEDDING_MODEL or "all-MiniLM-L6-v2").strip()
        self.dimensions = (
            dimensions
            if dimensions is not None
            else (settings.EMBEDDING_DIMENSIONS if settings.EMBEDDING_DIMENSIONS > 0 else 384)
        )

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        if not texts:
            return EmbeddingBatchResult(
                vectors=[], provider=self.name, model=self.model, dimensions=self.dimensions
            )

        st_model = _load_sentence_transformer(self.model)
        try:
            raw_vectors = st_model.encode(
                texts,
                normalize_embeddings=True,
                convert_to_numpy=True,
            )
            vectors = [[float(x) for x in row] for row in raw_vectors]
        except Exception as exc:
            raise EmbeddingProviderError(
                f"Local embedding generation failed: {exc}",
                provider=self.name,
                retryable=False,
            ) from exc

        actual_dim = validate_embedding_vectors(
            vectors,
            expected_count=len(texts),
            expected_dim=self.dimensions if self.dimensions > 0 else None,
            provider=self.name,
        )
        return EmbeddingBatchResult(
            vectors=vectors,
            provider=self.name,
            model=self.model,
            dimensions=actual_dim,
        )


def get_embedding_provider(provider_name: str | None = None) -> EmbeddingProvider:
    name = (provider_name or settings.EMBEDDING_PROVIDER).strip().lower()
    if name == "local":
        return LocalSentenceTransformerEmbeddingProvider()
    if name == "openai":
        return OpenAIEmbeddingProvider()
    if name == "gemini":
        return GeminiEmbeddingProvider()
    raise EmbeddingProviderError(
        f"Unsupported embedding provider: {name}", provider=name, retryable=False
    )
