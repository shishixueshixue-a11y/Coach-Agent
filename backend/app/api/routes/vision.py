"""图片入口：地址截图 → 地址文本 → 经纬度（场景一，P0 必做）。

模型可 Mock（手册允许），但**链路必须是真的**：上传 → 识别 → geocode → 返回坐标，
前端拿到后可以直接用来建档或排课。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.models import Coach
from app.providers.map import get_map_provider
from app.providers.vision import VisionError, get_vision_provider
from app.services.errors import NotFoundError, ServiceUnavailable, ValidationError

router = APIRouter(prefix="/vision", tags=["vision"])

MAX_IMAGE_BYTES = 5 * 1024 * 1024


@router.post("/extract-address")
async def extract_address(
    file: UploadFile = File(..., description="地址截图 / 定位截图"),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    content = await file.read()
    if not content:
        raise ValidationError("图片为空")
    if len(content) > MAX_IMAGE_BYTES:
        raise ValidationError("图片太大（上限 5MB）")

    provider = get_vision_provider()
    try:
        address = provider.extract_address(content, filename=file.filename or "")
    except VisionError as exc:
        raise ServiceUnavailable(f"图片识别失败：{exc.message}") from exc

    coach = db.get(Coach, coach_id)
    if coach is None:
        raise NotFoundError("教练不存在")

    try:
        point = get_map_provider().geocode(address, coach.depot_city)
    except Exception as exc:  # noqa: BLE001 - 地图异常的语义已在下层区分
        raise ServiceUnavailable(f"地址解析失败：{exc}") from exc

    return {
        "address": address,
        "lng": point.lng,
        "lat": point.lat,
        "provider": provider.name,
        "filename": file.filename,
    }
