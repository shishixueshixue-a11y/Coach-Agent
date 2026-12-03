"""课程 / 个人事务。

lesson 与 event 共用一张表（手册的数据模型建议也是 lessons 一张表带 type）：
- type=lesson：必须有学员，参与通勤约束，完成后累加学员的 driving_minutes；
- type=event：个人事务，student_id 可为空，占时间但不产生通勤缓冲，
  完成后按 D-1 口径累加 work_minutes（学员或教练）。
"""

from datetime import date as date_type
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import (
    DURATIONS,
    LessonSource,
    LessonStatus,
    LessonType,
    in_clause,
)


class Lesson(TimestampMixin, Base):
    __tablename__ = "lessons"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    coach_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("coaches.id", ondelete="CASCADE"), nullable=False
    )
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="SET NULL")
    )

    type: Mapped[str] = mapped_column(
        String(8), default=LessonType.LESSON, server_default="lesson", nullable=False
    )

    # date 冗余存一份：日历按天查、冲突校验按天取相邻课，避免对 start_at 做函数索引
    date: Mapped[date_type] = mapped_column(Date, nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)

    address: Mapped[str | None] = mapped_column(String(255))
    lng: Mapped[float | None] = mapped_column()
    lat: Mapped[float | None] = mapped_column()

    status: Mapped[str] = mapped_column(
        String(16), default=LessonStatus.PENDING, server_default="pending", nullable=False
    )

    schedule_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("schedules.id", ondelete="SET NULL")
    )
    source: Mapped[str] = mapped_column(
        String(8), default=LessonSource.MANUAL, server_default="manual", nullable=False
    )

    # 完成后写时间戳；判空即幂等，重复标记完成不会重复累加课时
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    coach: Mapped["Coach"] = relationship(back_populates="lessons")  # noqa: F821
    student: Mapped["Student | None"] = relationship(  # noqa: F821
        back_populates="lessons", lazy="joined"
    )
    notifications: Mapped[list["Notification"]] = relationship(  # noqa: F821
        back_populates="lesson", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            f"duration_minutes IN ({in_clause(tuple(str(d) for d in DURATIONS))})",
            name="ck_lessons_duration",
        ),
        CheckConstraint("end_at > start_at", name="ck_lessons_time_order"),
        CheckConstraint(f"type IN ({in_clause(LessonType)})", name="ck_lessons_type"),
        CheckConstraint(f"status IN ({in_clause(LessonStatus)})", name="ck_lessons_status"),
        CheckConstraint(f"source IN ({in_clause(LessonSource)})", name="ck_lessons_source"),
        # 冲突校验按「同教练 + 同一天」取相邻课，这条索引直接支撑它
        Index("ix_lessons_coach_date_start", "coach_id", "date", "start_at"),
        Index("ix_lessons_schedule", "schedule_id"),
        Index("ix_lessons_student", "student_id"),
    )

    @property
    def student_name(self) -> str | None:
        """日历/列表直接显示学员名，不用前端再查一次学员表。"""
        return self.student.name if self.student is not None else None

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Lesson id={self.id} {self.date} {self.status}>"
