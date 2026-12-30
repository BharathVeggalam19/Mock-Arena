import json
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
    EmbeddingProviderError,
    get_embedding_provider,
)
from app.modules.documents.models import DocumentChunk
from app.modules.documents.rag import retrieve_relevant_chunks
from app.modules.documents.vector_store import get_chroma_collection, reset_chroma_client


@pytest.fixture()
def chroma_local_env(tmp_path, monkeypatch):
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

    persist_dir = tmp_path / "chroma_persist"
    monkeypatch.setattr(settings, "DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(settings, "CHROMA_MODE", "persistent")
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIRECTORY", str(persist_dir))
    monkeypatch.setattr(settings, "CHROMA_COLLECTION_NAME", f"test_col_{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "local")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSIONS", 384)
    reset_chroma_client()

    monkeypatch.setattr("app.modules.documents.service.SessionLocal", TestingSessionLocal)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal, persist_dir
    app.dependency_overrides.clear()
    reset_chroma_client()


def register_user(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Chroma User", "password": "StrongPassword123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_chromadb_end_to_end_local_embeddings_persistence_and_deletion(chroma_local_env, monkeypatch):
    client, SessionLocal, _ = chroma_local_env
    h1 = register_user(client, "chroma_owner@example.com")
    h2 = register_user(client, "chroma_other@example.com")

    class FakeLLM(LLMProvider):
        name = "gemini"
        model = "gemini-2.5-flash"

        def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
            return LLMResult(
                raw_text=json.dumps({"questions": []}),
                provider=self.name,
                model=self.model,
                prompt_tokens=10,
                completion_tokens=10,
                total_tokens=20,
                estimated_cost_usd=0.0,
            )

    monkeypatch.setattr("app.modules.documents.service.get_llm_provider", lambda name=None: FakeLLM())

    # Uses real local all-MiniLM-L6-v2 (384-d) with no API keys
    content = (
        "PostgreSQL B-Tree indexes accelerate range queries and sorted lookups in relational databases.\n\n"
        + ("Filler context. " * 60)
        + "\n\nOperating system deadlocks occur when processes hold locks in a circular wait."
    ).encode("utf-8")

    up = client.post(
        "/api/v1/documents/upload",
        files={"file": ("systems_notes.txt", content, "text/plain")},
        headers=h1,
    )
    assert up.status_code == 202
    doc_id = uuid.UUID(up.json()["id"])

    st = client.get(f"/api/v1/documents/{doc_id}/status", headers=h1).json()
    assert st["status"] == "completed"

    # 1. Verify stored vectors in ChromaDB actually have 384 dimensions and are NOT stored on PG model
    col = get_chroma_collection()
    stored = col.get(where={"document_id": str(doc_id)}, include=["embeddings", "metadatas"])
    assert len(stored["ids"]) >= 2
    assert len(stored["embeddings"][0]) == 384
    assert stored["metadatas"][0]["embedding_provider"] == "local"
    assert stored["metadatas"][0]["embedding_model"] == "all-MiniLM-L6-v2"
    assert stored["metadatas"][0]["embedding_dimensions"] == 384

    # 2. Semantic search retrieves relevant B-Tree chunk (even with paraphrased query)
    with SessionLocal() as db:
        owner_chunk = db.scalar(select(DocumentChunk).where(DocumentChunk.document_id == doc_id))
        assert owner_chunk is not None
        assert not hasattr(owner_chunk, "embedding")
        user1_id = owner_chunk.user_id

        hits = retrieve_relevant_chunks(
            db,
            user_id=user1_id,
            query="How do relational database indexes speed up SQL queries?",
            top_k=2,
            min_similarity=0.20,
        )
        assert len(hits) >= 1
        assert "B-Tree" in hits[0].content
        assert hits[0].page_number == 1

    # 3. Simulate client restart / reinitialization and verify persistence
    reset_chroma_client()
    with SessionLocal() as db:
        persisted_hits = retrieve_relevant_chunks(
            db,
            user_id=user1_id,
            query="circular wait process lock deadlock",
            top_k=2,
            min_similarity=0.20,
        )
        assert len(persisted_hits) >= 1
        assert any("deadlock" in h.content.lower() for h in persisted_hits)

        # 4. User isolation: another user gets 0 hits
        other_id = uuid.uuid4()
        assert (
            retrieve_relevant_chunks(
                db,
                user_id=other_id,
                query="PostgreSQL B-Tree",
                min_similarity=0.10,
            )
            == []
        )

    # 5. Document deletion cleans up ChromaDB vectors
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=h2).status_code == 403
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=h1).status_code == 204
    after_del = get_chroma_collection().get(where={"document_id": str(doc_id)})
    assert len(after_del["ids"]) == 0


def test_incompatible_and_missing_embedding_config_errors(monkeypatch):
    # Unsupported provider raises clear error
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "unsupported_xyz")
    with pytest.raises(EmbeddingProviderError, match="Unsupported embedding provider"):
        get_embedding_provider()

    # Incompatible dimension config (e.g., 768 requested for 384-d all-MiniLM-L6-v2) fails clearly
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "local")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSIONS", 768)
    provider = get_embedding_provider("local")
    with pytest.raises(EmbeddingProviderError, match="dimension mismatch"):
        provider.embed_texts(["test dimension mismatch"])

