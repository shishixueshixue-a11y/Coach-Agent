"""求解器测试：可行性、约束生效、独立性、无解可解释、目标值自洽。

测试用固定的整周（周一到周日），因为"整周必须排够 weekly_freq 节"这条约束
只在完整周生效；用 3 天窗口会让模型合法地一节课都不排，测试就失去意义。
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.models import Student
from app.scheduling.service import solve_and_persist
from app.scheduling.types import SolveRequest

# 2027-03-01 是周一，07 是周日 —— 固定日期避免"跑测试那天恰好跨周"
WEEK_START = date(2027, 3, 1)
WEEK_END = date(2027, 3, 7)


def make_student(
    db: Session,
    coach_id: int,
    name: str,
    phone: str,
    lng: float,
    lat: float,
    duration: int = 60,
    availability: dict | None = None,
) -> Student:
    student = Student(
        coach_id=coach_id,
        name=name,
        phone=phone,
        address=f"{name}的地址",
        city="北京",
        lng=lng,
        lat=lat,
        preferred_duration=duration,
        availability=availability,
    )
    db.add(student)
    db.commit()
    return student


def request_for(coach_id: int, students: list[Student], **overrides) -> SolveRequest:
    payload = {
        "coach_id": coach_id,
        "start_date": WEEK_START,
        "end_date": WEEK_END,
        "student_ids": [s.id for s in students],
        "weekly_freq": 1,
        "seed": 7,
        "max_seconds": 10.0,
    }
    payload.update(overrides)
    return SolveRequest(**payload)


def test_solves_week_and_each_student_once(db: Session, coach) -> None:
    students = [
        make_student(db, coach.id, "甲", "13900000001", 116.48, 39.99),
        make_student(db, coach.id, "乙", "13900000002", 116.32, 39.98, duration=90),
        make_student(db, coach.id, "丙", "13900000003", 116.66, 39.91, duration=120),
    ]

    schedule, result, violations = solve_and_persist(db, request_for(coach.id, students))

    assert result.status == "optimal"
    assert violations == [], violations
    assert schedule.status == "solved"
    assert schedule.objective_value == result.objective_value
    assert result.solve_seconds < 30

    scheduled = [stop.student_id for day in result.days for stop in day.stops]
    assert sorted(scheduled) == sorted(s.id for s in students), "每人恰好一节"


def test_availability_keeps_lesson_on_allowed_day(db: Session, coach) -> None:
    only_monday = make_student(
        db,
        coach.id,
        "只周一",
        "13900000011",
        116.48,
        39.99,
        availability={"allowed_days": [1]},
    )

    _schedule, result, violations = solve_and_persist(db, request_for(coach.id, [only_monday]))

    assert result.status == "optimal"
    assert violations == []
    days = [day for day in result.days if day.stops]
    assert len(days) == 1
    assert days[0].date.isoweekday() == 1


def test_infeasible_when_no_allowed_day_in_range(db: Session, coach) -> None:
    only_sunday = make_student(
        db,
        coach.id,
        "只周日",
        "13900000021",
        116.48,
        39.99,
        availability={"allowed_days": [7]},
    )
    other = make_student(db, coach.id, "其他人", "13900000022", 116.32, 39.98)

    # 周期只到周六，排除周日
    request = request_for(coach.id, [only_sunday, other], end_date=date(2027, 3, 6))
    _schedule, result, _violations = solve_and_persist(db, request)

    assert result.status == "infeasible", "周日学员不该被悄悄跳过"
    reasons = " ".join(item.reason for item in result.infeasible)
    assert "只周日" in reasons or "星期" in reasons


def test_objective_equals_travel_plus_penalty(db: Session, coach) -> None:
    student = make_student(
        db,
        coach.id,
        "偏好下午",
        "13900000031",
        116.32,
        39.98,
        availability={"preferred_window": ["14:00", "18:00"]},
    )

    _schedule, result, violations = solve_and_persist(db, request_for(coach.id, [student]))

    assert result.status == "optimal"
    assert violations == []
    assert result.objective_value == (result.total_travel_minutes or 0) + (
        result.preference_penalty or 0
    )


def test_inactive_student_excluded_with_reason(db: Session, coach) -> None:
    active = make_student(db, coach.id, "活跃", "13900000041", 116.48, 39.99)
    paused = make_student(db, coach.id, "暂停", "13900000042", 116.32, 39.98)
    paused.status = "paused"
    db.commit()

    _schedule, result, _violations = solve_and_persist(db, request_for(coach.id, [active, paused]))

    assert result.status in {"optimal", "feasible"}
    assert all(item.student_id != paused.id for day in result.days for item in day.stops)
    assert any(item.student_id == paused.id for item in result.infeasible)


def test_invalid_request_rejected(db: Session, coach) -> None:
    with pytest.raises(ValueError):
        solve_and_persist(
            db,
            SolveRequest(
                coach_id=coach.id,
                start_date=WEEK_END,
                end_date=WEEK_START,  # 结束早于开始
                student_ids=[1],
            ),
        )


# ---------------- 学员偏好：星期与短窗口 ----------------

from app.scheduling.model import (  # noqa: E402
    StudentSpec,
    effective_allowed_days,
    precheck,
)
from app.scheduling.timeutil import date_range  # noqa: E402


def test_effective_allowed_days_intersects_availability_and_preference() -> None:
    spec = StudentSpec(
        id=1,
        name="小西",
        duration=90,
        availability={"allowed_days": [1, 2, 3, 4, 5]},
        preferred_weekdays=[1, 3, 5, 7],
    )
    assert effective_allowed_days(spec) == {1, 3, 5}


def test_effective_allowed_days_prefers_explicit_preference_when_no_hard_rule() -> None:
    spec = StudentSpec(id=1, name="小西", duration=90, preferred_weekdays=[2, 4])
    assert effective_allowed_days(spec) == {2, 4}


def test_precheck_rejects_empty_intersection() -> None:
    days = date_range(date(2026, 12, 7), date(2026, 12, 13))
    spec = StudentSpec(
        id=1,
        name="小西",
        duration=90,
        availability={"allowed_days": [1, 2]},
        preferred_weekdays=[5, 6],
    )
    problems = precheck(
        [spec],
        days,
        weekly_freq=1,
        daily_max_minutes=480,
        work_start_minute=480,
        work_end_minute=1200,
    )
    assert any("没有交集" in p.reason for p in problems)


# ---------------- H4 / 软偏好 / 已有课程 / 校验器 ----------------


def test_window_outside_work_hours_is_infeasible(db: Session, coach) -> None:
    """学员窗口在教练上班时间之外：必须无解，不能"排到窗口外"。"""
    student = make_student(
        db,
        coach.id,
        "清晨",
        "13900000051",
        116.48,
        39.99,
        availability={"allowed_window": ["06:00", "07:00"]},
    )

    _schedule, result, _violations = solve_and_persist(db, request_for(coach.id, [student]))

    assert result.status == "infeasible"
    assert any("交集" in item.reason for item in result.infeasible)


def test_soft_preference_outside_work_window_still_solves(db: Session, coach) -> None:
    """偏好 20:00 之后只是惩罚项，不该把整周变成无解。"""
    student = make_student(
        db,
        coach.id,
        "偏好晚上",
        "13900000052",
        116.48,
        39.99,
        availability={"preferred_window": ["20:00", "21:00"]},
    )

    _schedule, result, violations = solve_and_persist(db, request_for(coach.id, [student]))

    assert result.status in {"optimal", "feasible"}, result.infeasible
    assert violations == []


def test_existing_lesson_blocks_conflicting_slot(db: Session, coach) -> None:
    """周期内已有的课程必须占住时间，新方案不能排到它身上。"""
    from datetime import datetime

    from app.models import Lesson
    from app.services.lesson_service import CST

    student = make_student(
        db,
        coach.id,
        "只周一",
        "13900000053",
        116.48,
        39.99,
        availability={"allowed_days": [1]},
    )
    existing = Lesson(
        coach_id=coach.id,
        student_id=student.id,
        date=WEEK_START,
        start_at=datetime(2027, 3, 1, 8, 0, tzinfo=CST),
        end_at=datetime(2027, 3, 1, 9, 0, tzinfo=CST),
        duration_minutes=60,
        status="pending",
        type="lesson",
        address=student.address,
        lng=student.lng,
        lat=student.lat,
    )
    db.add(existing)
    db.commit()

    _schedule, result, violations = solve_and_persist(db, request_for(coach.id, [student]))

    assert result.status in {"optimal", "feasible"}, result.infeasible
    assert violations == []
    monday = next(day for day in result.days if day.date == WEEK_START)
    assert monday.stops, "周一仍应能排在已有课程之后"
    assert monday.stops[0].start_minute >= 60, "不能与 08:00-09:00 的已有课程重叠"


def test_validator_requires_target_in_short_window() -> None:
    """不足一整周时，模型要求排够 min(freq, 可上课天数)，校验器必须同口径。"""
    from app.scheduling.types import DayPlan, SolveResult
    from app.scheduling.validator import validate

    days = date_range(date(2027, 3, 1), date(2027, 3, 3))  # 周一到周三
    spec = StudentSpec(id=1, name="甲", duration=60)
    request = SolveRequest(
        coach_id=1,
        start_date=days[0],
        end_date=days[-1],
        student_ids=[1],
        weekly_freq=1,
    )
    empty = SolveResult(
        status="optimal", days=[DayPlan(date=day) for day in days], total_travel_minutes=0
    )
    problems = validate(
        request,
        [spec],
        days,
        [[0, 10], [10, 0]],
        empty,
        work_start_minute=480,
        work_end_minute=1200,
        weekly_freq=1,
        daily_max_minutes=480,
        return_to_depot=True,
    )
    assert any("应为" in item for item in problems), problems
