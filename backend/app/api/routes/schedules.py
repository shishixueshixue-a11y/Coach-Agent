"""排课接口。

业务上的"无解"不是 HTTP 错误：请求本身合法，只是排不出来，
所以返回 200 + status=infeasible + 原因列表，让前端展示"谁排不进去、为什么"。
只有参数不合法（周期太长、学员不存在）才是 422。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.scheduling.service import solve_and_persist
from app.scheduling.types import SolveRequest
from app.schemas.schedule import ScheduleSolveIn, ScheduleSolveOut
from app.services.errors import ValidationError

router = APIRouter(prefix="/schedules", tags=["schedules"])


@router.post("/solve", response_model=ScheduleSolveOut)
def solve_schedule(
    payload: ScheduleSolveIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> ScheduleSolveOut:
    request = SolveRequest(coach_id=coach_id, **payload.model_dump())
    try:
        schedule, result, violations = solve_and_persist(db, request)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc

    body = result.to_dict()
    return ScheduleSolveOut(
        schedule_id=schedule.id,
        status=result.status,
        objective_value=result.objective_value,
        total_travel_minutes=result.total_travel_minutes,
        preference_penalty=result.preference_penalty,
        solve_seconds=round(result.solve_seconds, 3),
        days=body["days"],
        infeasible=body["infeasible"],
        violations=violations,
    )


@router.post("/{schedule_id}/confirm")
def confirm_schedule_endpoint(
    schedule_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    """教练确认排课方案：生成课程并批量发通知（Mock）。

    这是"教练确认之前不得发送任何通知"的落点，也是闭环的起点。
    """
    from app.scheduling.service import confirm_schedule

    schedule, lessons, notifications = confirm_schedule(db, coach_id, schedule_id)
    return {
        "schedule_id": schedule.id,
        "schedule_status": schedule.status,
        "lessons_created": len(lessons),
        "notifications": [
            {
                "id": item.id,
                "lesson_id": item.lesson_id,
                "status": item.status,
                "retry_count": item.retry_count,
            }
            for item in notifications
        ],
        "confirm_links": [f"{item.confirm_token}" for item in notifications if item.confirm_token],
    }
