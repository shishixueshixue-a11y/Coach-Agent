"""教练注册与登录的单元测试：密码哈希、验证码、手机号唯一、凭证解析。

短信与地图都被 conftest 钉成 mock：
- 验证码固定 123456；
- 地址走 MockMapProvider，不联网。
"""

from __future__ import annotations

import pytest

from app.api.deps import get_current_coach_id
from app.models import Coach
from app.services import auth_service
from app.services.errors import ConflictError, ValidationError

PHONE = "15000000001"


def test_password_hash_roundtrip() -> None:
    stored = auth_service.hash_password("coach123")
    assert stored.startswith("scrypt$")
    assert auth_service.verify_password("coach123", stored) is True
    assert auth_service.verify_password("coach124", stored) is False
    assert auth_service.verify_password("coach123", None) is False
    assert auth_service.verify_password("coach123", "garbage") is False


def test_short_password_rejected() -> None:
    with pytest.raises(ValidationError):
        auth_service.hash_password("123")


def test_register_creates_coach_with_password(db) -> None:
    coach = auth_service.register(
        db,
        phone=PHONE,
        code="123456",
        password="coach123",
        name="李教练",
        depot_address="北京市朝阳区望京SOHO",
    )
    assert coach.id is not None
    assert coach.phone == PHONE
    assert coach.name == "李教练"
    assert coach.password_hash and coach.password_hash != "coach123"
    assert coach.depot_lng and coach.depot_lat

    # 注册后能按手机号 + 密码找到，并且凭证里带的是这个教练
    assert auth_service.authenticate(db, PHONE, "coach123") is not None
    data = auth_service.verify_token(auth_service.issue_token(coach.id, PHONE))
    assert data["coach_id"] == coach.id
    assert (
        get_current_coach_id(
            authorization=f"Bearer {auth_service.issue_token(coach.id, PHONE)}", db=db
        )
        == coach.id
    )


def test_register_rejects_wrong_code(db) -> None:
    with pytest.raises(ValidationError) as exc:
        auth_service.register(db, phone=PHONE, code="000000", password="coach123")
    assert "验证码" in exc.value.message


def test_register_rejects_duplicate_phone(db, coach) -> None:
    with pytest.raises(ConflictError):
        auth_service.register(
            db,
            phone=coach.phone or PHONE,
            code="123456",
            password="coach123",
        )


def test_register_rejects_bad_phone(db) -> None:
    with pytest.raises(ValidationError):
        auth_service.register(db, phone="123", code="123456", password="coach123")


def test_authenticate_unknown_phone_returns_none(db) -> None:
    assert auth_service.authenticate(db, "19999999999", "coach123") is None


def test_demo_coach_without_password_cannot_login_by_db_path(db) -> None:
    """演示教练没有 password_hash，authenticate 必须返回 None（走 .env 分支）。"""
    demo = Coach(
        name="演示教练",
        phone="13900000002",
        depot_address="北京市朝阳区望京SOHO",
        depot_city="北京",
        depot_lng=116.48,
        depot_lat=39.99,
    )
    db.add(demo)
    db.flush()
    assert demo.password_hash is None
    assert auth_service.authenticate(db, "13900000002", "coach123") is None
