"""通知与确认：签发链接、发送（含重试）、回执回写。

三条业务规则：
1. 一节课可以有多条通知（改课重发），历史不覆盖；
2. 发送失败要重试并记录 retry_count，最终 failed 要能在页面上看到；
3. 确认链接是**一次性**的：已确认过再点只提示"已确认"，不会重复改状态。
"""

from __future__ import annotations

import time
from datetime import datetime

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Coach, Lesson, Notification
from app.models.enums import LessonStatus, NotificationStatus
from app.providers.sms import SmsProvider, get_sms_provider
from app.providers.sms.base import SmsError
from app.services.errors import ConflictError, NotFoundError
from app.services.lesson_service import CST

TOKEN_SALT = "lesson-confirm"
TOKEN_MAX_AGE_SECONDS = 7 * 24 * 3600
RETRY_DELAYS = (1, 5, 30)
_WEEKDAYS = "一二三四五六日"


class TokenError(ValueError):
    """链接过期、被篡改、或找不到对应通知。"""


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().jwt_secret, salt=TOKEN_SALT)


def issue_token(notification_id: int) -> str:
    return _serializer().dumps({"nid": notification_id})


def verify_token(token: str) -> int:
    try:
        data = _serializer().loads(token, max_age=TOKEN_MAX_AGE_SECONDS)
    except SignatureExpired as exc:
        raise TokenError("确认链接已过期（7 天内有效），请联系教练重新发送") from exc
    except BadSignature as exc:
        raise TokenError("确认链接无效，请核对后重试") from exc
    try:
        return int(data["nid"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TokenError("确认链接内容异常") from exc


def render_content(lesson: Lesson, coach_name: str, link: str | None) -> str:
    student = lesson.student
    who = student.name if student else "学员"
    start = lesson.start_at.astimezone(CST)
    end = lesson.end_at.astimezone(CST)
    when = (
        f"{start.month}月{start.day}日（周{_WEEKDAYS[start.weekday()]}）{start:%H:%M}-{end:%H:%M}"
    )
    address = lesson.address or "待定"
    text = (
        f"【陪练助手】{who}学员，你的教练{coach_name}为您安排了驾驶课："
        f"{when}，接送地点：{address}。"
    )
    return f"{text}点击链接去确认：{link}" if link else text


def create_notification(db: Session, lesson: Lesson, *, template: str = "schedule") -> Notification:
    coach = db.get(Coach, lesson.coach_id)
    coach_name = coach.name if coach and coach.name else "教练"

    notification = Notification(
        lesson_id=lesson.id,
        channel="mock",
        template=template,
        content="",
        status=NotificationStatus.PENDING,
    )
    db.add(notification)
    db.flush()  # 需要 id 才能签 token

    token = issue_token(notification.id)
    base = get_settings().public_base_url.rstrip("/")
    notification.confirm_token = token
    notification.content = render_content(lesson, coach_name, f"{base}/confirm/{token}")
    db.flush()
    return notification


def send_notification(
    db: Session,
    notification: Notification,
    *,
    provider: SmsProvider | None = None,
    sleep=time.sleep,  # noqa: ANN001 - 测试注入
) -> Notification:
    """发送并落状态。已经发过的不重复发（幂等）。"""
    if notification.sent_at is not None:
        return notification

    lesson = db.get(Lesson, notification.lesson_id)
    student = lesson.student if lesson else None
    if student is None or not student.phone:
        notification.status = NotificationStatus.FAILED
        db.flush()
        return notification

    provider = provider or get_sms_provider()
    notification.channel = provider.name
    last_error: Exception | None = None
    attempt = 0

    for attempt, delay in enumerate((0, *RETRY_DELAYS)):
        if delay:
            sleep(delay)
        try:
            result = provider.send(student.phone, notification.content)
        except SmsError as exc:
            last_error = exc
            # retry_count = 实际重试次数 = 已尝试次数 - 1（首次不算重试）
            notification.retry_count = attempt
            if not exc.retryable:
                break
            continue
        else:
            notification.retry_count = attempt
            notification.status = NotificationStatus.SENT
            notification.sent_at = datetime.now(CST)
            notification.provider_msg_id = result.message_id
            db.flush()
            return notification

    notification.retry_count = attempt
    notification.status = NotificationStatus.FAILED
    db.flush()
    if last_error is not None:
        notification.content = f"{notification.content}\n[发送失败] {last_error}"
    return notification


def create_and_send(db: Session, lesson: Lesson) -> Notification:
    notification = create_notification(db, lesson)
    return send_notification(db, notification)


def _get_notification(db: Session, notification_id: int) -> Notification:
    notification = db.get(Notification, notification_id)
    if notification is None:
        raise NotFoundError(f"通知 {notification_id} 不存在")
    return notification


def confirm(db: Session, token: str) -> Notification:
    """学员点确认链接 / 回执。幂等。"""
    notification = _get_notification(db, verify_token(token))
    if notification.confirmed_at is not None:
        return notification

    lesson = db.get(Lesson, notification.lesson_id)
    if lesson is None:
        raise NotFoundError("课程不存在")
    if lesson.status in {LessonStatus.CANCELLED, LessonStatus.COMPLETED}:
        raise ConflictError(f"课程当前是 {lesson.status}，无法确认")

    lesson.status = LessonStatus.CONFIRMED
    notification.status = NotificationStatus.CONFIRMED
    notification.confirmed_at = datetime.now(CST)
    db.flush()
    return notification


def confirm_by_lesson(db: Session, lesson_id: int) -> Notification:
    """模拟回执用：没有 token 也能触发一次确认。"""
    notification = db.execute(
        select(Notification)
        .where(Notification.lesson_id == lesson_id)
        .order_by(Notification.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if notification is None:
        lesson = db.get(Lesson, lesson_id)
        if lesson is None:
            raise NotFoundError(f"课程 {lesson_id} 不存在")
        notification = create_notification(db, lesson)

    if notification.confirmed_at is not None:
        return notification

    lesson = db.get(Lesson, notification.lesson_id)
    if lesson is None:
        raise NotFoundError("课程不存在")
    if lesson.status in {LessonStatus.CANCELLED, LessonStatus.COMPLETED}:
        raise ConflictError(f"课程当前是 {lesson.status}，无法确认")

    lesson.status = LessonStatus.CONFIRMED
    notification.status = NotificationStatus.CONFIRMED
    notification.confirmed_at = datetime.now(CST)
    db.flush()
    return notification


def list_for_lesson(db: Session, lesson_id: int) -> list[Notification]:
    return list(
        db.execute(
            select(Notification)
            .where(Notification.lesson_id == lesson_id)
            .order_by(Notification.id)
        ).scalars()
    )
