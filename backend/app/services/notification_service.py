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
        phone=lesson.student.phone if lesson.student else None,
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
    notification.phone = student.phone
    last_error: Exception | None = None
    attempt = 0

    # 号码认证（pnvs）只能发验证码，走另一条分支：发送成功后在 payload 里记 out_id
    if not getattr(provider, "supports_notice", True):
        return _send_verify_code(db, notification, provider, sleep=sleep)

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


def _send_verify_code(
    db: Session,
    notification: Notification,
    provider,  # noqa: ANN001 - VerifyCodeProvider
    *,
    sleep=time.sleep,  # noqa: ANN001 - 测试注入
) -> Notification:
    """验证码通道的发送：与通知短信共用重试策略，只是"装进短信的东西"不同。"""
    student = notification.lesson.student if notification.lesson else None
    if student is None or not student.phone:
        notification.status = NotificationStatus.FAILED
        db.flush()
        return notification

    last_error: SmsError | None = None
    for attempt, delay in enumerate((0, *RETRY_DELAYS)):
        if delay:
            sleep(delay)
        try:
            result = provider.send_verify_code(student.phone)
        except SmsError as exc:
            last_error = exc
            notification.retry_count = attempt
            if not exc.retryable:
                break
            continue

        notification.retry_count = attempt
        notification.status = NotificationStatus.SENT
        notification.sent_at = datetime.now(CST)
        notification.provider_msg_id = result.message_id
        # 验证码短信里放不下课程内容：正文仍是排课信息（教练端可见），
        # 学员侧只能靠"打开链接 + 输码"，所以这里显式标记通道形态。
        notification.payload = {
            "verify": True,
            "out_id": result.out_id,
            "debug_code": result.debug_code,
        }
        notification.content = (
            f"{notification.content}\n[验证码短信] 已向 {student.phone} 发送 "
            f"{get_settings().sms_verify_code_length} 位验证码，"
            f"{get_settings().sms_verify_valid_minutes} 分钟内有效。"
        )
        db.flush()
        return notification

    notification.retry_count = attempt
    notification.status = NotificationStatus.FAILED
    db.flush()
    if last_error is not None:
        notification.content = f"{notification.content}\n[发送失败] {last_error.message}"
    return notification


def _get_notification(db: Session, notification_id: int) -> Notification:
    notification = db.get(Notification, notification_id)
    if notification is None:
        raise NotFoundError(f"通知 {notification_id} 不存在")
    return notification


def _mark_confirmed(db: Session, notification: Notification) -> Notification:
    """把课程与通知一起置为已确认。三个入口（链接、回执、验证码）共用。"""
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


def confirm(db: Session, token: str) -> Notification:
    """学员点确认链接 / 回执。幂等。"""
    notification = _get_notification(db, verify_token(token))
    if notification.confirmed_at is not None:
        return notification
    return _mark_confirmed(db, notification)


def confirm_with_code(
    db: Session,
    token: str,
    code: str,
    *,
    provider=None,  # noqa: ANN001 - VerifyCodeProvider，测试注入
) -> Notification:
    """验证码通道的确认：先核验，再回写。

    通知短信通道（mock/aliyun）没有验证码，`payload.verify` 不为真，
    这里直接确认，调用方不用关心通道差异。
    """
    notification = _get_notification(db, verify_token(token))
    if notification.confirmed_at is not None:
        return notification

    payload = notification.payload or {}
    if not payload.get("verify"):
        return _mark_confirmed(db, notification)

    student = notification.lesson.student if notification.lesson else None
    if student is None or not student.phone:
        raise ConflictError("学员不存在或没有手机号，无法核验验证码")

    provider = provider or get_sms_provider()
    try:
        passed = provider.check_verify_code(student.phone, code, payload.get("out_id"))
    except SmsError as exc:
        raise ConflictError(f"验证码核验失败：{exc.message}") from exc
    if not passed:
        raise ConflictError("验证码不正确或已过期，请让教练重新发送")
    return _mark_confirmed(db, notification)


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

    return _mark_confirmed(db, notification)


def list_for_lesson(db: Session, lesson_id: int) -> list[Notification]:
    return list(
        db.execute(
            select(Notification)
            .where(Notification.lesson_id == lesson_id)
            .order_by(Notification.id)
        ).scalars()
    )
