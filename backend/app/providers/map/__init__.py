"""地图 provider 工厂：按 .env 的 MAP_PROVIDER 选实现，业务层不感知差异。"""

from app.config import get_settings
from app.providers.map.base import GeoPoint, MapProvider
from app.providers.map.mock import MockMapProvider

__all__ = ["GeoPoint", "MapProvider", "MockMapProvider", "get_map_provider"]


def get_map_provider() -> MapProvider:
    """当前配置对应的地图实现。

    - `mock`：离线估算，测试与 Day 3 之前的默认；
    - `amap`：高德真实接口，外面包一层两级缓存（进程内 + map_cache 表）。

    这里刻意不静默降级：配置写着 amap 却没有实现/没有 Key 时直接报错，
    否则排课会用估算值算出"看起来很好"的假方案。
    """
    settings = get_settings()
    provider = settings.map_provider

    if provider == "mock":
        return MockMapProvider()

    if provider == "amap":
        if not settings.amap_key:
            raise RuntimeError(
                "MAP_PROVIDER=amap 但 AMAP_KEY 为空。请在仓库根 .env 填入高德「Web 服务」Key，"
                "或临时把 MAP_PROVIDER 改为 mock。"
            )
        # 延迟导入：mock 场景下不需要 httpx 客户端与缓存表相关代码
        from app.providers.map.amap import AmapProvider
        from app.providers.map.cached import wrap_with_cache
        from app.repositories.map_cache_repo import MapCacheStore

        return wrap_with_cache(AmapProvider(api_key=settings.amap_key), MapCacheStore())

    raise RuntimeError(f"未知的 MAP_PROVIDER={provider}，只支持 amap / mock")
