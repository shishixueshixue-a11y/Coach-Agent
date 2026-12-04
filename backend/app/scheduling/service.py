"""排课任务的编排层：求解 + 独立校验 + 落 schedules 表。

注意：**这里不生成 lessons**。教练确认方案（Day 5/6）之后才落课程，
否则一次驳回就会在库里留下一堆待清理的脏课程。
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Coach, Lesson, Notification, Schedule
from app.models.enums import LessonSource, ScheduleStatus
from app.scheduling.solver import solve
from app.scheduling.types import SolveRequest, SolveResult
from app.scheduling.validator import validate
from app.services.errors import ConflictError, NotFoundError

logger = logging.getLogger(__name__)


def solve_and_persist(
    db: Session, request: SolveRequest
) -> tuple[Schedule, SolveResult, list[str]]:
    context: dict = {}
    result = solve(db, request, context_out=context)

    violations: list[str] = []
    if result.status in {"optimal", "feasible"} and context:
        violations = validate(
            request,
            context["specs"],
            context["days"],
            context["matrix"],
            result,
            work_start_minute=context["work_start_minute"],
            work_end_minute=context["work_end_minute"],
            weekly_freq=request.weekly_freq,
            daily_max_minutes=request.daily_max_minutes or context["daily_max_minutes"],
            return_to_depot=request.return_to_depot,
        )

    payload = result.to_dict()
    payload["violations"] = violations
    if violations:
        logger.warning("排课结果未通过独立校验，不允许确认：%s", violations)

    # 校验器是最后一道闸门：它不通过就不能确认。之前 violations 只回给前端展示，
    # 教练仍能一键落课，等于校验器形同虚设。
    ok = result.status in {"optimal", "feasible"} and not violations
    schedule = Schedule(
        coach_id=request.coach_id,
        start_date=request.start_date,
        end_date=request.end_date,
        student_ids=list(request.student_ids),
        config={
            "weekly_freq": request.weekly_freq,
            "daily_max_minutes": request.daily_max_minutes,
            "default_duration": request.default_duration,
            "seed": request.seed,
            "max_seconds": request.max_seconds,
            "return_to_depot": request.return_to_depot,
        },
        status=ScheduleStatus.SOLVED if ok else ScheduleStatus.FAILED,
        objective_value=result.objective_value,
        total_travel_minutes=result.total_travel_minutes,
        result=payload,
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    return schedule, result, violations


def lessons_of_schedule(db: Session, coach_id: int, schedule_id: int) -> list[Lesson]:
    return list(
        db.execute(
            select(Lesson)
            .where(Lesson.schedule_id == schedule_id, Lesson.coach_id == coach_id)
            .order_by(Lesson.start_at)
        ).scalars()
    )


def confirm_schedule(
    db: Session, coach_id: int, schedule_id: int, *, auto_send: bool = True
) -> tuple[Schedule, list[Lesson], list[Notification]]:
    """教练确认排课方案 → 生成课程 →（可选）批量发通知。

    `auto_send=False` 时只生成"待发送"的通知记录，由前端逐人点「发送通知」——
    教练可以先核对每个人的时间地点，再决定发给谁。

    这是"教练确认之前不得发送任何通知"的落点：求解阶段只写 schedules，
    所有 lessons 与 notifications 都在这里产生。
    幂等：重复确认不会再生成一批课程，也不会重复发短信。
    """
    from app.services.lesson_service import CST, LessonService
    from app.services.notification_service import create_notification, send_notification

    # 行锁：双击"确认方案"时两个请求都会读到 SOLVED，没有锁就会建两套课、
    # 发两遍短信。锁住这一行后再走"读状态 → 建课 → 改状态"。
    schedule = db.execute(
        select(Schedule).where(Schedule.id == schedule_id).with_for_update()
    ).scalar_one_or_none()
    if schedule is None or schedule.coach_id != coach_id:
        raise NotFoundError(f"排课任务 {schedule_id} 不存在")

    if schedule.status == ScheduleStatus.APPLIED:
        lessons = lessons_of_schedule(db, coach_id, schedule_id)
        notifications = [
            item for lesson in lessons for item in lesson.notifications
        ]
        return schedule, lessons, notifications

    if schedule.status != ScheduleStatus.SOLVED:
        raise ConflictError(
            f"排课任务当前是 {schedule.status}，只有 solved 状态可以确认",
            schedule_status=schedule.status,
        )

    payload = schedule.result or {}
    coach = db.get(Coach, coach_id)
    if coach is None:
        raise NotFoundError(f"教练 {coach_id} 不存在")
    # start_minute 是「相对上班时间」的分钟数，必须加回 work_start，
    # 否则 09:00 的课会被算成 00:00+60 = 01:00（真踩过）。
    base = coach.work_start
    service = LessonService(db)
    lessons: list[Lesson] = []

    for day in payload.get("days", []):
        day_date = date.fromisoformat(day["date"])
        for stop in day.get("stops", []):
            start = datetime.combine(day_date, base, tzinfo=CST) + timedelta(
                minutes=stop["start_minute"]
            )
            lessons.append(
                service.create(
                    coach_id,
                    student_id=stop["student_id"],
                    start_at=start,
                    end_at=start + timedelta(minutes=stop["duration_minutes"]),
                    duration_minutes=stop["duration_minutes"],
                    source=LessonSource.SCHEDULE,
                    schedule_id=schedule.id,
                )
            )

    schedule.status = ScheduleStatus.APPLIED
    notifications = [create_notification(db, lesson) for lesson in lessons]
    # 先提交"课程 + 待发通知"，再真正发短信。
    # 反过来的话，短信已经发出去、事务却可能回滚：学员收到链接，点开 404。
    db.commit()

    if auto_send:
        for item in notifications:
            try:
                send_notification(db, item)
            except Exception:  # noqa: BLE001 - 单条失败不能拖垮整批
                logger.exception("确认方案后发送通知失败 notification=%s", item.id)
        db.commit()

    return schedule, lessons, notifications
