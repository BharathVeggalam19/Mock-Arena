import json
import math
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.modules.ai.providers import LLMProvider, LLMResult
from app.modules.documents.embeddings import (
    EmbeddingBatchResult,
    EmbeddingProvider,
    EmbeddingProviderError,
    GeminiEmbeddingProvider,
    OpenAIEmbeddingProvider,
    validate_embedding_vectors,
)
from app.modules.documents.models import Document, DocumentChunk
from app.modules.documents.rag import retrieve_relevant_chunks
from app.modules.documents.service import process_document_pipeline
from app.modules.documents.vector_store import reset_chroma_client


@pytest.fixture()
def semantic_env(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(settings, "DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(settings, "CHROMA_MODE", "persistent")
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma"))
    reset_chroma_client()
    monkeypatch.setattr("app.modules.documents.service.SessionLocal", TestingSessionLocal)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    reset_chroma_client()


def register_user(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "RAG User", "password": "StrongPassword123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_openai_embedding_provider_mocked_and_retries(monkeypatch):
    calls = {"count": 0}

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            calls["count"] += 1
            # First call simulates rate limit 429; second succeeds
            if calls["count"] == 1:
                return FakeResponse(429, {"error": "rate_limited"})
            assert headers["Authorization"] == "Bearer sk-test-key"
            assert json["model"] == "text-embedding-3-small"
            assert json["dimensions"] == 4
            return FakeResponse(
                200,
                {
                    "data": [
                        {"index": 1, "embedding": [0.0, 1.0, 0.0, 0.0]},
                        {"index": 0, "embedding": [1.0, 0.0, 0.0, 0.0]},
                    ],
                    "usage": {"total_tokens": 18},
                },
            )

    monkeypatch.setattr("app.modules.documents.embeddings.httpx.Client", FakeClient)
    monkeypatch.setattr("app.modules.documents.embeddings.time.sleep", lambda s: None)

    provider = OpenAIEmbeddingProvider(api_key="sk-test-key", model="text-embedding-3-small", dimensions=4)
    res = provider.embed_texts(["first", "second"])
    assert calls["count"] == 2
    assert res.provider == "openai"
    assert res.model == "text-embedding-3-small"
    assert res.dimensions == 4
    assert res.total_tokens == 18
    # Sorted by index 0 then 1
    assert res.vectors == [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]


def test_gemini_embedding_provider_mocked_and_failure(monkeypatch):
    class FakeResponse:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, headers=None, json=None):
            assert headers["x-goog-api-key"] == "gem-test-key"
            assert "batchEmbedContents" in url
            return FakeResponse(
                200,
                {
                    "embeddings": [
                        {"values": [0.6, 0.8, 0.0]},
                        {"values": [0.0, 0.0, 1.0]},
                    ]
                },
            )

    monkeypatch.setattr("app.modules.documents.embeddings.httpx.Client", FakeClient)
    provider = GeminiEmbeddingProvider(api_key="gem-test-key", model="text-embedding-004", dimensions=3)
    res = provider.embed_texts(["alpha", "beta"])
    assert res.provider == "gemini"
    assert res.dimensions == 3
    assert len(res.vectors) == 2

    # Missing API key fails cleanly without leaking secrets
    bad_provider = GeminiEmbeddingProvider(api_key="")
    with pytest.raises(EmbeddingProviderError, match="not configured"):
        bad_provider.embed_texts(["hello"])


def test_embedding_dimension_and_value_validation():
    # Mismatched dimension
    with pytest.raises(EmbeddingProviderError, match="dimension mismatch"):
        validate_embedding_vectors([[0.1, 0.2]], expected_count=1, expected_dim=4, provider="openai")

    # Empty vector
    with pytest.raises(EmbeddingProviderError, match="empty"):
        validate_embedding_vectors([[]], expected_count=1, expected_dim=None, provider="openai")

    # Non-finite NaN
    with pytest.raises(EmbeddingProviderError, match="non-finite"):
        validate_embedding_vectors([[0.1, math.nan]], expected_count=1, expected_dim=2, provider="openai")


class SemanticConceptEmbeddingProvider(EmbeddingProvider):
    """Simulates genuine semantic vectors where synonyms map closely without shared keywords."""

    name = "openai"
    model = "text-embedding-3-small"
    dimensions = 4

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        vectors = []
        for t in texts:
            low = t.lower()
            # Concept A: database indexing / B-tree lookup (synonyms without overlap)
            if any(k in low for k in ("b-tree", "relational index", "fast lookup", "query speed")):
                vectors.append([0.95, 0.30, 0.0, 0.0])
            # Concept B: concurrency / mutex / deadlock
            elif any(k in low for k in ("deadlock", "mutex", "thread synchronization")):
                vectors.append([0.0, 0.0, 0.95, 0.30])
            else:
                vectors.append([0.0, 0.0, 0.0, 1.0])
        return EmbeddingBatchResult(
            vectors=vectors,
            provider=self.name,
            model=self.model,
            dimensions=self.dimensions,
        )


def test_semantic_retrieval_ranking_threshold_isolation_and_reembed(semantic_env, monkeypatch):
    client, SessionLocal = semantic_env
    h1 = register_user(client, "rag_owner@example.com")
    h2 = register_user(client, "rag_other@example.com")

    class FakeLLM(LLMProvider):
        name = "gemini"
        model = "gemini-2.5-flash"

        def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
            # Verify retrieved context is wrapped as untrusted source_context
            assert "<source_context>" in user_prompt or "<document_pages>" in user_prompt
            return LLMResult(
                raw_text=json.dumps(
                    {
                        "questions": [
                            {
                                "title": "B-Tree Lookup Speed",
                                "prompt": "Why does a relational index accelerate range queries?",
                                "question_type": "mcq",
                                "difficulty": "medium",
                                "options": [
                                    {"id": "a", "text": "Balanced tree reduces disk page reads"},
                                    {"id": "b", "text": "It disables ACID transactions"},
                                ],
                                "correct_answer": {"option_id": "a"},
                                "explanation": "B-Tree keeps sorted keys in balanced pages.",
                                "marks": 2,
                                "estimated_time_seconds": 60,
                            }
                        ]
                    }
                ),
                provider=self.name,
                model=self.model,
                prompt_tokens=80,
                completion_tokens=100,
                total_tokens=180,
                estimated_cost_usd=0.0001,
            )

    monkeypatch.setattr("app.modules.documents.service.get_llm_provider", lambda name=None: FakeLLM())
    monkeypatch.setattr(
        "app.modules.documents.rag.get_embedding_provider",
        lambda provider_name=None: SemanticConceptEmbeddingProvider(),
    )

    # Upload document with two distinct semantic concepts
    content = (
        "Page 1: B-Tree structures optimize disk seeks in PostgreSQL.\n\n"
        + ("A" * 700)
        + "\n\nMutex locks prevent race conditions but can cause thread synchronization issues."
    ).encode("utf-8")

    up = client.post(
        "/api/v1/documents/upload",
        files={"file": ("db_and_os.txt", content, "text/plain")},
        headers=h1,
    )
    assert up.status_code == 202
    doc_id = uuid.UUID(up.json()["id"])

    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        assert doc is not None

        # Empty query returns []
        assert retrieve_relevant_chunks(db, user_id=doc.user_id, query="   ") == []

        # Query uses semantic synonym ("fast lookup" / "query speed") with zero keyword overlap with "B-Tree"
        hits = retrieve_relevant_chunks(
            db,
            user_id=doc.user_id,
            query="How to improve query speed with fast lookup?",
            top_k=2,
            min_similarity=0.80,
        )
        assert len(hits) == 1
        assert "B-Tree" in hits[0].content
        assert hits[0].page_number == 1

        # High similarity threshold filters out everything if unattainable
        assert (
            retrieve_relevant_chunks(
                db,
                user_id=doc.user_id,
                query="unrelated quantum physics",
                min_similarity=0.90,
            )
            == []
        )

        # User-level isolation: user 2 cannot retrieve user 1's chunks
        u2_id = uuid.uuid4()
        assert (
            retrieve_relevant_chunks(
                db,
                user_id=u2_id,
                query="fast lookup",
                min_similarity=0.10,
            )
            == []
        )

        # Simulate unindexed/legacy chunk (provider=NULL) + safe re-embed
        chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all()
        for ch in chunks:
            ch.embedding_provider = None
            ch.embedding_model = None
            ch.embedding_dimensions = None
            db.add(ch)
        db.commit()

        # Without valid embeddings, retrieval returns []
        assert retrieve_relevant_chunks(db, user_id=doc.user_id, query="fast lookup") == []

    # Re-embed endpoint restores real semantic embeddings without deleting document/chunks
    re_res = client.post(f"/api/v1/documents/{doc_id}/reembed", headers=h1)
    assert re_res.status_code == 200
    assert client.post(f"/api/v1/documents/{doc_id}/reembed", headers=h2).status_code == 403

    # Retry pipeline from processing does not duplicate chunks
    with SessionLocal() as db:
        doc = db.get(Document, doc_id)
        assert doc is not None
        before_count = len(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all())
        doc.status = "processing"
        db.add(doc)
        db.commit()
        process_document_pipeline(doc_id, db=db)
        after_count = len(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all())
        assert before_count == after_count

    # RAG-grounded question generation
    topic_id = client.get("/api/v1/topics", headers=h1).json()[0]["id"]
    sim_res = client.post(
        f"/api/v1/documents/{doc_id}/generate-similar",
        json={"query": "fast lookup query speed", "topic_id": topic_id, "question_count": 1},
        headers=h1,
    )
    assert sim_res.status_code == 200
    job = sim_res.json()
    assert job["status"] == "completed"
    assert job["prompt_config"]["rag_pages"] == [1]
