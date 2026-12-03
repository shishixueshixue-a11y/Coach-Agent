"""高德地图真实实现（Web 服务 API）。

用到的两个接口：
- 地理编码 `/v3/geocode/geo`：地址 → 经纬度（GCJ-02）
- 距离测量 `/v3/distance?type=1`：两点驾车耗时（秒）；比 v5 的整条路线规划轻得多，
  排课只需要"分钟数"，不需要 polyline。

工程要求（手册把地图列为重点难点，就是因为配额与延迟）：
1. **超时** 5s，**重试** 2 次（指数退避），只对网络类错误重试；
   配额/key 类错误重试一万次也没用，立刻抛，省配额。
2. **错误可读**：把 `infocode` 翻译成"Key 无效 / 日配额超限 / 地址解析失败"，
   而不是把高德的原始 JSON 丢给教练看。
3. **缓冲只加一次**：`travel_minutes` 返回值已含 10 分钟冗余，上层不许再加。
"""

from __future__ import annotations

import logging
import math
import time

import httpx

from app.providers.map.base import GeoPoint, RouteResult
from app.providers.map.errors import MapServiceError

logger = logging.getLogger(__name__)

GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"
DISTANCE_URL = "https://restapi.amap.com/v3/distance"
DRIVING_URL = "https://restapi.amap.com/v3/direction/driving"

BUFFER_MINUTES = 10

# infocode → 人话。高德文档里能查到，这里只列真会遇到的
_INFOCODE_HINTS = {
    "10001": "Key 不正确或已过期",
    "10003": "日访问量已超限（免费额度用完了）",
    "10004": "单位时间内访问过于频繁，被限流",
    "10009": "Key 绑定的平台类型不对：必须是「Web 服务」",
    "10010": "IP 访问超限（白名单或配额）",
    "10021": "Key 的 QPS 超出限制",
    "10026": "Key 已被封禁",
    "10029": "Key 对应的账号未实名认证",
    "20000": "请求参数错误",
    "20003": "地址解析不出结果（地址太模糊）",
}


class AmapProvider:
    """高德 Web 服务实现。同步客户端：项目整体是同步栈，不在这里引 asyncio。"""

    name = "amap"

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 5.0,
        retries: int = 2,
        client: httpx.Client | None = None,
        buffer_minutes: int = BUFFER_MINUTES,
    ) -> None:
        if not api_key:
            raise MapServiceError("AMAP_KEY 为空：请在仓库根 .env 填入高德「Web 服务」Key")
        self.api_key = api_key
        self.retries = retries
        self.buffer_minutes = buffer_minutes
        self._client = client or httpx.Client(timeout=timeout)

    # ------------------------------------------------------------------ 公开
    def geocode(self, address: str, city: str) -> GeoPoint:
        address = (address or "").strip()
        if not address:
            raise MapServiceError("地址为空，无法解析坐标")

        data = self._get(GEOCODE_URL, {"address": address, "city": city or ""})
        geocodes = data.get("geocodes") or []
        # 高德对 POI 类地址会返回 [""] 这种空壳，必须判 location 是否存在
        if not geocodes or not geocodes[0].get("location"):
            raise MapServiceError(
                f"地址解析不出坐标：{address}（建议补充城市或更具体的门牌）",
                infocode="20003",
            )
        lng_str, lat_str = geocodes[0]["location"].split(",")
        return GeoPoint(float(lng_str), float(lat_str))

    def travel_minutes(self, a: GeoPoint, b: GeoPoint) -> int:
        if a == b:
            return 0  # 同一地点不需要通勤，也不该占用缓冲

        data = self._get(
            DISTANCE_URL,
            {
                "origins": f"{a.lng:.6f},{a.lat:.6f}",
                "destination": f"{b.lng:.6f},{b.lat:.6f}",
                "type": "1",  # 1 = 驾车
            },
        )
        results = data.get("results") or []
        if not results:
            raise MapServiceError(f"算不出驾车距离：{a} → {b}")
        try:
            seconds = int(results[0]["duration"])
        except (KeyError, TypeError, ValueError) as exc:
            raise MapServiceError(f"高德返回的 duration 不可解析：{results[0]!r}") from exc

        return math.ceil(seconds / 60) + self.buffer_minutes

    def driving_route(self, a: GeoPoint, b: GeoPoint) -> RouteResult:
        """真实驾车折线：把每一段的 polyline 按顺序接起来。

        高德驾车规划返回的 shap 里，`paths[0].steps[*].polyline` 才是沿道路的折线，
        路径本身的 `steps` 顺序就是行驶顺序，直接拼接即可（相邻段端点重复，去重一次）。
        """
        if a == b:
            return RouteResult(points=[(a.lng, a.lat)], distance_m=0, duration_s=0)

        data = self._get(
            DRIVING_URL,
            {
                "origin": f"{a.lng:.6f},{a.lat:.6f}",
                "destination": f"{b.lng:.6f},{b.lat:.6f}",
                "extensions": "base",  # base 就够：只要折线，不要路况/收费信息
                "strategy": "0",  # 0 = 速度优先（默认）
            },
        )
        paths = (data.get("route") or {}).get("paths") or []
        if not paths:
            raise MapServiceError(f"算不出驾车路线：{a} → {b}", infocode="20003")

        path = paths[0]
        points: list[tuple[float, float]] = []
        for step in path.get("steps") or []:
            for pair in (step.get("polyline") or "").split(";"):
                pair = pair.strip()
                if not pair:
                    continue
                try:
                    lng_str, lat_str = pair.split(",")
                    point = (float(lng_str), float(lat_str))
                except ValueError as exc:
                    raise MapServiceError(f"高德返回的折线不可解析：{pair!r}") from exc
                if not points or points[-1] != point:
                    points.append(point)

        if len(points) < 2:
            raise MapServiceError(f"驾车路线折线为空：{a} → {b}")

        return RouteResult(
            points=points,
            distance_m=int(path.get("distance") or 0),
            duration_s=int(path.get("duration") or 0),
        )

    def close(self) -> None:
        self._client.close()

    # -------------------------------------------------------------- 内部实现
    def _get(self, url: str, params: dict[str, str]) -> dict:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = self._client.get(url, params={**params, "key": self.api_key})
                response.raise_for_status()
                data = response.json()
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt < self.retries:
                    backoff = 0.5 * (attempt + 1)
                    logger.warning(
                        "高德请求失败（第 %d 次），%.1fs 后重试：%s", attempt + 1, backoff, exc
                    )
                    time.sleep(backoff)
                    continue
                raise MapServiceError(f"高德服务不可用：{exc}") from exc
            except httpx.HTTPStatusError as exc:
                # 4xx/5xx：5xx 值得重试，4xx 重试没意义
                if exc.response.status_code >= 500 and attempt < self.retries:
                    last_error = exc
                    time.sleep(0.5 * (attempt + 1))
                    continue
                raise MapServiceError(f"高德返回 HTTP {exc.response.status_code}") from exc

            if str(data.get("status")) != "1":
                infocode = str(data.get("infocode") or "")
                hint = _INFOCODE_HINTS.get(infocode, data.get("info", "未知错误"))
                raise MapServiceError(
                    f"高德调用失败：{hint}（infocode={infocode}）", infocode=infocode
                )
            return data

        raise MapServiceError(f"高德请求重试后仍失败：{last_error}")
