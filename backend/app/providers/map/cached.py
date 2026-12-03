"""两级缓存装饰器：进程内 dict（快）+ map_cache 表（持久、跨进程）。

为什么两级：
- 进程内：排课求一次矩阵要算 N×N 次，全走数据库也是几百次往返；
- 数据库：重启进程后缓存还在，而且多个 worker 共享；
  只靠进程内缓存的话，uvicorn 起 4 个 worker 就等于 4 份账单。

缓存键必须带 provider 名与版本号（`amap:v1:...`）。换实现或改了估算公式时，
不 bump 版本就会命中语义不同的旧数据 —— 这种 bug 表现为"数值对不上，但代码没问题"。
"""

from __future__ import annotations

from app.providers.map.base import GeoPoint, RouteResult
from app.providers.map.errors import MapServiceError

MAX_MEMORY_ENTRIES = 4096
TRAVEL_TTL_SECONDS = 30 * 24 * 3600  # 路况会变，30 天重算一次
ROUTE_TTL_SECONDS = 30 * 24 * 3600  # 折线形状比路况稳定得多，同样 30 天
GEOCODE_TTL_SECONDS = None  # 地址不变，坐标就不变，永久有效


class CachedMapProvider:
    """把任意 MapProvider 包一层缓存。"""

    name = "amap"

    def __init__(self, inner, store=None) -> None:  # noqa: ANN001 - 鸭子类型即可
        self.inner = inner
        self.store = store
        self.name = inner.name
        self._memory: dict[str, dict] = {}
        self.stats = {"hit_memory": 0, "hit_store": 0, "miss": 0}

    # ------------------------------------------------------------------ 公开
    def geocode(self, address: str, city: str) -> GeoPoint:
        key = self._key("geocode", (city or "").strip().lower(), (address or "").strip().lower())
        cached = self._lookup("geocode", key)
        if cached is not None:
            return GeoPoint(float(cached["lng"]), float(cached["lat"]))

        point = self.inner.geocode(address, city)
        self._save("geocode", key, {"lng": point.lng, "lat": point.lat}, GEOCODE_TTL_SECONDS)
        return point

    def travel_minutes(self, a: GeoPoint, b: GeoPoint) -> int:
        # 用排序后的点对做键：A→B 与 B→A 在驾车时间上近似对称，
        # 这样 N×N 矩阵的缓存条数直接减半（本项目不需要考虑单行道的差异）
        p1, p2 = sorted([(round(a.lng, 6), round(a.lat, 6)), (round(b.lng, 6), round(b.lat, 6))])
        key = self._key("travel", f"{p1[0]},{p1[1]}", f"{p2[0]},{p2[1]}")

        cached = self._lookup("travel", key)
        if cached is not None:
            return int(cached["minutes"])

        minutes = self.inner.travel_minutes(a, b)
        self._save("travel", key, {"minutes": minutes}, TRAVEL_TTL_SECONDS)
        return minutes

    def driving_route(self, a: GeoPoint, b: GeoPoint) -> RouteResult:
        # 路线是**有方向**的（单行道、匝道），不能像 travel 那样排序后共用键，
        # 否则会把"去程"的折线画到"回程"上。
        key = self._key(
            "route",
            f"{a.lng:.6f},{a.lat:.6f}",
            f"{b.lng:.6f},{b.lat:.6f}",
        )
        cached = self._lookup("route", key)
        if cached is not None:
            return RouteResult(
                points=[(float(p[0]), float(p[1])) for p in cached["points"]],
                distance_m=int(cached["distance_m"]),
                duration_s=int(cached["duration_s"]),
            )

        route = self.inner.driving_route(a, b)
        self._save(
            "route",
            key,
            {
                "points": [[round(lng, 6), round(lat, 6)] for lng, lat in route.points],
                "distance_m": route.distance_m,
                "duration_s": route.duration_s,
            },
            ROUTE_TTL_SECONDS,
        )
        return route

    # -------------------------------------------------------------- 内部实现
    def _key(self, kind: str, *parts: str) -> str:
        return f"{self.name}:v1:{kind}:" + ":".join(parts)

    def _lookup(self, kind: str, key: str) -> dict | None:
        if key in self._memory:
            self.stats["hit_memory"] += 1
            return self._memory[key]

        if self.store is not None:
            payload = self.store.get(kind, key)
            if payload is not None:
                self.stats["hit_store"] += 1
                self._remember(key, payload)
                return payload

        self.stats["miss"] += 1
        return None

    def _save(self, kind: str, key: str, payload: dict, ttl_seconds: int | None) -> None:
        self._remember(key, payload)
        if self.store is not None:
            try:
                self.store.put(kind, key, payload, ttl_seconds)
            except Exception as exc:  # noqa: BLE001
                # 缓存写失败不能影响主流程：最坏情况是下次再算一遍
                import logging

                logging.getLogger(__name__).warning("写地图缓存失败（忽略）：%s", exc)

    def _remember(self, key: str, payload: dict) -> None:
        if len(self._memory) >= MAX_MEMORY_ENTRIES:
            self._memory.clear()  # 粗粒度淘汰：本项目规模下够用，不值得上 LRU
        self._memory[key] = payload


def wrap_with_cache(provider, store=None) -> CachedMapProvider:  # noqa: ANN001
    if isinstance(provider, CachedMapProvider):
        return provider
    try:
        return CachedMapProvider(provider, store)
    except MapServiceError:
        raise
