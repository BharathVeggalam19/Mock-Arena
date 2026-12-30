from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.modules.assessments.models import Attempt


@pytest.fixture()
def test_env():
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
        yield client, TestingSessionLocal
    app.dependency_overrides.clear()


def register_and_headers(client: TestClient, email: str, name: str = "Test User") -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword123"},
    )
    assert res.status_code == 201
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def seed_four_questions(client: TestClient, headers: dict[str, str]) -> list[dict]:
    topics_res = client.get("/api/v1/topics", headers=headers)
    assert topics_res.status_code == 200
    topic_id = topics_res.json()[0]["id"]

    payloads = [
        {
            "topic_id": topic_id,
            "question_type": "mcq",
            "difficulty": "easy",
            "title": "Python List Mutability",
            "prompt": "Which Python data type is immutable?",
            "options": [
                {"id": "a", "text": "list"},
                {"id": "b", "text": "tuple"},
                {"id": "c", "text": "dict"},
            ],
            "correct_answer": {"option_id": "b"},
            "explanation": "Tuples are immutable sequences in Python.",
            "marks": 2,
        },
        {
            "topic_id": topic_id,
            "question_type": "output_prediction",
            "difficulty": "medium",
            "title": "Slice Output",
            "prompt": "What does print('abcdef'[1:4]) output?",
            "code_snippet": "print('abcdef'[1:4])",
            "correct_answer": {"expected_output": "bcd"},
            "explanation": "Slicing [1:4] includes indices 1, 2, 3.",
            "marks": 2,
        },
        {
            "topic_id": topic_id,
            "question_type": "debugging",
            "difficulty": "medium",
            "title": "Fix Off-by-One",
            "prompt": "Fix the loop range to print 1..5.",
            "code_snippet": "for i in range(1, 5): print(i)",
            "correct_answer": {"expected_answer": "for i in range(1, 6): print(i)"},
            "marks": 3,
        },
        {
            "topic_id": topic_id,
            "question_type": "coding",
            "difficulty": "hard",
            "title": "Return Sum",
            "prompt": "Write a one-liner returning a + b.",
            "correct_answer": {"expected_answer": "return a + b"},
            "marks": 3,
        },
    ]

    created = []
    for p in payloads:
        res = client.post("/api/v1/questions", json=p, headers=headers)
        assert res.status_code == 201
        created.append(res.json())
    return created


def test_question_bank_crud_and_ownership(test_env):
    client, _ = test_env
    h1 = register_and_headers(client, "owner@example.com", "Owner")
    h2 = register_and_headers(client, "other@example.com", "Other")

    questions = seed_four_questions(client, h1)
    assert len(questions) == 4

    # Filter by type
    mcq_list = client.get("/api/v1/questions?question_type=mcq", headers=h1)
    assert mcq_list.status_code == 200
    assert len(mcq_list.json()) == 1

    # Update owned question
    qid = questions[0]["id"]
    upd = client.put(f"/api/v1/questions/{qid}", json={"marks": 5}, headers=h1)
    assert upd.status_code == 200
    assert upd.json()["marks"] == 5

    # Another user cannot read/update/delete
    assert client.get(f"/api/v1/questions/{qid}", headers=h2).status_code == 403
    assert client.put(f"/api/v1/questions/{qid}", json={"marks": 1}, headers=h2).status_code == 403
    assert client.delete(f"/api/v1/questions/{qid}", headers=h2).status_code == 403

    # Delete owned question
    assert client.delete(f"/api/v1/questions/{qid}", headers=h1).status_code == 204


def test_assessment_lifecycle_scoring_and_idempotency(test_env):
    client, _ = test_env
    h1 = register_and_headers(client, "candidate@example.com", "Candidate")
    h2 = register_and_headers(client, "intruder@example.com", "Intruder")

    seed_four_questions(client, h1)

    # Insufficient questions should return 400
    bad_assess = client.post(
        "/api/v1/assessments",
        json={
            "title": "Too Big",
            "question_count": 10,
            "duration_minutes": 15,
            "difficulty": "mixed",
            "topic_ids": [],
            "question_types": [],
            "randomize_questions": True,
        },
        headers=h1,
    )
    assert bad_assess.status_code == 400

    # Create valid 4-question assessment
    assess_res = client.post(
        "/api/v1/assessments",
        json={
            "title": "Full Phase 2 Mock",
            "question_count": 4,
            "duration_minutes": 20,
            "difficulty": "mixed",
            "topic_ids": [],
            "question_types": [],
            "randomize_questions": True,
        },
        headers=h1,
    )
    assert assess_res.status_code == 201
    assessment_id = assess_res.json()["id"]
    assert assess_res.json()["total_marks"] == 10

    # Intruder cannot start owner's assessment
    assert client.post(f"/api/v1/assessments/{assessment_id}/start", headers=h2).status_code == 403

    # Start attempt
    start_res = client.post(f"/api/v1/assessments/{assessment_id}/start", headers=h1)
    assert start_res.status_code == 200
    attempt = start_res.json()
    attempt_id = attempt["id"]
    assert attempt["status"] == "in_progress"
    assert len(attempt["questions"]) == 4

    # Re-starting resumes the same in-progress attempt
    resume_res = client.post(f"/api/v1/assessments/{assessment_id}/start", headers=h1)
    assert resume_res.status_code == 200
    assert resume_res.json()["id"] == attempt_id

    # Intruder cannot access attempt
    assert client.get(f"/api/v1/attempts/{attempt_id}", headers=h2).status_code == 403

    # Save answers (idempotent) + mark for review
    q_by_type = {q["question_type"]: q["question_id"] for q in attempt["questions"]}
    save_payload = {
        "answers": [
            {
                "question_id": q_by_type["mcq"],
                "answer_data": {"selected_option": "b"},
                "is_marked_for_review": True,
            },
            {
                "question_id": q_by_type["output_prediction"],
                "answer_data": {"text": "bcd"},
            },
            {
                "question_id": q_by_type["debugging"],
                "answer_data": {"text": "wrong fix"},
            },
        ]
    }
    save_res = client.put(f"/api/v1/attempts/{attempt_id}/answers", json=save_payload, headers=h1)
    assert save_res.status_code == 200
    assert save_res.json()["saved_count"] == 3

    # Verify saved answers & review flag are returned on GET /attempts/{id}
    state_res = client.get(f"/api/v1/attempts/{attempt_id}", headers=h1)
    assert state_res.status_code == 200
    saved_map = {a["question_id"]: a for a in state_res.json()["answers"]}
    assert saved_map[q_by_type["mcq"]]["is_marked_for_review"] is True

    # Submit attempt
    sub_res = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=h1)
    assert sub_res.status_code == 200
    result = sub_res.json()
    assert result["obtained_marks"] == 4  # 2 (mcq) + 2 (output_prediction)
    assert result["total_marks"] == 10
    assert result["correct_count"] == 2
    assert result["answered_count"] == 3
    assert result["xp_awarded"] == 100  # 50 assessment + 50 first_assessment achievement

    # Idempotent re-submit does not double-award XP
    sub_again = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=h1)
    assert sub_again.status_code == 200
    assert sub_again.json()["id"] == result["id"]

    # Cannot modify answers after submission
    mod_res = client.put(
        f"/api/v1/attempts/{attempt_id}/answers",
        json={"answers": [{"question_id": q_by_type["coding"], "answer_data": {"text": "return a + b"}}]},
        headers=h1,
    )
    assert mod_res.status_code == 409

    # Dashboard progress reflects 1 completed assessment & 120 XP (20 initial + 100)
    prog = client.get("/api/v1/users/me/progress", headers=h1).json()
    assert prog["assessments_completed"] == 1
    assert prog["xp"] == 120


def test_server_expiry_auto_submission(test_env):
    client, SessionLocal = test_env
    h1 = register_and_headers(client, "timed@example.com", "Timed User")
    seed_four_questions(client, h1)

    assess_res = client.post(
        "/api/v1/assessments",
        json={
            "title": "Expiry Test",
            "question_count": 2,
            "duration_minutes": 10,
            "difficulty": "mixed",
            "topic_ids": [],
            "question_types": [],
            "randomize_questions": False,
        },
        headers=h1,
    )
    assert assess_res.status_code == 201
    assessment_id = assess_res.json()["id"]

    attempt = client.post(f"/api/v1/assessments/{assessment_id}/start", headers=h1).json()
    attempt_id = attempt["id"]
    first_qid = attempt["questions"][0]["question_id"]

    # Save one answer before expiry
    client.put(
        f"/api/v1/attempts/{attempt_id}/answers",
        json={"answers": [{"question_id": first_qid, "answer_data": {"selected_option": "b"}}]},
        headers=h1,
    )

    # Simulate server time passing beyond expires_at
    with SessionLocal() as db:
        import uuid
        row = db.get(Attempt, uuid.UUID(attempt_id))
        assert row is not None
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.add(row)
        db.commit()

    # Attempting to save answers after expiry triggers auto-submit and returns 409
    late_save = client.put(
        f"/api/v1/attempts/{attempt_id}/answers",
        json={"answers": [{"question_id": first_qid, "answer_data": {"selected_option": "a"}}]},
        headers=h1,
    )
    assert late_save.status_code == 409

    # Result shows auto_submitted=True and preserves the pre-expiry answer
    res = client.get(f"/api/v1/attempts/{attempt_id}/result", headers=h1)
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "expired"
    assert data["auto_submitted"] is True
    assert data["obtained_marks"] == 2
