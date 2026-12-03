"""缓存层的测试：命中率、对称键、跨"进程"持久化、DB 往返。

用 FakeStore 测装饰器逻辑（不碰数据库），再用一个真实事务测 map_cache 表的读写，
两类测试各管一段，互不干扰。
"""

from __future__ import annotations

from app.providers.map.base import GeoPoint
from app.providers.map.cached import CachedMapProvider


class FakeStore:
    def __init__(self) -> None:
        self.data: dict[str, dict] = {}
        self.puts = 0

    def get(self, _kind: str, key: str) -> dict | None:
        return self.data.get(key)

    def put(self, _kind: str, key: str, payload: dict, _ttl: int | None) -> None:
        self.puts += 1
        self.data[key] = payload


class CountingProvider:
    """假的真实 provider：只数调用次数。"""

    name = "amap"

    def __init__(self) -> None:
        self.geocode_calls = 0
        self.travel_calls = 0

    def geocode(self, address: str, city: str) -> GeoPoint:
        self.geocode_calls += 1
        return GeoPoint(116.4815, 39.9964)

    def travel_minutes(self, _a: GeoPoint, _b: GeoPoint) -> int:
        self.travel_calls += 1
        return 42


def test_geocode_cached_in_memory() -> None:
    inner = CountingProvider()
    provider = CachedMapProvider(inner, FakeStore())

    a = provider.geocode("望京SOHO", "北京")
    b = provider.geocode(" 望京soho ", "北京")  # 大小写与空格归一化后应命中同一条

    assert a == b
    assert inner.geocode_calls == 1
    assert provider.stats["hit_memory"] == 1


def test_travel_key_is_symmetric() -> None:
    """A→B 与 B→A 共用一个缓存键，N×N 矩阵的缓存条数直接减半。"""
    inner = CountingProvider()
    provider = CachedMapProvider(inner, FakeStore())
    a, b = GeoPoint(116.48, 39.99), GeoPoint(116.31, 39.98)

    assert provider.travel_minutes(a, b) == 42
    assert provider.travel_minutes(b, a) == 42
    assert inner.travel_calls == 1


def test_cache_survives_new_process() -> None:
    """模拟进程重启：新实例的内存缓存是空的，但数据库里那条还在。"""
    store = FakeStore()
    inner = CountingProvider()

    first = CachedMapProvider(inner, store)
    first.geocode("望京SOHO", "北京")

    second = CachedMapProvider(inner, store)
    assert second.geocode("望京SOHO", "北京") == GeoPoint(116.4815, 39.9964)
    assert inner.geocode_calls == 1, "第二次应当是数据库缓存命中，不该再调 API"


def test_stats_distinguish_memory_store_and_miss() -> None:
    store = FakeStore()
    inner = CountingProvider()
    provider = CachedMapProvider(inner, store)

    provider.travel_minutes(GeoPoint(1, 1), GeoPoint(2, 2))  # miss
    provider.travel_minutes(GeoPoint(1, 1), GeoPoint(2, 2))  # hit_memory

    fresh = CachedMapProvider(inner, store)
    fresh.travel_minutes(GeoPoint(1, 1), GeoPoint(2, 2))  # hit_store

    assert provider.stats["miss"] == 1
    assert provider.stats["hit_memory"] == 1
    assert fresh.stats["hit_store"] == 1


class _SharedSession:
    """把测试用的 Session 包成上下文管理器，退出时不关闭它（外层事务还要用）。"""

    def __init__(self, session) -> None:
        self.session = session

    def __enter__(self):
        return self.session

    def __exit__(self, *_exc) -> bool:
        self.session.flush()
        return False


def test_store_roundtrip_against_postgres(db) -> None:
    """真实表读写：写进去能读出来，过期条目会被清掉。"""
    from app.repositories.map_cache_repo import MapCacheStore

    store = MapCacheStore(session_factory=lambda: _SharedSession(db))
    key = "amap:v1:travel:test-only-key"

    assert store.get("travel", key) is None
    store.put("travel", key, {"minutes": 12}, ttl_seconds=60)
    assert store.get("travel", key) == {"minutes": 12}

    store.put("travel", key, {"minutes": 12}, ttl_seconds=-1)  # 立即过期
    assert store.get("travel", key) is None


def test_unknown_kind_rejected_before_hitting_db(db) -> None:
    """kind 必须在写入前校验。

    回归用例：曾经用 kind='travel' 写入，但表上的 CHECK 只允许 'route'，
    插入被数据库拒绝后又被宽泛的 except 吞掉，表现成"put 成功、get 永远 None"。
    现在 kind 先本地校验，非法值立刻报错，不再依赖数据库兜底。
    """
    import pytest

    from app.repositories.map_cache_repo import MapCacheStore

    store = MapCacheStore(session_factory=lambda: _SharedSession(db))
    with pytest.raises(ValueError, match="未知的缓存类型"):
        store.put("polygon", "amap:v1:polygon:x", {"minutes": 1}, ttl_seconds=60)
