"""把"一天的行程点"变成一条沿道路的折线。

三个职责：
1. 逐段调地图（`driving_route`），拼成出发地 → A → B → … → 出发地的整条路线；
2. 抽稀：高德一段 24km 的路线能给 370 个点，一天 8 段就 3000 个点，
   直接塞进静态图 URL 会超长，交互地图渲染也卡；
3. 给出每段的距离与耗时，方便前端做"第 2 段 12 分钟"这类副标题。

为什么不用 `travel_minutes`：它走的是轻量距离接口，不返回几何。
排课只需要分钟数，画图才需要折线，两者分开调用、各自缓存。
"""

from __future__ import annotations

import math
from typing import Any

from app.providers.map import GeoPoint, get_map_provider
from app.services.errors import ServiceUnavailable, ValidationError

# 一个点约 18 字符。高德静态图没公开 URL 长度阈值，但太长会整条丢弃（图仍返回 200，
# 线却不见了），所以留足余量：250 点 ≈ 4.5KB，实测 250~300 点渲染稳定。
MAX_RENDER_POINTS = 250
# 抽稀容差（度）：1e-5 ≈ 1.1 米，视觉上完全看不出差别
BASE_TOLERANCE = 1e-5


def _distance_to_segment(point, start, end, lng_scale: float) -> float:
    """点到线段的距离（按经度缩放后的平面近似，城市尺度足够准）。"""
    px, py = (point[0] - start[0]) * lng_scale, point[1] - start[1]
    ex, ey = (end[0] - start[0]) * lng_scale, end[1] - start[1]
    seg_len_sq = ex * ex + ey * ey
    if seg_len_sq == 0:
        return math.hypot(px, py)
    t = max(0.0, min(1.0, (px * ex + py * ey) / seg_len_sq))
    return math.hypot(px - t * ex, py - t * ey)


def simplify(points: list[tuple[float, float]], tolerance: float = BASE_TOLERANCE):
    """Douglas–Peucker 抽稀。迭代实现，避免长折线递归过深。"""
    if len(points) < 3:
        return list(points)

    lng_scale = math.cos(math.radians(points[0][1])) or 1.0
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]

    while stack:
        start, end = stack.pop()
        if end <= start + 1:
            continue
        farthest, max_dist = -1, -1.0
        for i in range(start + 1, end):
            dist = _distance_to_segment(points[i], points[start], points[end], lng_scale)
            if dist > max_dist:
                farthest, max_dist = i, dist
        if max_dist > tolerance and farthest != -1:
            keep[farthest] = True
            stack.append((start, farthest))
            stack.append((farthest, end))

    return [point for point, kept in zip(points, keep, strict=True) if kept]


def simplify_to_limit(points, max_points: int = MAX_RENDER_POINTS):
    """容差从小到大试，直到点数进入上限。返回 (点, 实际用的容差)。"""
    tolerance = BASE_TOLERANCE
    current = simplify(points, tolerance)
    while len(current) > max_points and tolerance < 0.01:
        tolerance *= 2
        current = simplify(points, tolerance)
    return current, tolerance


def build_route_chain(
    points: list[tuple[float, float]],
    *,
    provider: Any = None,
    max_points: int = MAX_RENDER_POINTS,
) -> dict:
    """多点行程 → 一条可渲染的折线 + 每段摘要。

    `provider` 可注入，测试里直接传 MockMapProvider，不碰数据库与网络。
    """
    if len(points) < 2:
        raise ValidationError("至少需要两个点才能规划路线")

    provider = provider or get_map_provider()
    merged: list[tuple[float, float]] = []
    legs: list[dict] = []
    total_distance = 0
    total_duration = 0

    for index in range(len(points) - 1):
        start = GeoPoint(*points[index])
        end = GeoPoint(*points[index + 1])
        try:
            leg = provider.driving_route(start, end)
        except Exception as exc:  # noqa: BLE001 - 地图错误统一转 503，前端有兜底
            raise ServiceUnavailable(f"路径规划失败：{exc}") from exc

        if not leg.points:
            raise ServiceUnavailable("路径规划返回了空折线")

        segment = [(float(lng), float(lat)) for lng, lat in leg.points]
        # 相邻两段的接点会重复，拼的时候去掉后一段的第一个点
        merged.extend(segment if not merged else segment[1:])
        total_distance += leg.distance_m
        total_duration += leg.duration_s
        legs.append(
            {
                "index": index,
                "distance_m": leg.distance_m,
                "duration_s": leg.duration_s,
                "raw_points": len(segment),
            }
        )

    simplified, tolerance = simplify_to_limit(merged, max_points)

    return {
        "polyline": [[round(lng, 6), round(lat, 6)] for lng, lat in simplified],
        "distance_m": total_distance,
        "duration_s": total_duration,
        "duration_minutes": round(total_duration / 60),
        "legs": legs,
        "raw_points": len(merged),
        "tolerance": tolerance,
    }
