"""教练：系统的唯一使用者（P0 单教练，但每张表都带 coach_id 为 P1 留路）。

出发地（含城市）是排课的起点，手册要求必填 —— 没有它就算不出第一条通勤弧。
"""

from datetime import time

from sqlalchemy import BigInteger, Integer, String, Text, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Coach(TimestampMixin, Base):
    __tablename__ = "coaches"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str | None] = mapped_column(String(64))
    phone: Mapped[str | None] = mapped_column(String(20))
    # 注册后落库的密码哈希（scrypt）；演示账号走 .env，这里为空
    password_hash: Mapped[str | None] = mapped_column(String(255))

    # 排课起点：地址 + 城市 + 经纬度（高德 geocode 后回填）
    depot_address: Mapped[str] = mapped_column(String(255), nullable=False)
    depot_city: Mapped[str] = mapped_column(String(32), nullable=False)
    depot_lng: Mapped[float] = mapped_column(nullable=False)
    depot_lat: Mapped[float] = mapped_column(nullable=False)

    # 排课硬约束参数（H4 / H7）
    daily_max_minutes: Mapped[int] = mapped_column(
        Integer, default=480, server_default="480", nullable=False
    )
    work_start: Mapped[time] = mapped_column(
        Time, default=time(8, 0), server_default="08:00:00", nullable=False
    )
    work_end: Mapped[time] = mapped_column(
        Time, default=time(20, 0), server_default="20:00:00", nullable=False
    )

    # 工作课时累计（个人事务 type=event 且不绑定学员时累加到教练身上）
    work_minutes: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )

    # 教练上课时间偏好，纯文本，交给大模型解析（Day 6）
    time_preference: Mapped[str | None] = mapped_column(Text)

    students: Mapped[list["Student"]] = relationship(  # noqa: F821
        back_populates="coach", cascade="all, delete-orphan"
    )
    lessons: Mapped[list["Lesson"]] = relationship(  # noqa: F821
        back_populates="coach", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<Coach id={self.id} depot={self.depot_city}>"
