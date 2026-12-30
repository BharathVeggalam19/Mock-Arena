import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.modules.code.sandbox import SandboxCaseInput, run_code_against_cases


@pytest.fixture()
def batch2_env():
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

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.clear()


def register_user(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Batch2 User", "password": "StrongPassword123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_question_deletion_blocked_when_referenced_by_assessment(batch2_env):
    client, _ = batch2_env
    headers = register_user(client, "qdel@example.com")
    topic_id = client.get("/api/v1/topics", headers=headers).json()[0]["id"]

    q1 = client.post(
        "/api/v1/questions",
        json={
            "topic_id": topic_id,
            "question_type": "mcq",
            "difficulty": "easy",
            "title": "Referenced Question",
            "prompt": "What is 2 + 2?",
            "options": [{"id": "a", "text": "3"}, {"id": "b", "text": "4"}],
            "correct_answer": {"option_id": "b"},
            "marks": 5,
        },
        headers=headers,
    ).json()

    q_free = client.post(
        "/api/v1/questions",
        json={
            "topic_id": topic_id,
            "question_type": "mcq",
            "difficulty": "easy",
            "title": "Unreferenced Question",
            "prompt": "What is 1 + 1?",
            "options": [{"id": "a", "text": "2"}, {"id": "b", "text": "3"}],
            "correct_answer": {"option_id": "a"},
            "marks": 2,
        },
        headers=headers,
    ).json()

    # Create assessment referencing q1 only (via type/difficulty filter or 1-question selection)
    # Delete q_free first (unreferenced -> 204), then create assessment on q1
    assert client.delete(f"/api/v1/questions/{q_free['id']}", headers=headers).status_code == 204

    assess = client.post(
        "/api/v1/assessments",
        json={
            "title": "Integrity Test",
            "question_count": 1,
            "duration_minutes": 10,
            "difficulty": "mixed",
            "topic_ids": [],
            "question_types": ["mcq"],
            "randomize_questions": False,
        },
        headers=headers,
    ).json()

    # Attempting to delete referenced question must return 409 Conflict
    del_res = client.delete(f"/api/v1/questions/{q1['id']}", headers=headers)
    assert del_res.status_code == 409
    assert "referenced" in del_res.json()["detail"].lower()

    # Assessment question_count and total_marks remain intact
    detail = client.get(f"/api/v1/assessments/{assess['id']}", headers=headers).json()
    assert detail["question_count"] == 1
    assert detail["total_marks"] == 5


def test_list_assessments_avoids_n_plus_1_queries(batch2_env):
    client, engine = batch2_env
    headers = register_user(client, "nplus1@example.com")
    topic_id = client.get("/api/v1/topics", headers=headers).json()[0]["id"]

    client.post(
        "/api/v1/questions",
        json={
            "topic_id": topic_id,
            "question_type": "mcq",
            "difficulty": "easy",
            "title": "Sample Q",
            "prompt": "Pick option A.",
            "options": [{"id": "a", "text": "A"}, {"id": "b", "text": "B"}],
            "correct_answer": {"option_id": "a"},
            "marks": 1,
        },
        headers=headers,
    )

    # Create 6 assessments and start attempts for each
    for i in range(6):
        a = client.post(
            "/api/v1/assessments",
            json={
                "title": f"Assessment {i}",
                "question_count": 1,
                "duration_minutes": 10,
                "difficulty": "mixed",
                "topic_ids": [],
                "question_types": [],
                "randomize_questions": False,
            },
            headers=headers,
        ).json()
        client.post(f"/api/v1/assessments/{a['id']}/start", headers=headers)

    select_queries: list[str] = []

    def count_selects(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            select_queries.append(statement)

    event.listen(engine, "before_cursor_execute", count_selects)
    try:
        res = client.get("/api/v1/assessments", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 6
        assert all(item["latest_attempt_status"] == "in_progress" for item in data)
    finally:
        event.remove(engine, "before_cursor_execute", count_selects)

    # Constant query count: auth user lookup + assessments SELECT + 1 batched window SELECT = 3
    assert len(select_queries) <= 3, f"Expected <= 3 SELECTs, got {len(select_queries)}"


def test_batched_docker_execution_single_container_and_security(monkeypatch):
    docker_run_calls: list[list[str]] = []
    cleanup_calls: list[str] = []

    class FakeCompleted:
        def __init__(self, returncode=0, stdout="", stderr=""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def fake_run_success(args, **kwargs):
        if args[:2] == ["docker", "run"]:
            docker_run_calls.append(args)
            return FakeCompleted(
                returncode=0,
                stdout=json.dumps(
                    {
                        "results": [
                            {"returncode": 0, "stdout": "5\n", "stderr": "", "elapsed_ms": 8, "memory_kb": 1024, "timed_out": False},
                            {"returncode": 0, "stdout": "10\n", "stderr": "", "elapsed_ms": 7, "memory_kb": 1024, "timed_out": False},
                            {"returncode": 0, "stdout": "20\n", "stderr": "", "elapsed_ms": 6, "memory_kb": 1024, "timed_out": False},
                        ]
                    }
                ),
            )
        if args[:3] == ["docker", "rm", "-f"]:
            cleanup_calls.append(args[3])
            return FakeCompleted()
        return FakeCompleted()

    monkeypatch.setattr("app.modules.code.sandbox.subprocess.run", fake_run_success)

    cases = [
        SandboxCaseInput(case_id="v1", stdin="2 3", expected_output="5", is_hidden=False),
        SandboxCaseInput(case_id="h1", stdin="4 6", expected_output="10", is_hidden=True),
        SandboxCaseInput(case_id="h2", stdin="12 8", expected_output="20", is_hidden=True),
    ]
    res = run_code_against_cases(source_code="print(sum(map(int, input().split())))", cases=cases)

    assert res.status == "accepted"
    assert res.passed_count == 3
    assert res.total_count == 3
    # Batched: ONLY 1 docker run and 1 cleanup for all 3 test cases
    assert len(docker_run_calls) == 1
    assert len(cleanup_calls) == 1

    # Verify strict security flags
    cmd = docker_run_calls[0]
    assert "--network" in cmd and "none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--security-opt" in cmd and "no-new-privileges" in cmd
    assert "--user" in cmd and "65534:65534" in cmd

    # Hidden test cases must not expose stdout or expected_output
    hidden_items = [c for c in res.case_results if c.is_hidden]
    assert len(hidden_items) == 2
    assert all(c.stdout == "" and c.expected_output is None for c in hidden_items)

    # Timeout in batch
    def fake_run_timeout(args, **kwargs):
        if args[:2] == ["docker", "run"]:
            import subprocess
            raise subprocess.TimeoutExpired(cmd=args, timeout=10)
        return FakeCompleted()

    monkeypatch.setattr("app.modules.code.sandbox.subprocess.run", fake_run_timeout)
    tle = run_code_against_cases(source_code="while True: pass", cases=cases)
    assert tle.status == "time_limit_exceeded"

    # Memory exhaustion (OOM exit code 137) in batch
    def fake_run_oom(args, **kwargs):
        if args[:2] == ["docker", "run"]:
            return FakeCompleted(returncode=137, stdout="", stderr="Killed")
        return FakeCompleted()

    monkeypatch.setattr("app.modules.code.sandbox.subprocess.run", fake_run_oom)
    mle = run_code_against_cases(source_code="x = [0] * 10**9", cases=cases)
    assert mle.status == "memory_limit_exceeded"
