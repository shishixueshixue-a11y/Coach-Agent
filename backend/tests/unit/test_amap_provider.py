"""高德 provider 的契约测试：全部用 httpx.MockTransport，不发真实请求。

覆盖：正常解析、地址解析不出来、配额错误、网络超时重试、HTTP 5xx。
这些正是"外部服务不可靠"的具体形态，也是手册要求"超时 + 重试 + 明确异常"的落点。
"""

from __future__ import annotations

import httpx
import pytest

from app.providers.map.amap import AmapProvider
from app.providers.map.base import GeoPoint
from app.providers.map.errors import MapServiceError


def make_provider(handler, *, retries: int = 2, monkeypatch=None) -> AmapProvider:
    if monkeypatch is not None:
        # 重试退避会把测试拖慢到 1.5s，这里直接抹掉 sleep
        monkeypatch.setattr("app.providers.map.amap.time.sleep", lambda _s: None)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return AmapProvider("test-key", client=client, retries=retries)


def test_geocode_parses_location(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v3/geocode/geo"
        assert request.url.params["address"] == "望京SOHO"
        assert request.url.params["city"] == "北京"
        return httpx.Response(
            200, json={"status": "1", "geocodes": [{"location": "116.4815,39.9964"}]}
        )

    provider = make_provider(handler, monkeypatch=monkeypatch)
    assert provider.geocode("望京SOHO", "北京") == GeoPoint(116.4815, 39.9964)


def test_geocode_empty_result_raises(monkeypatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "1", "geocodes": [{"location": ""}]})

    provider = make_provider(handler, monkeypatch=monkeypatch)
    with pytest.raises(MapServiceError) as exc:
        provider.geocode("某个不存在的地方", "北京")
    assert exc.value.infocode == "20003"


def test_quota_error_is_translated(monkeypatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"status": "0", "info": "DAILY_QUERY_OVER_LIMIT", "infocode": "10003"}
        )

    provider = make_provider(handler, monkeypatch=monkeypatch)
    with pytest.raises(MapServiceError) as exc:
        provider.geocode("望京SOHO", "北京")
    assert "超限" in str(exc.value)
    assert exc.value.infocode == "10003"


def test_travel_minutes_adds_buffer(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v3/distance"
        assert request.url.params["type"] == "1"
        return httpx.Response(200, json={"status": "1", "results": [{"duration": "1380"}]})

    provider = make_provider(handler, monkeypatch=monkeypatch)
    # 1380 秒 = 23 分钟，加 10 分钟缓冲
    assert provider.travel_minutes(GeoPoint(116.48, 39.99), GeoPoint(116.31, 39.98)) == 33


def test_same_point_returns_zero_without_request(monkeypatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("同一地点不应该发起请求")

    provider = make_provider(handler, monkeypatch=monkeypatch)
    point = GeoPoint(116.48, 39.99)
    assert provider.travel_minutes(point, point) == 0


def test_network_timeout_is_retried_then_succeeds(monkeypatch) -> None:
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise httpx.ConnectTimeout("模拟超时")
        return httpx.Response(200, json={"status": "1", "geocodes": [{"location": "1.0,2.0"}]})

    provider = make_provider(handler, retries=2, monkeypatch=monkeypatch)
    assert provider.geocode("望京SOHO", "北京") == GeoPoint(1.0, 2.0)
    assert calls["n"] == 3, "应当重试 2 次后成功"


def test_network_failure_after_retries_raises(monkeypatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("模拟断网")

    provider = make_provider(handler, retries=1, monkeypatch=monkeypatch)
    with pytest.raises(MapServiceError) as exc:
        provider.geocode("望京SOHO", "北京")
    assert "不可用" in str(exc.value)


def test_http_500_is_retried_then_raises(monkeypatch) -> None:
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, json={"message": "boom"})

    provider = make_provider(handler, retries=1, monkeypatch=monkeypatch)
    with pytest.raises(MapServiceError):
        provider.geocode("望京SOHO", "北京")
    assert calls["n"] == 2, "5xx 应当触发一次重试"


def test_driving_route_joins_step_polylines(monkeypatch) -> None:
    """折线来自每个 step 的 polyline，要按顺序拼接并去掉重复接点。"""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v3/direction/driving"
        assert request.url.params["extensions"] == "base"
        return httpx.Response(
            200,
            json={
                "status": "1",
                "route": {
                    "paths": [
                        {
                            "distance": "5200",
                            "duration": "900",
                            "steps": [
                                {"polyline": "116.48,39.99;116.47,39.98"},
                                {"polyline": "116.47,39.98;116.45,39.97;116.44,39.96"},
                            ],
                        }
                    ]
                },
            },
        )

    provider = make_provider(handler, monkeypatch=monkeypatch)
    route = provider.driving_route(GeoPoint(116.48, 39.99), GeoPoint(116.44, 39.96))

    assert route.points == [
        (116.48, 39.99),
        (116.47, 39.98),
        (116.45, 39.97),
        (116.44, 39.96),
    ]
    assert route.distance_m == 5200
    assert route.duration_s == 900


def test_driving_route_without_path_raises(monkeypatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "1", "route": {"paths": []}})

    provider = make_provider(handler, monkeypatch=monkeypatch)
    with pytest.raises(MapServiceError) as exc:
        provider.driving_route(GeoPoint(116.48, 39.99), GeoPoint(116.31, 39.98))
    assert "驾车路线" in str(exc.value)


def test_driving_route_same_point_skips_request(monkeypatch) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("同一地点不应该发起请求")

    provider = make_provider(handler, monkeypatch=monkeypatch)
    point = GeoPoint(116.48, 39.99)
    route = provider.driving_route(point, point)
    assert route.distance_m == 0
    assert route.points == [(116.48, 39.99)]
