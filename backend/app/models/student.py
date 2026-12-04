"""学员档案。

两个累计字段是手册 P0 的硬要求（"工作与驾驶两类课时按 60/90/120 档位正确累计"）：
- driving_minutes：由 type=lesson 的课程「完成」驱动累加；
- work_minutes：由绑定该学员的 type=event 事务「完成」驱动累加。
两者都可被教练手工调整，但手工调整必须写 audit_logs，且与课程累计分开统计。
"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import DURATIONS, StudentStatus, in_clause


class Student(TimestampMixin, Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    coach_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("coaches.id", ondelete="CASCADE"), nullable=False
    )

    name: Mapped[str] = mapped_column(String(64), nullable=False)  # 允许同名，靠 id 区分
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    city: Mapped[str | None] = mapped_column(String(32))
    lng: Mapped[float | None] = mapped_column()
    lat: Mapped[float | None] = mapped_column()

    status: Mapped[str] = mapped_column(
        String(16), default=StudentStatus.ACTIVE, server_default="active", nullable=False
    )

    # 购买课时（分钟）与偏好档位
    purchased_minutes: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    preferred_duration: Mapped[int | None] = mapped_column(SmallInteger)
    # 星期偏好：1=周一 … 7=周日。空表示"没有限制"。
    # 用 JSONB 数组而不是 7 个布尔列：加"每天最多几节"这类扩展时不用再改表。
    preferred_weekdays: Mapped[list | None] = mapped_column(JSONB)

    # 两类累计课时，默认 0，只由课程完成驱动（或手工调整 + 审计）
    driving_minutes: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    work_minutes: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )

    # 时间偏好：硬性（必须满足，如"仅周一三五 8:00-18:00"）与软性（加权偏离）
    time_preference_hard: Mapped[str | None] = mapped_column(Text)
    time_preference_soft: Mapped[str | None] = mapped_column(Text)
    # 上面两列是"给人和 LLM 看的原文"；这一列是"给求解器用的结构化条件"
    # 形如 {"allowed_days":[1,3,5],"allowed_window":["08:00","18:00"],
    #       "preferred_window":["14:00","18:00"]}
    availability: Mapped[dict | None] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(Text)

    coach: Mapped["Coach"] = relationship(back_populates="students")  # noqa: F821
    # 不要 selectin：学员列表接口不需要课程，eager load 会把每个学员的
    # 全部历史课程都捞出来（一年后就是几十万行）。需要时显式查。
    lessons: Mapped[list["Lesson"]] = relationship(  # noqa: F821
        back_populates="student", lazy="select"
    )

    __table_args__ = (
        # 手册要求手机号格式校验在应用层做；库层面保证同教练下不重复
        UniqueConstraint("coach_id", "phone", name="uq_students_coach_phone"),
        CheckConstraint(f"status IN ({in_clause(StudentStatus)})", name="ck_students_status"),
        CheckConstraint(
            "preferred_duration IS NULL OR preferred_duration IN "
            f"({in_clause(tuple(str(d) for d in DURATIONS))})",
            name="ck_students_preferred_duration",
        ),
        Index("ix_students_coach_status", "coach_id", "status"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Student id={self.id} name={self.name} status={self.status}>"
