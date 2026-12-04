"""登录、注册与当前教练资料。

两种账号并存：
- **注册教练**：手机号 + 验证码 + 密码，密码用 scrypt 落库（`coaches.password_hash`）；
- **演示账号**：`.env` 里的 `AUTH_PHONE` / `AUTH_PASSWORD`，不落库，行为与以前完全一致。

这样可以一边演示"真注册"，一边保留原来那条一键登录的老路径。
"""

from __future__ import annotations

from datetime import time

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.config import get_settings
from app.models import Coach, Lesson, Student
from app.models.enums import StudentStatus
from app.providers.map import get_map_provider
from app.providers.sms import get_sms_provider
from app.providers.sms.base import SmsError
from app.services.auth_service import (
    TOKEN_MAX_AGE,
    authenticate,
    issue_token,
)
from app.services.auth_service import (
    register as register_coach,
)
from app.services.errors import NotFoundError, ServiceUnavailable, ValidationError

router = APIRouter(tags=["auth"])


class LoginIn(BaseModel):
    phone: str = Field(min_length=4, max_length=20)
    password: str = Field(min_length=1, max_length=64)


class SendCodeIn(BaseModel):
    phone: str = Field(min_length=4, max_length=20)


class RegisterIn(BaseModel):
    phone: str = Field(min_length=11, max_length=20)
    code: str = Field(min_length=4, max_length=8, description="短信验证码")
    password: str = Field(min_length=6, max_length=64)
    name: str | None = Field(default=None, max_length=64)
    depot_address: str = Field(default="北京市朝阳区望京SOHO", max_length=255)
    depot_city: str = Field(default="北京", max_length=32)


class CoachProfileIn(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    depot_address: str | None = Field(default=None, max_length=255)
    depot_city: str | None = Field(default=None, max_length=32)
    daily_max_minutes: int | None = Field(default=None, ge=60, le=720)
    time_preference: str | None = Field(default=None, max_length=255)
    work_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    work_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class CoachProfileOut(BaseModel):
    id: int
    name: str | None
    phone: str | None
    depot_address: str
    depot_city: str
    depot_lng: float
    depot_lat: float
    daily_max_minutes: int
    work_start: str
    work_end: str
    time_preference: str | None
    students_active: int
    lessons_total: int


class LoginOut(BaseModel):
    token: str
    expires_in: int
    coach: dict


def _login_payload(coach: Coach) -> LoginOut:
    return LoginOut(
        token=issue_token(coach.id, coach.phone or ""),
        expires_in=TOKEN_MAX_AGE,
        coach={"id": coach.id, "name": coach.name, "phone": coach.phone},
    )


@router.post("/auth/send-code")
def send_code(payload: SendCodeIn) -> dict:
    """注册前发验证码。走当前短信通道（pnvs 真发 / mock 打印 123456）。"""
    phone = payload.phone.strip()
    provider = get_sms_provider()
    if not hasattr(provider, "send_verify_code"):
        raise ValidationError("当前短信通道不支持验证码")
    try:
        result = provider.send_verify_code(phone)
    except SmsError as exc:
        raise ServiceUnavailable(f"验证码发送失败：{exc.message}") from exc
    settings = get_settings()
    return {
        "sent": True,
        "provider": provider.name,
        "expires_in": settings.sms_verify_valid_minutes * 60,
        # 只有 Mock 通道会带这个值；真实通道为 None
        "debug_code": result.debug_code,
    }


@router.post("/auth/register", response_model=LoginOut)
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> LoginOut:
    coach = register_coach(
        db,
        phone=payload.phone,
        code=payload.code,
        password=payload.password,
        name=payload.name,
        depot_address=payload.depot_address,
        depot_city=payload.depot_city,
    )
    db.commit()
    db.refresh(coach)
    return _login_payload(coach)


@router.post("/auth/login", response_model=LoginOut)
def login(payload: LoginIn, db: Session = Depends(get_db)) -> LoginOut:
    phone = payload.phone.strip()
    settings = get_settings()

    # 先按注册教练查库；查不到再回落到 .env 的演示账号。
    # 演示账号只在 dev/test 生效：线上若保留这条分支，等于给 coach #1 留了后门。
    coach = authenticate(db, phone, payload.password)
    if coach is None:
        demo_enabled = settings.app_env in {"dev", "test"}
        if (
            not demo_enabled
            or phone != settings.auth_phone
            or payload.password != settings.auth_password
        ):
            raise ValidationError("手机号或密码不正确")
        coach = db.execute(select(Coach).order_by(Coach.id)).scalars().first()
        if coach is None:
            raise NotFoundError("系统里还没有教练，请先运行 python -m scripts.seed")

    return _login_payload(coach)


@router.patch("/coach/profile", response_model=CoachProfileOut)
def update_profile(
    payload: CoachProfileIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> CoachProfileOut:
    """编辑教练资料：姓名、出发地、每日最大时长、工作时间窗、时间偏好。"""
    coach = db.get(Coach, coach_id)
    if coach is None:
        raise NotFoundError("教练不存在")

    data = payload.model_dump(exclude_unset=True)

    new_address = (data.get("depot_address") or "").strip()
    if new_address and new_address != coach.depot_address:
        try:
            point = get_map_provider().geocode(
                new_address, data.get("depot_city") or coach.depot_city
            )
        except Exception as exc:  # noqa: BLE001 - 地图错误转成可读提示
            raise ValidationError(f"出发地址解析失败：{exc}") from exc
        coach.depot_lng, coach.depot_lat = point.lng, point.lat
        coach.depot_address = new_address

    for field in ("name", "depot_city", "time_preference"):
        if data.get(field) is not None:
            setattr(coach, field, data[field])

    if data.get("daily_max_minutes") is not None:
        coach.daily_max_minutes = int(data["daily_max_minutes"])

    for field in ("work_start", "work_end"):
        raw = data.get(field)
        if not raw:
            continue
        hour, minute = (int(part) for part in raw.split(":"))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValidationError(f"时间格式不正确：{raw}", field=field)
        setattr(coach, field, time(hour, minute))

    if coach.work_end <= coach.work_start:
        raise ValidationError("下班时间必须晚于上班时间", field="work_end")

    db.commit()
    db.refresh(coach)
    return coach_profile(db=db, coach_id=coach_id)


@router.get("/coach/profile", response_model=CoachProfileOut)
def coach_profile(
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> CoachProfileOut:
    coach = db.get(Coach, coach_id)
    if coach is None:
        raise NotFoundError("教练不存在")

    active = db.execute(
        select(func.count(Student.id)).where(
            Student.coach_id == coach_id, Student.status == StudentStatus.ACTIVE
        )
    ).scalar_one()
    lessons = db.execute(
        select(func.count(Lesson.id)).where(Lesson.coach_id == coach_id)
    ).scalar_one()

    return CoachProfileOut(
        id=coach.id,
        name=coach.name,
        phone=coach.phone,
        depot_address=coach.depot_address,
        depot_city=coach.depot_city,
        depot_lng=coach.depot_lng,
        depot_lat=coach.depot_lat,
        daily_max_minutes=coach.daily_max_minutes,
        work_start=coach.work_start.strftime("%H:%M"),
        work_end=coach.work_end.strftime("%H:%M"),
        time_preference=coach.time_preference,
        students_active=int(active),
        lessons_total=int(lessons),
    )


__all__ = ["TOKEN_MAX_AGE", "issue_token", "router"]
