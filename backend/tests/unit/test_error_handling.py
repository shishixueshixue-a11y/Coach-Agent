"""异常映射测试：地图不可用必须是 503，不能漏成 500。

这类测试不追求覆盖业务，只保证"外部依赖挂了"时对外的契约是稳定的 ——
前端与运维都靠这个状态码判断该重试还是该查代码。
"""

from __future__ import annotations

import asyncio

from app.main import handle_map_error
from app.providers.map.errors import MapServiceError


def test_map_error_maps_to_503_with_infocode() -> None:
    response = asyncio.run(
        handle_map_error(None, MapServiceError("日访问量已超限", infocode="10003"))
    )
    assert response.status_code == 503
    body = response.body.decode("utf-8")
    assert "MAP_SERVICE_UNAVAILABLE" in body
    assert "10003" in body


def test_map_error_without_infocode_omits_details() -> None:
    response = asyncio.run(handle_map_error(None, MapServiceError("网络不可用")))
    assert response.status_code == 503
    assert "infocode" not in response.body.decode("utf-8")
