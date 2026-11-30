"""模型公共部分。

Base 复用 app.db.base（Alembic 也靠同一个 Base 发现表，绝不能另建一个），
这里只补公共列，避免每张表重复写 created_at / updated_at。
"""

from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

__all__ = ["Base", "TimestampMixin"]


class TimestampMixin:
    """所有业务表都有的时间戳。updated_at 由数据库 onupdate 维护。"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
