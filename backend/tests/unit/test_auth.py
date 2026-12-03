"""登录与个人中心接口的测试。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_login_with_correct_credentials() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/auth/login", json={"phone": "13900000001", "password": "coach123"}
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token"]
    assert body["coach"]["name"]


def test_login_rejects_wrong_password() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/auth/login", json={"phone": "13900000001", "password": "wrong"}
        )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_profile_requires_coach() -> None:
    with TestClient(app) as client:
        response = client.get("/api/coach/profile")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["depot_address"]
    assert body["students_active"] >= 1
