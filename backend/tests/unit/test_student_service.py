"""学员业务的边界测试：手机号、重名、状态流转、课时手工调整。"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.models import AuditLog, Coach
from app.services.errors import ConflictError, ValidationError
from app.services.student_service import StudentService


def make_service(db: Session) -> StudentService:
    return StudentService(db)


@pytest.mark.parametrize(
    "bad_phone",
    [
        "1380013800",  # 10 位
        "138001380001",  # 12 位
        "1380013800a",  # 含字母
        "12800138001",  # 12 开头：不是有效号段
        "",
    ],
)
def test_invalid_phone_rejected(db: Session, coach: Coach, bad_phone: str) -> None:
    service = make_service(db)
    with pytest.raises(ValidationError):
        service.create(coach.id, name="张三", phone=bad_phone, address="北京市朝阳区望京SOHO")


def test_phone_is_normalized(db: Session, coach: Coach) -> None:
    service = make_service(db)
    student = service.create(
        coach.id, name="张三", phone="+86 138-0013-8001", address="北京市朝阳区望京SOHO"
    )
    assert student.phone == "13800138001"


def test_duplicate_phone_conflicts(db: Session, coach: Coach) -> None:
    service = make_service(db)
    service.create(coach.id, name="张三", phone="13800138001", address="望京SOHO")
    with pytest.raises(ConflictError):
        service.create(coach.id, name="张三的另一个号", phone="13800138001", address="国贸")


def test_same_name_different_people_allowed(db: Session, coach: Coach) -> None:
    service = make_service(db)
    service.create(coach.id, name="张三", phone="13800138001", address="望京SOHO")
    second = service.create(coach.id, name="张三", phone="13800138002", address="国贸")
    assert second.id is not None


def test_preferred_duration_must_be_standard(db: Session, coach: Coach) -> None:
    service = make_service(db)
    with pytest.raises(ValidationError):
        service.create(
            coach.id,
            name="张三",
            phone="13800138001",
            address="望京SOHO",
            preferred_duration=75,
        )


def test_update_cannot_touch_minutes(db: Session, coach: Coach) -> None:
    """课时只能由课程或 adjust_minutes 改，PATCH 直改必须被拒绝。"""
    service = make_service(db)
    student = service.create(coach.id, name="张三", phone="13800138001", address="望京SOHO")
    with pytest.raises(ValidationError):
        service.update(coach.id, student.id, driving_minutes=999)
    assert student.driving_minutes == 0


def test_status_transitions(db: Session, coach: Coach) -> None:
    service = make_service(db)
    student = service.create(coach.id, name="张三", phone="13800138001", address="望京SOHO")

    assert service.change_status(coach.id, student.id, "paused").status == "paused"
    assert service.change_status(coach.id, student.id, "active").status == "active"
    assert service.change_status(coach.id, student.id, "graduated").status == "graduated"

    # 已毕业不能直接回到暂停（先复训再暂停），这是刻意的业务约束
    with pytest.raises(ConflictError):
        service.change_status(coach.id, student.id, "paused")

    # 幂等：重复设置同一状态不报错
    assert service.change_status(coach.id, student.id, "graduated").status == "graduated"


def test_adjust_minutes_writes_audit(db: Session, coach: Coach) -> None:
    service = make_service(db)
    student = service.create(coach.id, name="张三", phone="13800138001", address="望京SOHO")

    service.adjust_minutes(coach.id, student.id, driving_delta=30, reason="上次课忘记标记完成")
    assert student.driving_minutes == 30

    log = db.query(AuditLog).filter_by(entity="student", entity_id=student.id).one()
    assert log.before == {"driving_minutes": 0, "work_minutes": 0}
    assert log.after["driving_minutes"] == 30
    assert log.after["reason"] == "上次课忘记标记完成"

    with pytest.raises(ValidationError):
        service.adjust_minutes(coach.id, student.id, driving_delta=-100, reason="扣回去")


# ---------------- 星期偏好 ----------------


def test_preferred_weekdays_normalized_on_create(db, coach) -> None:
    student = StudentService(db).create(
        coach.id,
        name="偏好测试",
        phone="13700000001",
        address="北京市朝阳区望京SOHO",
        preferred_duration=90,
        preferred_weekdays=[5, 1, 3, 3],
    )
    assert student.preferred_duration == 90
    assert student.preferred_weekdays == [1, 3, 5]


def test_preferred_weekdays_can_be_cleared(db, coach) -> None:
    svc = StudentService(db)
    student = svc.create(
        coach.id,
        name="清空测试",
        phone="13700000002",
        address="北京市朝阳区望京SOHO",
        preferred_weekdays=[2],
    )
    svc.update(coach.id, student.id, preferred_weekdays=None, preferred_duration=None)
    db.refresh(student)
    assert student.preferred_weekdays is None
    assert student.preferred_duration is None


def test_preferred_weekdays_rejects_out_of_range(db, coach) -> None:
    from app.services.errors import ValidationError

    with pytest.raises(ValidationError):
        StudentService(db).create(
            coach.id,
            name="非法星期",
            phone="13700000003",
            address="北京市朝阳区望京SOHO",
            preferred_weekdays=[0, 8],
        )
