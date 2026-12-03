"""地图结果缓存。

手册把"地图 API 有配额与延迟，必须缓存"列为重点难点。缓存键必须是
「方法 + 参数 + provider 版本」的组合，否则换了 provider（mock 换高德）
会命中另一套语义的旧数据 —— 这类 bug 极难排查。
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class MapCache(TimestampMixin, Base):
    __tablename__ = "map_cache"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # geocode / route / matrix
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    cache_key: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)

    # 过期时间：geocode 可长期有效，route/matrix 需要按周期重算
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # kind 的取值必须与 MapCacheStore 用的常量一致：
        # geocode=地址→坐标，travel=两点驾车分钟，matrix=批量矩阵预热结果，
        # route=两点驾车折线（画图用，带方向，不能与 travel 共用键）
        CheckConstraint("kind IN ('geocode','travel','matrix','route')", name="ck_map_cache_kind"),
        Index("ix_map_cache_kind", "kind"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<MapCache {self.kind} {self.cache_key[:32]}>"
