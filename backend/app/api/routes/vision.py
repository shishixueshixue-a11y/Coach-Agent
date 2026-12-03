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
MAX_DOC_BYTES = 10 * 1024 * 1024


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


@router.post("/extract-file")
async def extract_file(
    file: UploadFile = File(..., description="图片或 PDF（登记表、驾驶证、名片、地址截图）"),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    """统一的上传入口：图片走视觉模型，PDF 抽文本再解析。

    返回字段草稿（不落库）。PDF 抽不出文字（扫描件）时给出可操作的提示。
    """
    from app.services.document_service import parse_student_fields, read_pdf_text

    content = await file.read()
    if not content:
        raise ValidationError("文件为空")
    if len(content) > MAX_DOC_BYTES:
        raise ValidationError(f"文件太大（上限 {MAX_DOC_BYTES // 1024 // 1024}MB）")

    suffix = (file.filename or "").rsplit(".", 1)[-1].lower()
    coach = db.get(Coach, coach_id)
    if coach is None:
        raise NotFoundError("教练不存在")

    if suffix == "pdf":
        try:
            text = read_pdf_text(content)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if not text:
            raise ValidationError("这个 PDF 没有可提取的文字（可能是扫描件），请改成拍照上传")
        draft = parse_student_fields(text)
        provider_name = "pdf-text"
    elif suffix in {"jpg", "jpeg", "png", "webp", "heic", "bmp"}:
        provider = get_vision_provider()
        try:
            draft = provider.extract_student(content, filename=file.filename or "")
        except VisionError as exc:
            raise ServiceUnavailable(f"资料识别失败：{exc.message}") from exc
        provider_name = provider.name
    else:
        raise ValidationError("只支持图片（jpg/png/webp）或 PDF 文件")

    address = (draft.get("address") or "").strip()
    lng = lat = None
    if address:
        try:
            point = get_map_provider().geocode(address, coach.depot_city)
            lng, lat = point.lng, point.lat
        except Exception:  # noqa: BLE001 - 解析失败就让教练手改
            lng = lat = None

    return {
        "name": draft.get("name", ""),
        "phone": draft.get("phone", ""),
        "address": address,
        "note": draft.get("note", ""),
        "lng": lng,
        "lat": lat,
        "provider": provider_name,
        "filename": file.filename,
    }


@router.post("/extract-student")
async def extract_student(
    file: UploadFile = File(..., description="纸质登记表 / 驾驶证 / 名片照片"),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    """场景二：纸质资料拍照 → 学员字段草稿（不落库，等教练确认）。

    地址解析失败不阻断：返回草稿但坐标为 null，前端让教练手改后再建档。
    """
    content = await file.read()
    if not content:
        raise ValidationError("图片为空")
    if len(content) > MAX_IMAGE_BYTES:
        raise ValidationError("图片太大（上限 5MB）")

    provider = get_vision_provider()
    try:
        draft = provider.extract_student(content, filename=file.filename or "")
    except VisionError as exc:
        raise ServiceUnavailable(f"资料识别失败：{exc.message}") from exc

    coach = db.get(Coach, coach_id)
    if coach is None:
        raise NotFoundError("教练不存在")

    address = (draft.get("address") or "").strip()
    lng = lat = None
    if address:
        try:
            point = get_map_provider().geocode(address, coach.depot_city)
            lng, lat = point.lng, point.lat
        except Exception:  # noqa: BLE001 - 解析失败就让教练手改，不阻断
            lng = lat = None

    return {
        "name": draft.get("name", ""),
        "phone": draft.get("phone", ""),
        "address": address,
        "note": draft.get("note", ""),
        "lng": lng,
        "lat": lat,
        "provider": provider.name,
        "filename": file.filename,
    }
