import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app


@pytest.fixture()
def client():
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
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_register_login_refresh_and_dashboard(client: TestClient):
    # 1. Register
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "student@example.com",
            "full_name": "Aarav Sharma",
            "password": "StrongPassword123",
            "target_role": "AI/ML Engineer",
            "experience_level": "Final Year",
        },
    )
    assert reg_res.status_code == 201
    tokens = reg_res.json()
    assert "access_token" in tokens
    assert "refresh_token" in tokens

    # Duplicate email should fail with 409
    dup_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "student@example.com",
            "full_name": "Aarav Sharma",
            "password": "StrongPassword123",
        },
    )
    assert dup_res.status_code == 409

    # 2. Login
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "student@example.com", "password": "StrongPassword123"},
    )
    assert login_res.status_code == 200
    access_token = login_res.json()["access_token"]
    refresh_token = login_res.json()["refresh_token"]

    headers = {"Authorization": f"Bearer {access_token}"}

    # 3. Get /users/me
    me_res = client.get("/api/v1/users/me", headers=headers)
    assert me_res.status_code == 200
    me_data = me_res.json()
    assert me_data["email"] == "student@example.com"
    assert me_data["full_name"] == "Aarav Sharma"
    assert me_data["profile"]["target_role"] == "AI/ML Engineer"
    assert me_data["rewards"]["xp"] == 20
    assert me_data["rewards"]["level"] == "Beginner"

    # 4. Get progress (real Phase 1 state: 0 assessments/interviews)
    prog_res = client.get("/api/v1/users/me/progress", headers=headers)
    assert prog_res.status_code == 200
    prog_data = prog_res.json()
    assert prog_data["xp"] == 20
    assert prog_data["next_level"] == "Explorer"
    assert prog_data["assessments_completed"] == 0
    assert prog_data["interviews_completed"] == 0
    assert prog_data["skills"] == {}

    # 5. Get achievements (welcome_arena should be unlocked)
    ach_res = client.get("/api/v1/users/me/achievements", headers=headers)
    assert ach_res.status_code == 200
    achievements = ach_res.json()
    welcome = next(a for a in achievements if a["code"] == "welcome_arena")
    assert welcome["unlocked"] is True

    # 6. Refresh token
    ref_res = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert ref_res.status_code == 200
    assert "access_token" in ref_res.json()

    # 7. Reject refresh token on protected endpoint
    bad_res = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {refresh_token}"})
    assert bad_res.status_code == 401
