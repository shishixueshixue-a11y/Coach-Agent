"""排课确认的测试：确认才生成课程、发通知，且重复确认不会翻倍。"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models import Notification, Student
from app.scheduling.service import confirm_schedule, lessons_of_schedule, solve_and_persist
from app.scheduling.types import SolveRequest

WEEK_START = date(2027, 11, 1)  # 周一
WEEK_END = date(2027, 11, 7)  # 周日


def make_student(
    db: Session, coach_id: int, name: str, phone: str, lng: float, lat: float
) -> Student:
    student = Student(
        coach_id=coach_id,
        name=name,
        phone=phone,
        address=f"{name}的地址",
        city="北京",
        lng=lng,
        lat=lat,
        preferred_duration=60,
    )
    db.add(student)
    db.commit()
    return student


def test_confirm_creates_lessons_and_notifications(db: Session, coach) -> None:
    students = [
        make_student(db, coach.id, "甲", "13900000101", 116.48, 39.99),
        make_student(db, coach.id, "乙", "13900000102", 116.32, 39.98),
    ]
    request = SolveRequest(
        coach_id=coach.id,
        start_date=WEEK_START,
        end_date=WEEK_END,
        student_ids=[s.id for s in students],
        weekly_freq=1,
        seed=3,
    )
    notifications_before = db.query(Notification).count()

    schedule, result, violations = solve_and_persist(db, request)
    assert result.status == "optimal"
    assert violations == []

    # 求解阶段不能生成课程、不能发通知（只比较增量，库里可能有历史通知）
    assert lessons_of_schedule(db, coach.id, schedule.id) == []
    assert db.query(Notification).count() == notifications_before

    schedule, lessons, notifications = confirm_schedule(db, coach.id, schedule.id)

    assert schedule.status == "applied"
    assert len(lessons) == 2
    assert len(notifications) == 2
    assert all(item.status == "sent" for item in notifications)
    assert all(item.source == "schedule" for item in lessons)
    assert {(item.student_id) for item in lessons} == {s.id for s in students}


def test_confirm_is_idempotent(db: Session, coach) -> None:
    student = make_student(db, coach.id, "丙", "13900000103", 116.48, 39.99)
    request = SolveRequest(
        coach_id=coach.id,
        start_date=WEEK_START,
        end_date=WEEK_END,
        student_ids=[student.id],
        weekly_freq=1,
        seed=4,
    )
    schedule, _result, _violations = solve_and_persist(db, request)

    _schedule, first_lessons, first_notifications = confirm_schedule(db, coach.id, schedule.id)
    _schedule, second_lessons, second_notifications = confirm_schedule(db, coach.id, schedule.id)

    assert len(second_lessons) == len(first_lessons)
    assert len(second_notifications) == len(first_notifications)

    lesson_ids = [lesson.id for lesson in first_lessons]
    created_notifications = (
        db.query(Notification).filter(Notification.lesson_id.in_(lesson_ids)).count()
    )
    assert created_notifications == len(first_notifications), "重复确认不能重复生成通知"
