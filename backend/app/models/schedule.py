"""排课任务（Day 4 起真正使用）。

solve 的输入（学员列表、配置）与输出（课表、总通勤、目标值）都整包存 JSONB：
- 便于回放：同一份输入重新求解，能对比目标值的差异；
- 便于审计：教练驳回/确认的是哪一版方案，有据可查。
"""

from datetime import date as date_type

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import ScheduleStatus, in_clause


class Schedule(TimestampMixin, Base):
    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    coach_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("coaches.id", ondelete="CASCADE"), nullable=False
    )

    start_date: Mapped[date_type] = mapped_column(Date, nullable=False)
    end_date: Mapped[date_type] = mapped_column(Date, nullable=False)

    # 参与排课的学员 id 列表与可配置项（频次、时长偏好、工作窗）
    student_ids: Mapped[list[int]] = mapped_column(JSONB, nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)

    status: Mapped[str] = mapped_column(
        String(16), default=ScheduleStatus.DRAFT, server_default="draft", nullable=False
    )

    # 求解结果：目标值（总通勤分钟）与完整方案
    objective_value: Mapped[int | None] = mapped_column(Integer)
    total_travel_minutes: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (
        CheckConstraint(f"status IN ({in_clause(ScheduleStatus)})", name="ck_schedules_status"),
        CheckConstraint("end_date >= start_date", name="ck_schedules_date_range"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Schedule id={self.id} {self.start_date}~{self.end_date} {self.status}>"
