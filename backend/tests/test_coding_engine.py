from datetime import datetime, timedelta, timezone
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.modules.assessments.models import Attempt
from app.modules.code.sandbox import build_docker_run_command, execute_python_in_docker
from app.modules.code.service import execute_code_submission
from app.modules.code.tasks import execute_code_submission_task


@pytest.fixture()
def code_test_env(monkeypatch):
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

    monkeypatch.setattr("app.modules.code.service.SessionLocal", TestingSessionLocal)
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()


def register_user(client: TestClient, email: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Coder", "password": "StrongPassword123"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def create_coding_question(client: TestClient, headers: dict[str, str]) -> str:
    topic_id = client.get("/api/v1/topics", headers=headers).json()[0]["id"]
    res = client.post(
        "/api/v1/questions",
        json={
            "topic_id": topic_id,
            "question_type": "coding",
            "difficulty": "medium",
            "title": "Sum Two Numbers",
            "prompt": "Read two integers from stdin and print their sum.",
            "correct_answer": {"expected_answer": "a, b = map(int, input().split()); print(a + b)"},
            "marks": 10,
            "coding_metadata": {
                "problem_description": "Given two integers on one line, output their sum.",
                "input_format": "Two space-separated integers a and b.",
                "output_format": "Single integer a + b.",
                "constraints": "-10^9 <= a, b <= 10^9",
                "examples": [{"input": "2 3", "output": "5", "explanation": "2 + 3 = 5"}],
                "starter_code": "a, b = map(int, input().split())\nprint(a + b)\n",
                "function_signature": "def solve():",
                "visible_test_cases": [{"input": "2 3", "expected_output": "5"}],
                "hidden_test_cases": [{"input": "10 -4", "expected_output": "6"}],
                "time_limit_seconds": 3,
                "memory_limit_mb": 128,
            },
        },
        headers=headers,
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_docker_sandbox_command_security_and_cleanup(monkeypatch):
    cmd = build_docker_run_command(
        container_name="mockai-test-123",
        encoded_payload="e30=",
        memory_mb=128,
        cpu_limit="0.5",
        pids_limit=32,
        image="mockai-python-sandbox:latest",
    )
    assert "--network" in cmd and "none" in cmd
    assert "--read-only" in cmd
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--security-opt" in cmd and "no-new-privileges" in cmd
    assert "--user" in cmd and "65534:65534" in cmd
    assert "--memory" in cmd and "128m" in cmd
    assert "--pids-limit" in cmd and "32" in cmd
    assert "/var/run/docker.sock" not in " ".join(cmd)

    cleaned = []

    class FakeCompleted:
        returncode = 0
        stdout = '{"returncode": 0, "stdout": "5\\n", "stderr": "", "elapsed_ms": 12, "memory_kb": 1024, "timed_out": false}'
        stderr = ""

    def fake_run(args, **kwargs):
        if args[:3] == ["docker", "rm", "-f"]:
            cleaned.append(args[3])
            return FakeCompleted()
        return FakeCompleted()

    monkeypatch.setattr("app.modules.code.sandbox.subprocess.run", fake_run)
    out = execute_python_in_docker(
        source_code="print(5)", stdin_data="", timeout_seconds=3, memory_mb=128
    )
    assert out["stdout"] == "5\n"
    assert len(cleaned) == 1 and cleaned[0].startswith("mockai-sandbox-")


def test_hidden_testcase_protection_and_authorization(code_test_env):
    client, _ = code_test_env
    h1 = register_user(client, "c_owner@example.com")
    h2 = register_user(client, "c_other@example.com")
    qid = create_coding_question(client, h1)

    # Public endpoint hides hidden_test_cases and only exposes count
    pub = client.get(f"/api/v1/code/questions/{qid}", headers=h1)
    assert pub.status_code == 200
    data = pub.json()
    assert len(data["visible_test_cases"]) == 1
    assert data["hidden_test_cases_count"] == 1
    assert "hidden_test_cases" not in data

    # Unauthorized user cannot access or submit
    assert client.get(f"/api/v1/code/questions/{qid}", headers=h2).status_code == 403
    assert (
        client.post(
            "/api/v1/code/submit",
            json={"question_id": qid, "source_code": "print(5)"},
            headers=h2,
        ).status_code
        == 403
    )


def test_execution_statuses_partial_scoring_and_expiry(code_test_env, monkeypatch):
    client, SessionLocal = code_test_env
    h1 = register_user(client, "runner@example.com")
    qid = create_coding_question(client, h1)

    # Create assessment with this coding question
    assess = client.post(
        "/api/v1/assessments",
        json={
            "title": "Coding Assessment",
            "question_count": 1,
            "duration_minutes": 15,
            "difficulty": "mixed",
            "topic_ids": [],
            "question_types": ["coding"],
            "randomize_questions": False,
        },
        headers=h1,
    ).json()
    attempt = client.post(f"/api/v1/assessments/{assess['id']}/start", headers=h1).json()
    attempt_id = attempt["id"]

    # 1. Partial scoring (1 visible passes, 1 hidden fails -> 5/10 marks)
    def mock_partial(source_code, stdin_data, timeout_seconds, memory_mb):
        if stdin_data.strip() == "2 3":
            return {"returncode": 0, "stdout": "5\n", "stderr": "", "elapsed_ms": 15, "memory_kb": 1200, "timed_out": False}
        return {"returncode": 0, "stdout": "999\n", "stderr": "", "elapsed_ms": 15, "memory_kb": 1200, "timed_out": False}

    def patch_docker(fn):
        monkeypatch.setattr("app.modules.code.sandbox.execute_python_in_docker", fn)
        monkeypatch.setattr("app.modules.code.service.execute_python_in_docker", fn)

    patch_docker(mock_partial)
    sub_res = client.post(
        "/api/v1/code/submit",
        json={"question_id": qid, "attempt_id": attempt_id, "source_code": "print(5)"},
        headers=h1,
    )
    assert sub_res.status_code == 202
    sub_id = sub_res.json()["id"]

    st = client.get(f"/api/v1/code/submissions/{sub_id}", headers=h1).json()
    assert st["status"] == "wrong_answer"
    assert st["passed_test_cases"] == 1
    assert st["total_test_cases"] == 2
    assert st["marks_awarded"] == 5.0
    # Hidden case details must not leak stdout or expected_output
    hidden_res = next(tc for tc in st["test_results"] if tc["is_hidden"])
    assert hidden_res["stdout"] is None
    assert hidden_res["expected_output"] is None

    # Duplicate execution guard
    with SessionLocal() as db:
        execute_code_submission(uuid.UUID(sub_id), db=db)

    # 2. Runtime error
    patch_docker(
        lambda **kw: {"returncode": 1, "stdout": "", "stderr": "ZeroDivisionError", "elapsed_ms": 10, "memory_kb": 900, "timed_out": False}
    )
    err_sub = client.post(
        "/api/v1/code/run",
        json={"question_id": qid, "source_code": "1/0", "custom_input": ""},
        headers=h1,
    ).json()
    assert client.get(f"/api/v1/code/submissions/{err_sub['id']}", headers=h1).json()["status"] == "runtime_error"

    # 3. Time Limit Exceeded
    patch_docker(
        lambda **kw: {"returncode": -1, "stdout": "", "stderr": "Time Limit Exceeded", "elapsed_ms": 3000, "memory_kb": None, "timed_out": True}
    )
    tle_sub = client.post(
        "/api/v1/code/run",
        json={"question_id": qid, "source_code": "while True: pass", "custom_input": ""},
        headers=h1,
    ).json()
    assert client.get(f"/api/v1/code/submissions/{tle_sub['id']}", headers=h1).json()["status"] == "time_limit_exceeded"

    # 4. Memory Limit Exceeded
    patch_docker(
        lambda **kw: {"returncode": 137, "stdout": "", "stderr": "Memory Limit Exceeded", "elapsed_ms": 50, "memory_kb": 131072, "timed_out": False, "oom": True}
    )
    mle_sub = client.post(
        "/api/v1/code/run",
        json={"question_id": qid, "source_code": "a=[0]*10**9", "custom_input": ""},
        headers=h1,
    ).json()
    assert client.get(f"/api/v1/code/submissions/{mle_sub['id']}", headers=h1).json()["status"] == "memory_limit_exceeded"

    # 5. Accepted full submission + Assessment Result reflects full 10/10 marks
    patch_docker(
        lambda source_code, stdin_data, **kw: {
            "returncode": 0,
            "stdout": "5\n" if stdin_data.strip() == "2 3" else "6\n",
            "stderr": "",
            "elapsed_ms": 12,
            "memory_kb": 1024,
            "timed_out": False,
        }
    )
    ok_sub = client.post(
        "/api/v1/code/submit",
        json={"question_id": qid, "attempt_id": attempt_id, "source_code": "print(sum(map(int, input().split())))"},
        headers=h1,
    ).json()
    assert client.get(f"/api/v1/code/submissions/{ok_sub['id']}", headers=h1).json()["status"] == "accepted"

    # Celery task direct call (idempotent)
    execute_code_submission_task(ok_sub["id"])

    # Submit assessment and verify coding marks in Result
    result = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=h1).json()
    assert result["obtained_marks"] == 10
    assert result["total_marks"] == 10

    # 6. Cannot submit code after assessment is submitted/expired
    late_sub = client.post(
        "/api/v1/code/submit",
        json={"question_id": qid, "attempt_id": attempt_id, "source_code": "print(1)"},
        headers=h1,
    )
    assert late_sub.status_code == 409

    # Also test expired in_progress attempt blocks submission
    att2 = client.post(f"/api/v1/assessments/{assess['id']}/start", headers=h1).json()
    with SessionLocal() as db:
        row = db.get(Attempt, uuid.UUID(att2["id"]))
        assert row is not None
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        db.add(row)
        db.commit()

    exp_sub = client.post(
        "/api/v1/code/submit",
        json={"question_id": qid, "attempt_id": att2["id"], "source_code": "print(1)"},
        headers=h1,
    )
    assert exp_sub.status_code == 409
