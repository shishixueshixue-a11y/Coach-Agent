"""登录与当前教练资料。

P0 是单教练系统，"登录"只做演示级门禁：账号密码来自 `.env`
（`AUTH_PHONE` / `AUTH_PASSWORD`），签发签名 token 供前端保存。
真实多用户鉴权（接口级校验）属于 P1，这里不假装它已经存在。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.config import get_settings
from app.models import Coach, Lesson, Student
from app.models.enums import StudentStatus
from app.services.errors import NotFoundError, ValidationError

router = APIRouter(tags=["auth"])

TOKEN_SALT = "coach-auth"
TOKEN_MAX_AGE = 7 * 24 * 3600


class LoginIn(BaseModel):
    phone: str = Field(min_length=4, max_length=20)
    password: str = Field(min_length=1, max_length=64)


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


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().jwt_secret, salt=TOKEN_SALT)


def issue_token(phone: str) -> str:
    return _serializer().dumps({"phone": phone})


def verify_token(token: str) -> str:
    try:
        data = _serializer().loads(token, max_age=TOKEN_MAX_AGE)
    except SignatureExpired as exc:
        raise ValidationError("登录已过期，请重新登录") from exc
    except BadSignature as exc:
        raise ValidationError("登录凭证无效") from exc
    return str(data.get("phone", ""))


@router.post("/auth/login", response_model=LoginOut)
def login(payload: LoginIn, db: Session = Depends(get_db)) -> LoginOut:
    settings = get_settings()
    phone = payload.phone.strip()
    if phone != settings.auth_phone or payload.password != settings.auth_password:
        raise ValidationError("手机号或密码不正确")

    coach = db.execute(select(Coach).order_by(Coach.id)).scalars().first()

    return LoginOut(
        token=issue_token(phone),
        expires_in=TOKEN_MAX_AGE,
        coach={
            "id": coach.id if coach else None,
            "name": coach.name if coach else "王教练",
            "phone": coach.phone if coach else settings.auth_phone,
        },
    )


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


__all__ = ["TOKEN_MAX_AGE", "issue_token", "router", "verify_token"]
