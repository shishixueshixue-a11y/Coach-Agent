"""写入口的日历规则：手动/Agent 建课也要遵守教练与学员的硬约束。

智能排课早有 H4/H7/H8，但 `LessonService.create` 之前只查冲突，
导致日历里能排出工作时间之外、学员不偏好的星期、超过每日上限的课。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models.enums import LessonType
from app.providers.map.mock import MockMapProvider
from app.services.errors import ConflictError
from app.services.lesson_service import CST, LessonService

DAY = datetime(2027, 3, 1, tzinfo=CST)  # 周一


def at(hour: int, minute: int = 0, day_offset: int = 0) -> datetime:
    return DAY + timedelta(days=day_offset, hours=hour, minutes=minute)


def make_service(db: Session) -> LessonService:
    return LessonService(db, map_provider=MockMapProvider())


def test_lesson_outside_work_hours_rejected(db: Session, coach, student_wangjing) -> None:
    with pytest.raises(ConflictError) as exc:
        make_service(db).create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=at(7),
            end_at=at(8),
            duration_minutes=60,
        )
    assert exc.value.details["rule"] == "work_hours"
    assert "工作时间" in exc.value.message


def test_event_outside_work_hours_allowed(db: Session, coach) -> None:
    """个人事务不受上下班时间限制。"""
    lesson = make_service(db).create(
        coach.id,
        lesson_type=LessonType.EVENT,
        start_at=at(7),
        end_at=at(8),
        duration_minutes=60,
    )
    assert lesson.type == LessonType.EVENT


def test_non_preferred_weekday_rejected(db: Session, coach, student_wangjing) -> None:
    student_wangjing.preferred_weekdays = [1]  # 只周一
    db.commit()

    with pytest.raises(ConflictError) as exc:
        make_service(db).create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=at(9, day_offset=1),  # 周二
            end_at=at(10, day_offset=1),
            duration_minutes=60,
        )
    assert exc.value.details["rule"] == "student_weekday"
    assert "周一" in exc.value.message


def test_preferred_weekday_allowed(db: Session, coach, student_wangjing) -> None:
    student_wangjing.preferred_weekdays = [1]
    db.commit()

    lesson = make_service(db).create(
        coach.id,
        student_id=student_wangjing.id,
        start_at=at(9),
        end_at=at(10),
        duration_minutes=60,
    )
    assert lesson.date == DAY.date()


def test_allowed_window_rejected(db: Session, coach, student_wangjing) -> None:
    student_wangjing.availability = {"allowed_window": ["09:00", "18:00"]}
    db.commit()

    with pytest.raises(ConflictError) as exc:
        make_service(db).create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=at(8),
            end_at=at(9),
            duration_minutes=60,
        )
    assert exc.value.details["rule"] == "student_window"


def test_daily_max_minutes_rejected(db: Session, coach, student_wangjing) -> None:
    coach.daily_max_minutes = 60
    db.commit()
    service = make_service(db)
    service.create(
        coach.id,
        student_id=student_wangjing.id,
        start_at=at(9),
        end_at=at(10),
        duration_minutes=60,
    )

    with pytest.raises(ConflictError) as exc:
        service.create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=at(11),
            end_at=at(12),
            duration_minutes=60,
        )
    assert exc.value.details["rule"] == "daily_max"


def test_update_outside_work_hours_rejected(db: Session, coach, student_wangjing) -> None:
    service = make_service(db)
    lesson = service.create(
        coach.id,
        student_id=student_wangjing.id,
        start_at=at(9),
        end_at=at(10),
        duration_minutes=60,
    )

    with pytest.raises(ConflictError) as exc:
        service.update(
            coach.id,
            lesson.id,
            start_at=at(21),
            end_at=at(22),
            duration_minutes=60,
        )
    assert exc.value.details["rule"] == "work_hours"
