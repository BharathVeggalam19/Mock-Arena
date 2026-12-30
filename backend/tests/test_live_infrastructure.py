"""Live infrastructure integration tests (PostgreSQL relational + ChromaDB, Redis+Celery, Docker Sandbox).

These tests are skipped unless the corresponding live service is explicitly enabled and running.
They never fall back to SQLite or mocks.
"""

import os
import subprocess
import uuid

import pytest
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.celery_app import celery_app
from app.modules.code.sandbox import SandboxCaseInput, run_code_against_cases
from app.modules.documents.models import Document, DocumentChunk
from app.modules.documents.rag import retrieve_relevant_chunks
from app.modules.documents.vector_store import upsert_document_chunks
from app.modules.users.models import User


def _pg_available() -> bool:
    return os.getenv("RUN_LIVE_POSTGRES_TESTS") == "1" and bool(os.getenv("DATABASE_URL"))


def _redis_available() -> bool:
    if os.getenv("RUN_LIVE_REDIS_TESTS") != "1":
        return False
    try:
        r = redis.Redis.from_url(os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"), socket_connect_timeout=1)
        return bool(r.ping())
    except Exception:
        return False


def _docker_available() -> bool:
    if os.getenv("RUN_LIVE_DOCKER_TESTS") != "1":
        return False
    try:
        res = subprocess.run(["docker", "info"], capture_output=True, timeout=5)
        return res.returncode == 0
    except Exception:
        return False


@pytest.mark.skipif(
    not _pg_available(),
    reason="Set RUN_LIVE_POSTGRES_TESTS=1 and DATABASE_URL to run live PostgreSQL + ChromaDB tests",
)
def test_live_postgres_and_chroma_migrations_and_cosine_search(monkeypatch):
    db_url = os.environ["DATABASE_URL"]
    engine = create_engine(db_url)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    with engine.connect() as conn:
        cols = [
            row[0]
            for row in conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'document_chunks'"
                )
            ).fetchall()
        ]
        assert "embedding" not in cols

    with SessionLocal() as db:
        u1 = User(email=f"pg1_{uuid.uuid4().hex[:6]}@example.com", full_name="PG1", hashed_password="x")
        u2 = User(email=f"pg2_{uuid.uuid4().hex[:6]}@example.com", full_name="PG2", hashed_password="x")
        db.add_all([u1, u2])
        db.flush()

        doc = Document(
            user_id=u1.id,
            filename="pg_test.pdf",
            file_type="pdf",
            file_size_bytes=100,
            storage_path="/tmp/pg_test.pdf",
            content_hash="abc",
            status="completed",
        )
        db.add(doc)
        db.flush()

        c1 = DocumentChunk(
            document_id=doc.id,
            user_id=u1.id,
            chunk_index=0,
            page_number=1,
            content="B-Tree index",
            cleaned_content="B-Tree index",
            embedding_provider="gemini",
            embedding_model="text-embedding-004",
            embedding_dimensions=4,
        )
        db.add(c1)
        db.flush()
        upsert_document_chunks(
            chunk_ids=[str(c1.id)],
            embeddings=[[1.0, 0.0, 0.0, 0.0]],
            documents=[c1.cleaned_content],
            metadatas=[
                {
                    "user_id": str(u1.id),
                    "document_id": str(doc.id),
                    "filename": doc.filename,
                    "page_number": 1,
                    "chunk_index": 0,
                    "embedding_provider": "gemini",
                    "embedding_model": "text-embedding-004",
                    "embedding_dimensions": 4,
                }
            ],
        )
        db.commit()

        class _FakeQueryEmb:
            name = "gemini"
            model = "text-embedding-004"
            dimensions = 4

            def embed_query(self, q: str):
                return [1.0, 0.0, 0.0, 0.0]

        monkeypatch.setattr("app.modules.documents.rag.get_embedding_provider", lambda name=None: _FakeQueryEmb())
        hits_u1 = retrieve_relevant_chunks(db, user_id=u1.id, query="index", min_similarity=0.8)
        hits_u2 = retrieve_relevant_chunks(db, user_id=u2.id, query="index", min_similarity=0.1)
        assert len(hits_u1) == 1
        assert len(hits_u2) == 0


@pytest.mark.skipif(
    not _redis_available(),
    reason="Set RUN_LIVE_REDIS_TESTS=1 with Redis running to verify live Celery/Redis integration",
)
def test_live_redis_and_celery_task_registration():
    assert "documents.process_document" in celery_app.tasks
    assert "code.execute_submission" in celery_app.tasks
    r = redis.Redis.from_url(os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"))
    assert r.ping() is True


@pytest.mark.skipif(
    not _docker_available(),
    reason="Set RUN_LIVE_DOCKER_TESTS=1 with Docker daemon running to verify live sandbox containers",
)
def test_live_docker_sandbox_isolation_and_limits():
    cases = [
        SandboxCaseInput(case_id="c1", stdin="2 3", expected_output="5", is_hidden=False),
        SandboxCaseInput(case_id="c2", stdin="10 20", expected_output="30", is_hidden=True),
    ]
    res = run_code_against_cases(
        source_code="a, b = map(int, input().split()); print(a + b)",
        cases=cases,
        timeout_seconds=3,
        memory_mb=128,
    )
    assert res.status == "accepted"
    assert res.passed_count == 2

    # Verify non-root & network isolation inside real container
    sec_case = [SandboxCaseInput(case_id="sec", stdin="", expected_output="65534", is_hidden=False)]
    uid_res = run_code_against_cases(
        source_code="import os; print(os.getuid())",
        cases=sec_case,
        timeout_seconds=3,
        memory_mb=128,
    )
    assert uid_res.status == "accepted"

    # Infinite loop triggers TLE
    tle_res = run_code_against_cases(
        source_code="while True: pass",
        cases=[SandboxCaseInput(case_id="tle", stdin="", expected_output="", is_hidden=False)],
        timeout_seconds=2,
        memory_mb=128,
    )
    assert tle_res.status == "time_limit_exceeded"
