"""地图 provider 工厂：按 .env 的 MAP_PROVIDER 选实现，业务层不感知差异。"""

from functools import lru_cache

from app.config import get_settings
from app.providers.map.base import GeoPoint, MapProvider, RouteResult
from app.providers.map.mock import MockMapProvider

__all__ = [
    "GeoPoint",
    "MapProvider",
    "MockMapProvider",
    "RouteResult",
    "get_map_provider",
    "reset_map_provider",
]


@lru_cache(maxsize=4)
def _provider_for(provider: str, api_key: str) -> MapProvider:
    """进程内复用同一个 provider。

    两个作用：复用 httpx 连接池；更重要的是只建一次 SSL 上下文 ——
    `httpx.Client()` 初始化要加载 CA 证书，实测一次 0.6 秒，
    每个请求新建一次的话，一条 20ms 就能返回的缓存路线也会被拖到 0.6 秒。
    """
    if provider == "mock":
        return MockMapProvider()

    if provider == "amap":
        if not api_key:
            raise RuntimeError(
                "MAP_PROVIDER=amap 但 AMAP_KEY 为空。请在仓库根 .env 填入高德「Web 服务」Key，"
                "或临时把 MAP_PROVIDER 改为 mock。"
            )
        # 延迟导入：mock 场景下不需要 httpx 客户端与缓存表相关代码
        from app.providers.map.amap import AmapProvider
        from app.providers.map.cached import wrap_with_cache
        from app.repositories.map_cache_repo import MapCacheStore

        return wrap_with_cache(AmapProvider(api_key=api_key), MapCacheStore())

    raise RuntimeError(f"未知的 MAP_PROVIDER={provider}，只支持 amap / mock")


def get_map_provider() -> MapProvider:
    """当前配置对应的地图实现。

    - `mock`：离线估算，测试与 Day 3 之前的默认；
    - `amap`：高德真实接口，外面包一层两级缓存（进程内 + map_cache 表）。

    这里刻意不静默降级：配置写着 amap 却没有实现/没有 Key 时直接报错，
    否则排课会用估算值算出"看起来很好"的假方案。
    """
    settings = get_settings()
    return _provider_for(settings.map_provider, settings.amap_key)


def reset_map_provider() -> None:
    """测试或热改配置后清掉实例缓存。"""
    _provider_for.cache_clear()
