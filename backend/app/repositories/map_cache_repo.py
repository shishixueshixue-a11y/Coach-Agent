"""地图缓存的读写。

为什么缓存要单独一个 store 而不是写在 provider 里：provider 只管"调 API"，
缓存是"另一份存储"。分开后，Mock 与高德可以共用同一套缓存策略，
测试里也能塞一个假的 store 进来，不碰数据库。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import MapCache

# 必须与 MapCache 的 ck_map_cache_kind 约束保持一致，否则会撞 CheckViolation
ALLOWED_KINDS = frozenset({"geocode", "travel", "matrix", "route"})


def _ensure_kind(kind: str) -> None:
    if kind not in ALLOWED_KINDS:
        raise ValueError(f"未知的缓存类型 {kind!r}，只允许 {sorted(ALLOWED_KINDS)}")


class MapCacheStore:
    """基于 map_cache 表的持久缓存。

    每次读写用**独立的短会话**并立即提交，而不是复用请求里的 Session：
    缓存是跨请求、跨进程共享的资产，不应该跟着业务事务一起回滚
    （否则请求失败一次，刚缓存的热数据也一起没了）。
    """

    def __init__(self, session_factory: Callable[[], Session] = SessionLocal) -> None:
        self.session_factory = session_factory

    def get(self, kind: str, key: str) -> dict | None:
        _ensure_kind(kind)
        with self.session_factory() as db:
            row = db.execute(select(MapCache).where(MapCache.cache_key == key)).scalar_one_or_none()
            if row is None:
                return None
            if row.expires_at is not None and row.expires_at <= datetime.now(UTC):
                db.delete(row)
                db.commit()
                return None
            return dict(row.payload)

    def put(self, kind: str, key: str, payload: dict, ttl_seconds: int | None = None) -> None:
        _ensure_kind(kind)
        expires_at = (
            None if ttl_seconds is None else datetime.now(UTC) + timedelta(seconds=ttl_seconds)
        )
        with self.session_factory() as db:
            row = db.execute(select(MapCache).where(MapCache.cache_key == key)).scalar_one_or_none()
            if row is not None:
                row.payload = payload
                row.expires_at = expires_at
                db.commit()
                return

            db.add(MapCache(kind=kind, cache_key=key, payload=payload, expires_at=expires_at))
            try:
                db.commit()
            except IntegrityError:
                # 只有"并发下另一个进程刚插了同一个 key"才该走回退更新。
                # 如果回滚后查不到那一行，说明是别的问题（例如违反 CHECK 约束），
                # 必须原样抛出 —— 之前这里吞掉了 CheckViolation，
                # 表现成"put 成功但 get 永远 None"，查了很久。
                db.rollback()
                row = db.execute(
                    select(MapCache).where(MapCache.cache_key == key)
                ).scalar_one_or_none()
                if row is None:
                    raise
                row.payload = payload
                row.expires_at = expires_at
                db.commit()
