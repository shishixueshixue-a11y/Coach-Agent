"""地图渲染接口：把高德静态图代理成同源图片。

为什么不让前端直接拼高德 URL：
1. Key 会暴露在浏览器里（任何人都能拿走刷配额）；
2. 高德有 Referer/域名白名单，本地开发容易调不通；
3. 静态图用的是「Web 服务」Key，与已有的排课 Key 是同一个，不用再申请。

真交互地图（拖拽/缩放/点标记）需要「Web 端(JS API)」Key，
由前端 `VITE_AMAP_JS_KEY` 控制，没有时自动回退到这里的静态图。
"""

from __future__ import annotations

import hashlib
import time

import httpx
from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.config import get_settings
from app.services.errors import ServiceUnavailable, ValidationError

router = APIRouter(prefix="/map", tags=["map"])

STATIC_URL = "https://restapi.amap.com/v3/staticmap"
MAX_POINTS = 10
CACHE_TTL = 600  # 10 分钟：地址/课程不变时没必要反复烧配额
_cache: dict[str, tuple[float, bytes]] = {}


def _parse_points(raw: str) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for chunk in raw.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            lng_str, lat_str = chunk.split(",")
            points.append((float(lng_str), float(lat_str)))
        except ValueError as exc:
            raise ValidationError(f"坐标格式应为 lng,lat：{chunk}") from exc
    if not points:
        raise ValidationError("至少需要一个坐标点")
    if len(points) > MAX_POINTS:
        raise ValidationError(f"静态图最多 {MAX_POINTS} 个点，请按天查看")
    return points


@router.get("/static-map")
def static_map(
    points: str = Query(..., description="分号分隔的 lng,lat，例如 116.47,39.99;116.31,39.98"),
    labels: str = Query("", description="可选，逗号分隔的标签，如 A,B,C"),
    draw_path: bool = Query(True, description="是否按点位顺序连线"),
    size: str = Query("720*420", pattern=r"^\d{3,4}\*\d{3,4}$"),
    zoom: int = Query(10, ge=4, le=17),
) -> Response:
    settings = get_settings()
    if not settings.amap_key:
        raise ServiceUnavailable("AMAP_KEY 为空，无法渲染地图")

    coords = _parse_points(points)
    label_list = [item.strip() for item in labels.split(",") if item.strip()] or [
        chr(ord("A") + i) for i in range(len(coords))
    ]

    markers = "|".join(
        f"mid,0x141414,{label_list[i] if i < len(label_list) else ''}:{lng:.6f},{lat:.6f}"
        for i, (lng, lat) in enumerate(coords)
    )
    params = {
        "location": f"{sum(c[0] for c in coords) / len(coords):.6f},"
        f"{sum(c[1] for c in coords) / len(coords):.6f}",
        "zoom": str(zoom),
        "size": size,
        "markers": markers,
        "key": settings.amap_key,
    }
    if draw_path and len(coords) >= 2:
        path = ";".join(f"{lng:.6f},{lat:.6f}" for lng, lat in coords)
        params["paths"] = f"6,0x141414,0.85,,:{path}"

    cache_key = hashlib.sha256(repr(sorted(params.items())).encode("utf-8")).hexdigest()
    now = time.time()
    cached = _cache.get(cache_key)
    if cached and now - cached[0] < CACHE_TTL:
        return Response(content=cached[1], media_type="image/png", headers={"X-Cache": "hit"})

    try:
        response = httpx.get(STATIC_URL, params=params, timeout=10)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ServiceUnavailable(f"高德静态图请求失败：{exc}") from exc

    if not response.headers.get("content-type", "").startswith("image/"):
        # 高德出错时会返回 JSON，这里转成可读提示
        raise ServiceUnavailable(f"高德静态图返回异常：{response.text[:200]}")

    _cache[cache_key] = (now, response.content)
    if len(_cache) > 200:
        _cache.clear()

    return Response(
        content=response.content,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=600", "X-Cache": "miss"},
    )


__all__ = ["router"]
