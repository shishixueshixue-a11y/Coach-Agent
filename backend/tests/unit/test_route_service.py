"""路径规划服务单测：拼接、抽稀、错误处理。

全部用 MockMapProvider，不联网、不碰 map_cache 表。
真实高德的折线解析在 `test_amap_provider.py` 里用假 client 覆盖。
"""

from __future__ import annotations

import pytest

from app.providers.map.base import GeoPoint, RouteResult
from app.providers.map.mock import MockMapProvider
from app.services import route_service
from app.services.errors import ServiceUnavailable, ValidationError

A = (116.4815, 39.9964)
B = (116.3300, 39.9850)
C = (116.6575, 39.9096)


def test_chain_merges_legs_and_drops_duplicate_joint():
    chain = route_service.build_route_chain([A, B, C], provider=MockMapProvider())

    assert len(chain["legs"]) == 2
    assert chain["distance_m"] > 0
    assert chain["duration_minutes"] >= 1
    # 两段 12+1 点，接点去重后 25 点（抽稀前）
    assert chain["raw_points"] == 25
    assert len(chain["polyline"]) >= 2
    # 首尾必须落在原始起终点上（抽稀不改变端点）
    assert chain["polyline"][0] == pytest.approx([A[0], A[1]], abs=1e-6)
    assert chain["polyline"][-1] == pytest.approx([C[0], C[1]], abs=1e-6)


def test_chain_simplifies_to_limit():
    chain = route_service.build_route_chain([A, B, C], provider=MockMapProvider(), max_points=6)
    assert len(chain["polyline"]) <= 6
    assert chain["tolerance"] > route_service.BASE_TOLERANCE


def test_simplify_removes_collinear_points():
    line = [(116.0, 39.0), (116.1, 39.0), (116.2, 39.0), (116.3, 39.0), (116.4, 39.0)]
    assert route_service.simplify(line) == [(116.0, 39.0), (116.4, 39.0)]


def test_simplify_keeps_corner():
    corner = [(116.0, 39.0), (116.1, 39.0), (116.1, 39.1), (116.2, 39.1)]
    kept = route_service.simplify(corner)
    assert (116.1, 39.0) in kept or (116.1, 39.1) in kept
    assert kept[0] == corner[0] and kept[-1] == corner[-1]


def test_chain_requires_two_points():
    with pytest.raises(ValidationError):
        route_service.build_route_chain([A], provider=MockMapProvider())


class _ExplodingProvider:
    name = "boom"

    def driving_route(self, a: GeoPoint, b: GeoPoint) -> RouteResult:  # noqa: ARG002
        raise RuntimeError("高德挂了")


def test_chain_wraps_provider_error_as_503():
    with pytest.raises(ServiceUnavailable) as exc:
        route_service.build_route_chain([A, B], provider=_ExplodingProvider())
    assert "路径规划失败" in exc.value.message


def test_chain_skips_zero_length_leg():
    chain = route_service.build_route_chain([A, A], provider=MockMapProvider())
    assert chain["distance_m"] == 0
    assert chain["polyline"] == [[A[0], A[1]]]
