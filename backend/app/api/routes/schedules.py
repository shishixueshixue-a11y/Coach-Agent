"""排课接口。

业务上的"无解"不是 HTTP 错误：请求本身合法，只是排不出来，
所以返回 200 + status=infeasible + 原因列表，让前端展示"谁排不进去、为什么"。
只有参数不合法（周期太长、学员不存在）才是 422。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.config import get_settings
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


class ConfirmIn(BaseModel):
    """确认方案时的选项。

    auto_send=False（前端默认）：只生成课程与"待发送"通知，由教练逐人点发送；
    auto_send=True：保持旧行为，确认即批量发送。
    """

    auto_send: bool = True


@router.post("/{schedule_id}/confirm")
def confirm_schedule_endpoint(
    schedule_id: int,
    payload: ConfirmIn | None = None,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    """教练确认排课方案：生成课程，按需发通知。

    这是"教练确认之前不得发送任何通知"的落点，也是闭环的起点。
    """
    from app.scheduling.service import confirm_schedule

    auto_send = payload.auto_send if payload is not None else True
    schedule, lessons, notifications = confirm_schedule(
        db, coach_id, schedule_id, auto_send=auto_send
    )
    lesson_by_id = {lesson.id: lesson for lesson in lessons}
    base_url = get_settings().public_base_url.rstrip("/")

    def _noti(item) -> dict:  # noqa: ANN001 - Notification
        lesson = lesson_by_id.get(item.lesson_id)
        return {
            "id": item.id,
            "lesson_id": item.lesson_id,
            "status": item.status,
            "retry_count": item.retry_count,
            "channel": item.channel,
            "student_name": lesson.student.name if lesson and lesson.student else None,
            "start_at": lesson.start_at.isoformat() if lesson else None,
            "phone": item.phone,
            # 验证码通道：学员要在确认页输入短信里的 6 位数字
            "verify": bool((item.payload or {}).get("verify")),
            "confirm_url": (
                f"{base_url}/confirm/{item.confirm_token}" if item.confirm_token else None
            ),
            "content": item.content,
        }

    return {
        "schedule_id": schedule.id,
        "schedule_status": schedule.status,
        "lessons_created": len(lessons),
        "notifications": [_noti(item) for item in notifications],
        "confirm_links": [f"{item.confirm_token}" for item in notifications if item.confirm_token],
    }
