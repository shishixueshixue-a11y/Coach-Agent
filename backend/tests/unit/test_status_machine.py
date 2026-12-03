"""状态机测试：待确认 ↔ 学生已确认，以及课时累计的幂等性。

手册里最容易被追问的一条是"改已确认的课会怎样"——
状态必须回退、通知必须重发，这两件事各有断言。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import Coach, Notification
from app.models.enums import LessonType, NotificationStatus
from app.providers.map.mock import MockMapProvider
from app.services.errors import ConflictError
from app.services.lesson_service import CST, LessonService

DAY = datetime(2027, 4, 1, tzinfo=CST)


def at(hour: int, minute: int = 0) -> datetime:
    return DAY + timedelta(hours=hour, minutes=minute)


def make_service(db: Session) -> LessonService:
    return LessonService(db, map_provider=MockMapProvider())


def new_lesson(db: Session, coach_id: int, student_id: int):
    return make_service(db).create(
        coach_id,
        student_id=student_id,
        start_at=at(9),
        end_at=at(10),
        duration_minutes=60,
    )


def test_new_lesson_is_pending(db: Session, coach: Coach, student_wangjing) -> None:
    lesson = new_lesson(db, coach.id, student_wangjing.id)
    assert lesson.status == "pending"


def test_confirm_sets_confirmed(db: Session, coach: Coach, student_wangjing) -> None:
    service = make_service(db)
    lesson = new_lesson(db, coach.id, student_wangjing.id)

    service.confirm(coach.id, lesson.id)
    assert lesson.status == "confirmed"

    # 幂等：重复回执不报错
    service.confirm(coach.id, lesson.id)
    assert lesson.status == "confirmed"


def test_reschedule_confirmed_lesson_reverts_and_notifies(
    db: Session, coach: Coach, student_wangjing
) -> None:
    service = make_service(db)
    lesson = new_lesson(db, coach.id, student_wangjing.id)
    service.confirm(coach.id, lesson.id)

    service.update(
        coach.id,
        lesson.id,
        start_at=at(11),
        end_at=at(12),
    )

    assert lesson.status == "pending", "改已确认课程的时间必须回退成待确认"
    notifications = db.query(Notification).filter_by(lesson_id=lesson.id).all()
    assert len(notifications) == 1
    # 改课通知现在真的"发"了（Mock 通道）：状态应为 sent 而不是停在 pending
    assert notifications[0].status == NotificationStatus.SENT
    assert notifications[0].sent_at is not None
    assert notifications[0].template == "reschedule"


def test_change_address_after_confirm_reverts(db: Session, coach: Coach, student_wangjing) -> None:
    service = make_service(db)
    lesson = new_lesson(db, coach.id, student_wangjing.id)
    service.confirm(coach.id, lesson.id)

    service.update(coach.id, lesson.id, address="北京市朝阳区国贸三期")

    assert lesson.status == "pending"
    assert lesson.address == "北京市朝阳区国贸三期"


def test_update_pending_lesson_does_not_notify(db: Session, coach: Coach, student_wangjing) -> None:
    """还没通知过的课，改时间不需要重发（否则学员会收到莫名其妙的短信）。"""
    service = make_service(db)
    lesson = new_lesson(db, coach.id, student_wangjing.id)

    service.update(coach.id, lesson.id, start_at=at(11), end_at=at(12))

    assert lesson.status == "pending"
    assert db.query(Notification).filter_by(lesson_id=lesson.id).count() == 0


def test_complete_is_idempotent(db: Session, coach: Coach, student_wangjing) -> None:
    service = make_service(db)
    lesson = new_lesson(db, coach.id, student_wangjing.id)

    service.complete(coach.id, lesson.id)
    assert student_wangjing.driving_minutes == 60

    service.complete(coach.id, lesson.id)
    assert student_wangjing.driving_minutes == 60, "重复标记完成不能重复累计"
    assert lesson.status == "completed"


def test_complete_event_without_student_adds_coach_work_minutes(db: Session, coach: Coach) -> None:
    service = make_service(db)
    lesson = service.create(
        coach.id,
        lesson_type=LessonType.EVENT,
        start_at=at(12),
        end_at=at(13),
        duration_minutes=60,
        address="北京市朝阳区望京SOHO",
    )

    service.complete(coach.id, lesson.id)
    db.refresh(coach)
    assert coach.work_minutes == 60, "无学员的个人事务应累计到教练的工作课时"


def test_complete_event_with_student_adds_student_work_minutes(
    db: Session, coach: Coach, student_wangjing
) -> None:
    service = make_service(db)
    lesson = service.create(
        coach.id,
        lesson_type=LessonType.EVENT,
        student_id=student_wangjing.id,
        start_at=at(12),
        end_at=at(13),
        duration_minutes=60,
        address=student_wangjing.address,
    )

    service.complete(coach.id, lesson.id)
    assert student_wangjing.work_minutes == 60
    assert student_wangjing.driving_minutes == 0, "个人事务不能算驾驶课时"


def test_delete_confirmed_requires_confirmation(
    db: Session, coach: Coach, student_wangjing
) -> None:
    service = make_service(db)
    lesson = new_lesson(db, coach.id, student_wangjing.id)
    service.confirm(coach.id, lesson.id)

    with pytest.raises(ConflictError) as exc:
        service.delete(coach.id, lesson.id)
    assert exc.value.details["requires_confirmation"] is True
    assert lesson.status == "confirmed", "没确认前不许真的删掉"

    service.delete(coach.id, lesson.id, force=True)
    assert lesson.status == "cancelled"
    notifications = db.query(Notification).filter_by(lesson_id=lesson.id).all()
    assert len(notifications) == 1
    assert notifications[0].template == "cancel"


def test_completed_lesson_cannot_be_deleted(db: Session, coach: Coach, student_wangjing) -> None:
    service = make_service(db)
    lesson = new_lesson(db, coach.id, student_wangjing.id)
    service.complete(coach.id, lesson.id)

    with pytest.raises(ConflictError):
        service.delete(coach.id, lesson.id, force=True)
