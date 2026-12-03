"""通知与确认的单元测试：token、发送、重试、回执。"""

from __future__ import annotations

from datetime import datetime

import pytest

from app.models import Lesson
from app.providers.sms.base import SendResult, SmsError
from app.services import notification_service as svc
from app.services.lesson_service import CST, LessonService
from app.services.notification_service import (
    TokenError,
    confirm,
    confirm_by_lesson,
    create_and_send,
    issue_token,
    verify_token,
)

DAY = datetime(2027, 10, 4, tzinfo=CST)  # 2027-10-04 周一


class FlakyProvider:
    name = "flaky"

    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.calls = 0

    def send(self, phone: str, content: str) -> SendResult:
        self.calls += 1
        if self.calls <= self.failures:
            raise SmsError("网关超时")
        return SendResult(message_id=f"flaky-{self.calls}", ok=True)


def make_lesson(db, coach, student_wangjing) -> Lesson:  # noqa: ANN001
    return LessonService(db).create(
        coach.id,
        student_id=student_wangjing.id,
        start_at=DAY.replace(hour=9),
        end_at=DAY.replace(hour=10),
        duration_minutes=60,
    )


def test_token_roundtrip_and_tamper() -> None:
    token = issue_token(42)
    assert verify_token(token) == 42

    with pytest.raises(TokenError):
        verify_token(token + "x")


def test_token_expiry(monkeypatch) -> None:
    token = issue_token(7)
    monkeypatch.setattr(svc, "TOKEN_MAX_AGE_SECONDS", -1)
    with pytest.raises(TokenError) as exc:
        verify_token(token)
    assert "过期" in str(exc.value)


def test_create_and_send_with_mock_provider(db, coach, student_wangjing) -> None:
    lesson = make_lesson(db, coach, student_wangjing)

    notification = create_and_send(db, lesson)

    assert notification.status == "sent"
    assert notification.sent_at is not None
    assert "/confirm/" in notification.content
    assert student_wangjing.name in notification.content
    assert notification.confirm_token


def test_retry_then_success(db, coach, student_wangjing) -> None:
    lesson = make_lesson(db, coach, student_wangjing)
    notification = svc.create_notification(db, lesson)
    provider = FlakyProvider(failures=2)

    svc.send_notification(db, notification, provider=provider, sleep=lambda _s: None)

    assert provider.calls == 3
    assert notification.retry_count == 2
    assert notification.status == "sent"


def test_all_retries_fail_marks_failed(db, coach, student_wangjing) -> None:
    lesson = make_lesson(db, coach, student_wangjing)
    notification = svc.create_notification(db, lesson)
    provider = FlakyProvider(failures=99)

    svc.send_notification(db, notification, provider=provider, sleep=lambda _s: None)

    assert notification.status == "failed"
    assert notification.retry_count == 3
    assert "发送失败" in notification.content


def test_confirm_via_token_updates_lesson(db, coach, student_wangjing) -> None:
    lesson = make_lesson(db, coach, student_wangjing)
    notification = create_and_send(db, lesson)
    token = notification.confirm_token
    assert token

    confirmed = confirm(db, token)
    assert confirmed.confirmed_at is not None
    assert lesson.status == "confirmed"

    # 幂等：再点一次不报错、状态不变
    again = confirm(db, token)
    assert again.id == confirmed.id


def test_confirm_by_lesson_creates_notification_if_missing(db, coach, student_wangjing) -> None:
    lesson = make_lesson(db, coach, student_wangjing)

    notification = confirm_by_lesson(db, lesson.id)

    assert lesson.status == "confirmed"
    assert notification.confirmed_at is not None
