import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.database import Base, get_db
from app.main import app
from app.modules.ai.providers import LLMProvider, LLMResult
from app.modules.documents.embeddings import EmbeddingBatchResult, EmbeddingProvider
from app.modules.documents.models import Document, DocumentChunk
from app.modules.documents.service import process_document_pipeline
from app.modules.documents.vector_store import reset_chroma_client


class _Batch1FakeEmb(EmbeddingProvider):
    name = "gemini"
    model = "text-embedding-004"
    dimensions = 4

    def embed_texts(self, texts: list[str]) -> EmbeddingBatchResult:
        return EmbeddingBatchResult(
            vectors=[[0.5, 0.5, 0.5, 0.5] for _ in texts],
            provider=self.name,
            model=self.model,
            dimensions=self.dimensions,
        )


@pytest.fixture()
def batch1_env(tmp_path, monkeypatch):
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

    monkeypatch.setattr("app.core.config.settings.DOCUMENT_STORAGE_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr("app.core.config.settings.CHROMA_MODE", "persistent")
    monkeypatch.setattr("app.core.config.settings.CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma"))
    reset_chroma_client()
    monkeypatch.setattr("app.modules.documents.service.SessionLocal", TestingSessionLocal)
    monkeypatch.setattr("app.modules.code.service.SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(
        "app.modules.documents.rag.get_embedding_provider",
        lambda provider_name=None: _Batch1FakeEmb(),
    )
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()
    reset_chroma_client()


def test_production_secret_key_validation(monkeypatch):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    # Default secret rejected in production
    with pytest.raises(ValueError, match="Unsafe SECRET_KEY"):
        Settings(ENVIRONMENT="production", _env_file=None)

    # Short secret rejected in production
    with pytest.raises(ValueError, match="Unsafe SECRET_KEY"):
        Settings(ENVIRONMENT="production", SECRET_KEY="too-short-secret", _env_file=None)

    # Strong >= 32 char secret accepted in production
    prod_ok = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="a-very-strong-production-secret-key-with-over-32-chars",
        _env_file=None,
    )
    assert prod_ok.ENVIRONMENT == "production"

    # Local development still works with default
    dev_ok = Settings(ENVIRONMENT="development", _env_file=None)
    assert dev_ok.ENVIRONMENT == "development"


def test_refresh_token_rotation_reuse_detection_and_logout(batch1_env):
    client, _ = batch1_env
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "rot@example.com", "full_name": "Rotator", "password": "StrongPassword123"},
    )
    assert reg.status_code == 201
    rt1 = reg.json()["refresh_token"]

    # Rotate rt1 -> rt2
    r1 = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
    assert r1.status_code == 200
    rt2 = r1.json()["refresh_token"]
    assert rt2 != rt1

    # Replaying rotated rt1 triggers reuse detection and revokes rt2 as well
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
    assert replay.status_code == 401

    rt2_after_replay = client.post("/api/v1/auth/refresh", json={"refresh_token": rt2})
    assert rt2_after_replay.status_code == 401

    # Login again and test explicit /auth/logout revocation
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "rot@example.com", "password": "StrongPassword123"},
    )
    assert login.status_code == 200
    rt3 = login.json()["refresh_token"]

    out = client.post("/api/v1/auth/logout", json={"refresh_token": rt3})
    assert out.status_code == 204

    after_logout = client.post("/api/v1/auth/refresh", json={"refresh_token": rt3})
    assert after_logout.status_code == 401


def test_document_retry_from_processing_without_duplicate_chunks(batch1_env, monkeypatch):
    client, SessionLocal = batch1_env
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "docretry@example.com", "full_name": "Retry User", "password": "StrongPassword123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    class FakeLLM(LLMProvider):
        name = "gemini"
        model = "gemini-2.5-flash"

        def __init__(self, should_fail: bool):
            self.should_fail = should_fail

        def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
            if self.should_fail:
                raise ValueError("Simulated mid-pipeline LLM failure")
            return LLMResult(
                raw_text=json.dumps({"questions": []}),
                provider=self.name,
                model=self.model,
                prompt_tokens=10,
                completion_tokens=10,
                total_tokens=20,
                estimated_cost_usd=0.0,
            )

    # First run fails at step 3 after inserting chunks
    monkeypatch.setattr("app.modules.documents.service.get_llm_provider", lambda name=None: FakeLLM(True))
    up = client.post(
        "/api/v1/documents/upload",
        files={"file": ("retry.txt", b"Q1: Explain TCP three-way handshake in detail.", "text/plain")},
        headers=headers,
    )
    assert up.status_code == 202
    doc_id = uuid.UUID(up.json()["id"])

    with SessionLocal() as db:
        chunks_after_fail = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all()
        assert len(chunks_after_fail) == 1
        # Simulate worker crash leaving status == "processing"
        doc_row = db.get(Document, doc_id)
        assert doc_row is not None
        doc_row.status = "processing"
        db.add(doc_row)
        db.commit()

    # Retry succeeds and must NOT duplicate chunks
    monkeypatch.setattr("app.modules.documents.service.get_llm_provider", lambda name=None: FakeLLM(False))
    with SessionLocal() as db:
        process_document_pipeline(doc_id, db=db)
        doc_row = db.get(Document, doc_id)
        assert doc_row is not None and doc_row.status == "completed"
        chunks_after_retry = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc_id)).all()
        assert len(chunks_after_retry) == 1


@pytest.mark.parametrize(
    "passed_cases,total_cases,max_marks,expected_marks",
    [
        (1, 2, 5, 2.5),
        (1, 10, 5, 0.5),
    ],
)
def test_fractional_coding_partial_marks_preserved(
    batch1_env, monkeypatch, passed_cases, total_cases, max_marks, expected_marks
):
    client, _ = batch1_env
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": f"frac_{total_cases}@example.com", "full_name": "Frac", "password": "StrongPassword123"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    topic_id = client.get("/api/v1/topics", headers=headers).json()[0]["id"]

    visible = [{"input": str(i), "expected_output": str(i)} for i in range(total_cases)]
    q = client.post(
        "/api/v1/questions",
        json={
            "topic_id": topic_id,
            "question_type": "coding",
            "difficulty": "medium",
            "title": "Fractional Scoring",
            "prompt": "Echo input",
            "correct_answer": {"expected_answer": "print(input())"},
            "marks": max_marks,
            "coding_metadata": {"visible_test_cases": visible, "hidden_test_cases": []},
        },
        headers=headers,
    ).json()

    assess = client.post(
        "/api/v1/assessments",
        json={
            "title": "Fractional Assessment",
            "question_count": 1,
            "duration_minutes": 10,
            "difficulty": "mixed",
            "topic_ids": [],
            "question_types": ["coding"],
            "randomize_questions": False,
        },
        headers=headers,
    ).json()
    attempt_id = client.post(f"/api/v1/assessments/{assess['id']}/start", headers=headers).json()["id"]

    def mock_docker(source_code, stdin_data, **kw):
        idx = int(stdin_data.strip())
        out = str(idx) if idx < passed_cases else "wrong"
        return {"returncode": 0, "stdout": f"{out}\n", "stderr": "", "elapsed_ms": 5, "memory_kb": 512, "timed_out": False}

    monkeypatch.setattr("app.modules.code.sandbox.execute_python_in_docker", mock_docker)
    monkeypatch.setattr("app.modules.code.service.execute_python_in_docker", mock_docker)

    sub = client.post(
        "/api/v1/code/submit",
        json={"question_id": q["id"], "attempt_id": attempt_id, "source_code": "print(input())"},
        headers=headers,
    )
    assert sub.status_code == 202

    result = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=headers)
    assert result.status_code == 200
    data = result.json()
    assert data["obtained_marks"] == expected_marks
    assert data["breakdown"][0]["marks_awarded"] == expected_marks
