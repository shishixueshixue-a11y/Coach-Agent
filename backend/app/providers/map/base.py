"""地图能力的接口定义。

为什么要先定义 Protocol 再实现：Day 2 要做通勤冲突校验，但真实高德接入在 Day 3。
业务层只依赖这个 Protocol，Day 3 换成 AmapProvider 时，冲突校验的代码和测试
一行都不用改 —— 这就是手册要求的"Mock 与真实服务可配置切换"。

注意这里用同步方法：本项目用同步 Session（见 app/db/session.py），
provider 也保持同步，避免在同步调用栈里塞 asyncio.run 这种反模式。
真实的 HTTP 调用用 httpx.Client，超时与重试在 provider 内部做。
"""

from typing import NamedTuple, Protocol, runtime_checkable


class GeoPoint(NamedTuple):
    """经纬度。高德返回的是 GCJ-02 火星坐标，全系统统一用这一套，不要混 WGS-84。"""

    lng: float
    lat: float


class RouteResult(NamedTuple):
    """一段驾车路线：折线点 + 距离 + 耗时。

    points 是 GCJ-02 的 (lng, lat) 序列，第一个点是起点、最后一个是终点，
    可以直接喂给地图渲染，也可以拼接成"出发地→A→B→…"的一整天路线。
    """

    points: list[tuple[float, float]]
    distance_m: int
    duration_s: int


@runtime_checkable
class MapProvider(Protocol):
    """地图服务抽象：地址转坐标 + 两点驾车时间 + 两点驾车路线。"""

    name: str

    def geocode(self, address: str, city: str) -> GeoPoint:
        """地址转经纬度。地址无解时抛 MapLookupError，不要返回 (0, 0)。"""
        ...

    def travel_minutes(self, a: GeoPoint, b: GeoPoint) -> int:
        """两点驾车分钟数，**已包含通勤缓冲**（默认 10 分钟）。

        约定：业务层拿到的是最终需要预留的时间，不再自己加缓冲，
        避免"provider 加一次、service 再加一次"的双加。
        """
        ...

    def driving_route(self, a: GeoPoint, b: GeoPoint) -> RouteResult:
        """两点之间的真实驾车折线（沿道路，不是直线）。

        与 travel_minutes 的分工：排课只关心分钟数，用轻量的距离接口；
        画图需要几何，才调路径规划。两者不要去互相替代。
        """
        ...
