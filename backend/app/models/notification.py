"""通知记录（P0 用 Mock 短信，但表结构与真实短信一致）。

一节课可能有多条通知：初发一条，改课后重发一条，取消再发一条。
所以不是"一节课一条"，而是"一节课 N 条按时间排序"。confirm_token 放在通知上，
因为"这一次通知带的确认链接"才是唯一可消费的凭证（重发后旧链接失效）。
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import NotificationStatus, in_clause


class Notification(TimestampMixin, Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lesson_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False
    )

    channel: Mapped[str] = mapped_column(
        String(8), default="mock", server_default="mock", nullable=False
    )
    template: Mapped[str | None] = mapped_column(String(64))
    content: Mapped[str] = mapped_column(Text, nullable=False)

    # 发送时的手机号快照：学员之后换号，历史通知仍能还原"发给了谁"
    phone: Mapped[str | None] = mapped_column(String(20))
    # 通道相关的附加信息：验证码通道存 {"out_id": ..., "verify": true}
    payload: Mapped[dict | None] = mapped_column(JSONB)

    status: Mapped[str] = mapped_column(
        String(16), default=NotificationStatus.PENDING, server_default="pending", nullable=False
    )
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    provider_msg_id: Mapped[str | None] = mapped_column(String(64))

    # 学员确认页的一次性 token（含 lesson_id + 过期时间，由 itsdangerous 签发）
    confirm_token: Mapped[str | None] = mapped_column(String(128), unique=True)

    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    lesson: Mapped["Lesson"] = relationship(back_populates="notifications")  # noqa: F821

    __table_args__ = (
        CheckConstraint(
            f"status IN ({in_clause(NotificationStatus)})", name="ck_notifications_status"
        ),
        Index("ix_notifications_lesson", "lesson_id"),
        Index("ix_notifications_status", "status"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Notification id={self.id} lesson={self.lesson_id} {self.status}>"
