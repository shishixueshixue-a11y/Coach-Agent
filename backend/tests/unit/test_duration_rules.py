"""时长档位规则：60/90/120 三档，且必须与起止时间自洽。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.providers.map.mock import MockMapProvider
from app.services.errors import ConflictError, ValidationError
from app.services.lesson_service import CST, LessonService, ensure_aware

DAY = datetime(2027, 5, 1, tzinfo=CST)


def at(hour: int, minute: int = 0) -> datetime:
    return DAY + timedelta(hours=hour, minutes=minute)


def make_service(db: Session) -> LessonService:
    return LessonService(db, map_provider=MockMapProvider())


@pytest.mark.parametrize("bad_duration", [30, 75, 45, 0, 180])
def test_non_standard_duration_rejected(
    db: Session, coach, student_wangjing, bad_duration: int
) -> None:
    service = make_service(db)
    start = at(9)
    with pytest.raises(ValidationError):
        service.create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=start,
            end_at=start + timedelta(minutes=bad_duration),
            duration_minutes=bad_duration,
        )


def test_duration_must_match_start_end(db: Session, coach, student_wangjing) -> None:
    """填 90 分钟，但起止时间只有 60 分钟 —— 三个字段互相矛盾，必须拒绝。"""
    service = make_service(db)
    with pytest.raises(ValidationError):
        service.create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=at(9),
            end_at=at(10),
            duration_minutes=90,
        )


def test_end_before_start_rejected(db: Session, coach, student_wangjing) -> None:
    service = make_service(db)
    with pytest.raises(ValidationError):
        service.create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=at(10),
            end_at=at(9),
            duration_minutes=60,
        )


def test_cross_midnight_lesson_rejected(db: Session, coach, student_wangjing) -> None:
    """跨天课程一律拒绝：教练工作时间是当天的窗口，23:00-00:30 不可能在窗内。"""
    service = make_service(db)
    start = at(23)
    with pytest.raises(ConflictError) as exc:
        service.create(
            coach.id,
            student_id=student_wangjing.id,
            start_at=start,
            end_at=start + timedelta(minutes=90),
            duration_minutes=90,
        )
    assert exc.value.details["rule"] == "work_hours"


def test_utc_evening_maps_to_next_beijing_day() -> None:
    """UTC 23:00 = 北京次日 07:00，日期必须按北京时间归日。"""
    value = datetime(2027, 3, 1, 23, 0, tzinfo=UTC)
    assert ensure_aware(value).date().isoformat() == "2027-03-02"


@pytest.mark.parametrize("duration", [60, 90, 120])
def test_all_three_standard_durations_accepted(
    db: Session, coach, student_wangjing, duration: int
) -> None:
    service = make_service(db)
    start = at(9)
    lesson = service.create(
        coach.id,
        student_id=student_wangjing.id,
        start_at=start,
        end_at=start + timedelta(minutes=duration),
        duration_minutes=duration,
    )
    assert lesson.duration_minutes == duration
