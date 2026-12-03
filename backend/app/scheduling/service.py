"""排课任务的编排层：求解 + 独立校验 + 落 schedules 表。

注意：**这里不生成 lessons**。教练确认方案（Day 5/6）之后才落课程，
否则一次驳回就会在库里留下一堆待清理的脏课程。
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Schedule
from app.models.enums import ScheduleStatus
from app.scheduling.solver import solve
from app.scheduling.types import SolveRequest, SolveResult
from app.scheduling.validator import validate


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
        status=ScheduleStatus.SOLVED
        if result.status in {"optimal", "feasible"}
        else ScheduleStatus.FAILED,
        objective_value=result.objective_value,
        total_travel_minutes=result.total_travel_minutes,
        result=payload,
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    return schedule, result, violations
