"""地图 provider 工厂：按 .env 的 MAP_PROVIDER 选实现，业务层不感知差异。"""

from app.config import get_settings
from app.providers.map.base import GeoPoint, MapProvider
from app.providers.map.mock import MockMapProvider

__all__ = ["GeoPoint", "MapProvider", "MockMapProvider", "get_map_provider"]


def get_map_provider() -> MapProvider:
    """当前配置对应的地图实现。

    Day 3（M4）在这里加高德实现即可，调用方（lesson_service / seed）不用改。
    这里刻意不静默降级成 Mock：如果配置写着 amap 却悄悄用估算值，排课出来的
    通勤时间就是假的，而这种 bug 在演示时才暴露。
    """
    settings = get_settings()
    provider = settings.map_provider

    if provider == "mock":
        return MockMapProvider()

    if provider == "amap":
        if not settings.amap_key:
            raise RuntimeError(
                "MAP_PROVIDER=amap 但 AMAP_KEY 为空。请在仓库根 .env 填入高德「Web 服务」Key，"
                "或临时把 MAP_PROVIDER 改为 mock（Day 3 之前本就该用 mock）。"
            )
        try:
            from app.providers.map.amap import AmapProvider
        except ModuleNotFoundError as exc:  # pragma: no cover - Day 3 前必然走到这里
            raise RuntimeError(
                "MAP_PROVIDER=amap，但高德实现要 Day 3（M4）才创建。"
                "现在请把 .env 里的 MAP_PROVIDER 改成 mock。"
            ) from exc
        return AmapProvider(api_key=settings.amap_key)

    raise RuntimeError(f"未知的 MAP_PROVIDER={provider}，只支持 amap / mock")
