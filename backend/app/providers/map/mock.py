"""离线地图实现：不花配额、不发网络请求、结果稳定。

用途有两个，都很重要：
1. 单元测试的默认 provider —— 测试不该依赖外部 API 的可用性和额度；
2. Day 3 之前的临时实现 —— 冲突校验必须先能跑，否则业务层没法开工。

估算公式：直线距离 × 1.4（路网绕行系数）÷ 30km/h，再加 10 分钟缓冲。
真实高德在北京市区的结果通常在这个值的 0.7~1.5 倍之间，够用来验证逻辑，
不够用来做验收（Day 3 会用真实接口对一遍）。
"""

import hashlib
import math

from app.providers.map.base import GeoPoint, RouteResult

EARTH_RADIUS_KM = 6371.0
ROAD_FACTOR = 1.4  # 直线 → 实际路网的绕行系数
SPEED_KMH = 30.0  # 城市平均车速
BUFFER_MINUTES = 10  # 手册建议的额外冗余
MIN_MINUTES = 1

# 北京常用地点，种子数据与测试都用得上（GCJ-02）
KNOWN_PLACES: dict[str, GeoPoint] = {
    "望京soho": GeoPoint(116.4815, 39.9964),
    "望京": GeoPoint(116.4815, 39.9964),
    "中关村": GeoPoint(116.3168, 39.9836),
    "亦庄": GeoPoint(116.5065, 39.7953),
    "通州": GeoPoint(116.6586, 39.9097),
    "石景山": GeoPoint(116.2230, 39.9066),
    "天通苑": GeoPoint(116.4194, 40.0727),
    "望京西园": GeoPoint(116.4700, 39.9930),
    "国贸": GeoPoint(116.4610, 39.9087),
    "五道口": GeoPoint(116.3375, 39.9926),
}


def haversine_km(a: GeoPoint, b: GeoPoint) -> float:
    """球面直线距离（公里）。"""
    lat1, lon1, lat2, lon2 = map(math.radians, (a.lat, a.lng, b.lat, b.lng))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


class MockMapProvider:
    """确定性地图：同样的输入永远同样的输出，测试才能断言具体数字。"""

    name = "mock"

    def __init__(self, buffer_minutes: int = BUFFER_MINUTES) -> None:
        self.buffer_minutes = buffer_minutes

    def geocode(self, address: str, city: str) -> GeoPoint:
        """先在已知地标里模糊匹配；匹配不到就用地址哈希生成稳定的伪坐标。

        伪坐标的用途是让"任意地址"都能跑通流程（比如用户随手写的"某某小区"），
        并且同一个地址每次结果一致 —— 否则 seed 与测试都不可复现。
        """
        key = address.strip().lower()
        if key in KNOWN_PLACES:
            return KNOWN_PLACES[key]
        for place, point in KNOWN_PLACES.items():
            if place in key:
                return point
        return self._pseudo_point(address)

    @staticmethod
    def _pseudo_point(address: str) -> GeoPoint:
        digest = hashlib.sha256(address.encode("utf-8")).digest()
        # 在北京范围内生成偏移（约 ±0.5 度），保证不会算到海里
        d_lng = (digest[0] / 255 - 0.5) * 0.5
        d_lat = (digest[1] / 255 - 0.5) * 0.4
        return GeoPoint(116.45 + d_lng, 39.95 + d_lat)

    def travel_minutes(self, a: GeoPoint, b: GeoPoint) -> int:
        if a == b:
            return 0  # 同一地点不需要通勤，也不该占用缓冲
        km = haversine_km(a, b) * ROAD_FACTOR
        minutes = math.ceil(km / SPEED_KMH * 60)
        return max(minutes, MIN_MINUTES) + self.buffer_minutes

    def driving_route(self, a: GeoPoint, b: GeoPoint) -> RouteResult:
        """离线折线：起点到终点插值 12 个点，中间略偏离直线，模拟"绕路"的观感。

        真实高德返回的是沿道路的上百个点；Mock 只需要形状合理、可复现，
        让前端在没有 Key 时也能跑通"多段拼接 + 抽稀"的整条链路。
        """
        if a == b:
            return RouteResult(points=[(a.lng, a.lat)], distance_m=0, duration_s=0)

        steps = 12
        points: list[tuple[float, float]] = []
        for i in range(steps + 1):
            t = i / steps
            # 二次曲线：两端贴合起终点，中间最多偏移直线距离的 3%
            bend = math.sin(math.pi * t) * 0.03
            lng = a.lng + (b.lng - a.lng) * t + bend * (b.lat - a.lat)
            lat = a.lat + (b.lat - a.lat) * t - bend * (b.lng - a.lng)
            points.append((round(lng, 6), round(lat, 6)))

        km = haversine_km(a, b) * ROAD_FACTOR
        return RouteResult(
            points=points,
            distance_m=int(km * 1000),
            duration_s=int(km / SPEED_KMH * 3600),
        )
