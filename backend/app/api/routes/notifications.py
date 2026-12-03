"""通知相关接口：模拟回执 + 查询通知历史。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.models import Lesson
from app.schemas.notification import MockReceiptIn, NotificationOut
from app.services.errors import NotFoundError
from app.services.notification_service import confirm_by_lesson, list_for_lesson

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    lesson_id: int = Query(..., description="课程 id"),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> list[NotificationOut]:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None or lesson.coach_id != coach_id:
        raise NotFoundError(f"课程 {lesson_id} 不存在")
    return [NotificationOut.model_validate(item) for item in list_for_lesson(db, lesson_id)]


@router.post("/mock-receipt")
def mock_receipt(
    payload: MockReceiptIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    """模拟学员回执：不走链接也能把课程标记为"学生已确认"。

    手册明确要求提供"模拟回执的命令或接口"，这条就是给验收用的。
    """
    notification = confirm_by_lesson(db, payload.lesson_id)
    db.commit()
    return {
        "lesson_id": payload.lesson_id,
        "confirmed": True,
        "confirmed_at": notification.confirmed_at.isoformat()
        if notification.confirmed_at
        else None,
    }
