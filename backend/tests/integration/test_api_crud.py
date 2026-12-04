"""HTTP 层集成测试：验证路由、错误码映射、请求/响应模型串起来是对的。

service 的单测已经覆盖业务规则，这里只测"接线"：
状态码对不对、错误体是不是统一格式、字段有没有漏返回。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.main import app
from app.services.lesson_service import CST

DAY = datetime(2027, 6, 1, tzinfo=CST)


@pytest.fixture
def client(db: Session, coach):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_coach_id] = lambda: coach.id
    client = TestClient(app)
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


def create_student(client: TestClient, **overrides) -> dict:
    payload = {
        "name": "张三",
        "phone": "13800138001",
        "address": "北京市朝阳区望京SOHO",
        "purchased_minutes": 360,
        "preferred_duration": 60,
    }
    payload.update(overrides)
    response = client.post("/api/students", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_and_get_student(client: TestClient) -> None:
    student = create_student(client)
    assert student["status"] == "active"
    assert student["driving_minutes"] == 0

    response = client.get(f"/api/students/{student['id']}")
    assert response.status_code == 200
    assert response.json()["name"] == "张三"


def test_invalid_phone_returns_unified_error(client: TestClient) -> None:
    response = client.post(
        "/api/students",
        json={"name": "李四", "phone": "1280013800", "address": "某地"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert "手机号" in body["message"]


def test_duplicate_phone_returns_409(client: TestClient) -> None:
    create_student(client)
    response = client.post(
        "/api/students",
        json={"name": "李四", "phone": "13800138001", "address": "某地"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


def test_lesson_conflict_returns_details(client: TestClient) -> None:
    student = create_student(client)
    payload = {
        "student_id": student["id"],
        "start_at": (DAY + timedelta(hours=9)).isoformat(),
        "end_at": (DAY + timedelta(hours=10)).isoformat(),
        "duration_minutes": 60,
    }
    assert client.post("/api/lessons", json=payload).status_code == 201

    payload["start_at"] = (DAY + timedelta(hours=9, minutes=30)).isoformat()
    payload["end_at"] = (DAY + timedelta(hours=10, minutes=30)).isoformat()
    response = client.post("/api/lessons", json=payload)

    assert response.status_code == 409
    assert response.json()["details"]["conflict_type"] == "overlap"


def test_complete_accumulates_and_lists(client: TestClient) -> None:
    student = create_student(client)
    lesson = client.post(
        "/api/lessons",
        json={
            "student_id": student["id"],
            "start_at": (DAY + timedelta(hours=9)).isoformat(),
            "end_at": (DAY + timedelta(hours=10)).isoformat(),
            "duration_minutes": 60,
        },
    ).json()

    completed = client.post(f"/api/lessons/{lesson['id']}/complete")
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"

    detail = client.get(f"/api/students/{student['id']}").json()
    assert detail["driving_minutes"] == 60

    listed = client.get("/api/lessons", params={"date": DAY.date().isoformat()})
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_confirmed_lesson_update_reverts_to_pending(client: TestClient) -> None:
    student = create_student(client)
    lesson = client.post(
        "/api/lessons",
        json={
            "student_id": student["id"],
            "start_at": (DAY + timedelta(hours=9)).isoformat(),
            "end_at": (DAY + timedelta(hours=10)).isoformat(),
            "duration_minutes": 60,
        },
    ).json()

    client.post(f"/api/lessons/{lesson['id']}/confirm")
    patched = client.patch(
        f"/api/lessons/{lesson['id']}",
        json={
            "start_at": (DAY + timedelta(hours=11)).isoformat(),
            "end_at": (DAY + timedelta(hours=12)).isoformat(),
        },
    )

    assert patched.status_code == 200
    assert patched.json()["status"] == "pending"


def test_solve_schedule_endpoint(client: TestClient) -> None:
    """排课接口：返回 200 + solved，且结果被 validator 复核通过。"""
    first = create_student(client, name="甲", phone="13900000001")
    second = create_student(client, name="乙", phone="13900000002")

    response = client.post(
        "/api/schedules/solve",
        json={
            "start_date": "2027-07-05",  # 周一
            "end_date": "2027-07-11",  # 周日
            "student_ids": [first["id"], second["id"]],
            "weekly_freq": 1,
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] in {"optimal", "feasible"}
    assert body["violations"] == []
    assert body["schedule_id"] > 0
    assert body["total_travel_minutes"] is not None
    assert len(body["days"]) == 7


def test_mock_receipt_rejects_other_coach(client: TestClient, db: Session, coach) -> None:
    """模拟回执也必须校验课程归属，不能拿别人的 lesson_id 刷确认。"""
    from app.models import Coach

    other = Coach(
        name="另一位教练",
        phone="13900009999",
        depot_address="北京市海淀区中关村大街",
        depot_city="北京",
        depot_lng=116.3168,
        depot_lat=39.9836,
    )
    db.add(other)
    db.commit()

    student = create_student(client)
    lesson = client.post(
        "/api/lessons",
        json={
            "student_id": student["id"],
            "start_at": (DAY + timedelta(hours=9)).isoformat(),
            "end_at": (DAY + timedelta(hours=10)).isoformat(),
            "duration_minutes": 60,
        },
    ).json()

    app.dependency_overrides[get_current_coach_id] = lambda: other.id
    response = client.post("/api/notifications/mock-receipt", json={"lesson_id": lesson["id"]})

    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_update_lesson_student_moves_address(client: TestClient, db: Session) -> None:
    """只改 student_id 时，接送地址/坐标必须跟着新学员走。"""
    first = create_student(client, name="甲", phone="13900000011", address="北京市朝阳区望京SOHO")
    second = create_student(
        client, name="乙", phone="13900000012", address="北京市海淀区中关村大街"
    )
    lesson = client.post(
        "/api/lessons",
        json={
            "student_id": first["id"],
            "start_at": (DAY + timedelta(hours=9)).isoformat(),
            "end_at": (DAY + timedelta(hours=10)).isoformat(),
            "duration_minutes": 60,
        },
    ).json()

    patched = client.patch(f"/api/lessons/{lesson['id']}", json={"student_id": second["id"]})

    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["student_id"] == second["id"]
    assert body["address"] == second["address"]

    from app.models import Lesson

    row = db.get(Lesson, lesson["id"])
    assert row is not None
    assert (row.lng, row.lat) == (second["lng"], second["lat"])
