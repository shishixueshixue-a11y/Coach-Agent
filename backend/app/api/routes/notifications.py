"""通知相关接口：查询历史、重发、模拟回执。

发送动作本身由业务流程触发（排课确认 / 改课 / 手动重发），这里只做"看"和"补发"。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.config import get_settings
from app.models import Lesson, Notification
from app.schemas.notification import MockReceiptIn, NotificationOut
from app.services.errors import NotFoundError
from app.services.notification_service import (
    confirm_by_lesson,
    create_and_send,
    list_for_lesson,
    send_notification,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _to_out(item: Notification) -> NotificationOut:
    out = NotificationOut.model_validate(item)
    if item.confirm_token:
        base = get_settings().public_base_url.rstrip("/")
        out.confirm_url = f"{base}/confirm/{item.confirm_token}"
    return out


def _owned(db: Session, notification_id: int, coach_id: int) -> Notification:
    notification = db.get(Notification, notification_id)
    lesson = db.get(Lesson, notification.lesson_id) if notification else None
    if notification is None or lesson is None or lesson.coach_id != coach_id:
        # 越权一律 404，不区分"不存在"和"不是你的"
        raise NotFoundError(f"通知 {notification_id} 不存在")
    return notification


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    lesson_id: int = Query(..., description="课程 id"),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> list[NotificationOut]:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None or lesson.coach_id != coach_id:
        raise NotFoundError(f"课程 {lesson_id} 不存在")
    return [_to_out(item) for item in list_for_lesson(db, lesson_id)]


@router.post("/{notification_id}/send", response_model=NotificationOut)
def send_one(
    notification_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> NotificationOut:
    """发送一条"待发送"的通知（确认方案时选了不自动发的场景）。

    幂等：已经发过就直接返回，不会重复扣短信费。
    """
    notification = _owned(db, notification_id, coach_id)
    if notification.sent_at is None:
        send_notification(db, notification)
    db.commit()
    db.refresh(notification)
    return _to_out(notification)


class SendBatchIn(BaseModel):
    notification_ids: list[int]


@router.post("/send-batch")
def send_batch(
    payload: SendBatchIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    """批量发送"待发送"的通知：一条失败不影响其他，返回三桶结果。"""
    sent: list[int] = []
    skipped: list[int] = []
    failed: list[dict] = []

    for notification_id in payload.notification_ids:
        try:
            notification = _owned(db, notification_id, coach_id)
        except NotFoundError:
            failed.append({"id": notification_id, "reason": "通知不存在"})
            continue
        if notification.sent_at is not None:
            skipped.append(notification_id)
            continue
        send_notification(db, notification)
        if notification.status == "failed":
            failed.append({"id": notification_id, "reason": "发送失败"})
        else:
            sent.append(notification_id)

    db.commit()
    return {"sent": sent, "skipped": skipped, "failed": failed}


@router.post("/{notification_id}/resend", response_model=NotificationOut)
def resend(
    notification_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> NotificationOut:
    """重发一条通知：新建一条并发送，旧记录保留（历史可追溯）。

    注意：旧记录的确认链接目前仍然有效——要彻底作废旧链接，
    需要给通知加 cancelled 状态（见 docs/notifications-design.md）。
    """
    notification = _owned(db, notification_id, coach_id)
    lesson = db.get(Lesson, notification.lesson_id)
    if lesson is None:
        raise NotFoundError("课程不存在")

    fresh = create_and_send(db, lesson)
    db.commit()
    db.refresh(fresh)
    return _to_out(fresh)


@router.post("/mock-receipt")
def mock_receipt(
    payload: MockReceiptIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    """模拟学员回执：不走链接也能把课程标记为"学生已确认"。

    手册明确要求提供"模拟回执的命令或接口"，这条就是给验收用的。
    验证码通道用它可以把"学员输码"这一步跳过去，方便演示。

    注意：必须校验课程归属——否则任何登录用户都能拿自增 lesson_id
    把别人教练的课改成已确认。
    """
    lesson = db.get(Lesson, payload.lesson_id)
    if lesson is None or lesson.coach_id != coach_id:
        raise NotFoundError(f"课程 {payload.lesson_id} 不存在")
    notification = confirm_by_lesson(db, payload.lesson_id)
    db.commit()
    return {
        "lesson_id": payload.lesson_id,
        "confirmed": True,
        "confirmed_at": notification.confirmed_at.isoformat()
        if notification.confirmed_at
        else None,
    }
