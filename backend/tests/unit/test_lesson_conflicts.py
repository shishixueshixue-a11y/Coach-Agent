"""冲突校验的 6 类边界。

手册 Day 2 的验收点就是这几条：完全重叠、部分重叠、间隔小于驾车时间、
间隔恰好等于驾车时间（应当通过）、相邻个人事务（不产生通勤约束）、跨天不冲突。
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.models import Lesson, Student
from app.models.enums import LessonType
from app.providers.map.base import GeoPoint
from app.providers.map.mock import MockMapProvider
from app.services.errors import ConflictError
from app.services.lesson_service import CST, LessonService

DAY = datetime(2027, 3, 1, tzinfo=CST)  # 固定的未来日期，和其他测试/种子数据互不干扰


def at(hour: int, minute: int = 0, day_offset: int = 0) -> datetime:
    return DAY + timedelta(days=day_offset, hours=hour, minutes=minute)


def make_service(db: Session) -> LessonService:
    return LessonService(db, map_provider=MockMapProvider())


def existing_lesson(db: Session, coach_id: int, student_wangjing: Student) -> Lesson:
    service = make_service(db)
    return service.create(
        coach_id,
        student_id=student_wangjing.id,
        start_at=at(9),
        end_at=at(10),
        duration_minutes=60,
    )


def test_exact_overlap_rejected(db: Session, coach, student_wangjing, student_zhongguancun) -> None:
    service = make_service(db)
    existing_lesson(db, coach.id, student_wangjing)

    with pytest.raises(ConflictError) as exc:
        service.create(
            coach.id,
            student_id=student_zhongguancun.id,
            start_at=at(9),
            end_at=at(10),
            duration_minutes=60,
        )
    assert exc.value.details["conflict_type"] == "overlap"


def test_partial_overlap_rejected(
    db: Session, coach, student_wangjing, student_zhongguancun
) -> None:
    service = make_service(db)
    existing_lesson(db, coach.id, student_wangjing)

    with pytest.raises(ConflictError) as exc:
        service.create(
            coach.id,
            student_id=student_zhongguancun.id,
            start_at=at(9, 30),
            end_at=at(10, 30),
            duration_minutes=60,
        )
    assert exc.value.details["conflict_type"] == "overlap"


def test_gap_shorter_than_travel_rejected(
    db: Session, coach, student_wangjing, student_zhongguancun
) -> None:
    service = make_service(db)
    existing_lesson(db, coach.id, student_wangjing)

    need = service.map.travel_minutes(
        GeoPoint(student_wangjing.lng, student_wangjing.lat),  # type: ignore[arg-type]
        GeoPoint(student_zhongguancun.lng, student_zhongguancun.lat),  # type: ignore[arg-type]
    )
    start = at(10) + timedelta(minutes=need - 1)

    with pytest.raises(ConflictError) as exc:
        service.create(
            coach.id,
            student_id=student_zhongguancun.id,
            start_at=start,
            end_at=start + timedelta(minutes=60),
            duration_minutes=60,
        )
    assert exc.value.details["conflict_type"] == "travel_buffer"
    assert exc.value.details["required_minutes"] == need
    assert exc.value.details["actual_minutes"] == need - 1


def test_gap_equal_to_travel_accepted(
    db: Session, coach, student_wangjing, student_zhongguancun
) -> None:
    service = make_service(db)
    existing_lesson(db, coach.id, student_wangjing)

    need = service.map.travel_minutes(
        GeoPoint(student_wangjing.lng, student_wangjing.lat),  # type: ignore[arg-type]
        GeoPoint(student_zhongguancun.lng, student_zhongguancun.lat),  # type: ignore[arg-type]
    )
    assert need > 10  # 望京到中关村不可能只需 10 分钟，确认 Mock 在算真实距离
    start = at(10) + timedelta(minutes=need)

    lesson = service.create(
        coach.id,
        student_id=student_zhongguancun.id,
        start_at=start,
        end_at=start + timedelta(minutes=60),
        duration_minutes=60,
    )
    assert lesson.id is not None


def test_adjacent_event_has_no_travel_constraint(
    db: Session, coach, student_wangjing, student_zhongguancun
) -> None:
    """个人事务（吃饭）占时间，但不该把后一节课往前挤。"""
    service = make_service(db)
    service.create(
        coach.id,
        lesson_type=LessonType.EVENT,
        start_at=at(9),
        end_at=at(10),
        duration_minutes=60,
        address="北京市海淀区中关村大街",
        lng=student_zhongguancun.lng,
        lat=student_zhongguancun.lat,
    )

    lesson = service.create(
        coach.id,
        student_id=student_wangjing.id,
        start_at=at(10, 5),
        end_at=at(11, 5),
        duration_minutes=60,
    )
    assert lesson.id is not None


def test_different_day_no_conflict(
    db: Session, coach, student_wangjing, student_zhongguancun
) -> None:
    service = make_service(db)
    existing_lesson(db, coach.id, student_wangjing)

    lesson = service.create(
        coach.id,
        student_id=student_zhongguancun.id,
        start_at=at(9, day_offset=1),
        end_at=at(10, day_offset=1),
        duration_minutes=60,
    )
    assert lesson.date != at(9).date()
