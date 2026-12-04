"""教练账号：注册、登录、密码哈希、登录凭证。

为什么要单独一个 service：`routes/auth.py` 和 `api/deps.py` 都要用凭证解析，
放在路由里会形成循环导入（deps → routes → deps）。把"凭证"和"账号"的规则
收在这里，两边都只依赖它。

密码用标准库 `hashlib.scrypt`，不引 bcrypt：
- 原生支持、无需编译依赖（Windows 上 bcrypt 常装不上）；
- 存储格式 `scrypt$n$r$p$salt$hash`，参数自解释，将来调参不影响老密码校验。
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Coach
from app.providers.map import get_map_provider
from app.providers.sms import get_sms_provider
from app.providers.sms.base import SmsError
from app.services.errors import ConflictError, UnauthorizedError, ValidationError

TOKEN_SALT = "coach-auth"
TOKEN_MAX_AGE = 7 * 24 * 3600  # 7 天

PHONE_RE = re.compile(r"^1[3-9]\d{9}$")

# scrypt 参数：N=2^14 约 16MB 内存、单次 ~50ms，手机时代够用又不拖慢登录
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_KEY_LEN = 32


# ------------------------------------------------------------------ 凭证
def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().jwt_secret, salt=TOKEN_SALT)


def issue_token(coach_id: int, phone: str) -> str:
    return _serializer().dumps({"coach_id": coach_id, "phone": phone})


def verify_token(token: str) -> dict:
    try:
        data = _serializer().loads(token, max_age=TOKEN_MAX_AGE)
    except SignatureExpired as exc:
        raise UnauthorizedError("登录已过期，请重新登录") from exc
    except BadSignature as exc:
        raise UnauthorizedError("登录凭证无效") from exc
    if not data.get("coach_id"):
        raise UnauthorizedError("登录凭证缺少教练信息")
    return data


# ------------------------------------------------------------------ 密码
def hash_password(password: str) -> str:
    if len(password) < 6:
        raise ValidationError("密码至少 6 位")
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_KEY_LEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        scheme, n, r, p, salt_hex, hash_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(hash_hex)),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), hash_hex)


# ------------------------------------------------------------------ 注册 / 登录
def _check_verify_code(phone: str, code: str) -> None:
    provider = get_sms_provider()
    if not hasattr(provider, "check_verify_code"):
        raise ValidationError("当前短信通道不支持验证码校验")
    try:
        passed = provider.check_verify_code(phone, code, None)
    except SmsError as exc:
        raise ValidationError(f"验证码校验失败：{exc.message}") from exc
    if not passed:
        raise ValidationError("验证码不正确或已过期")


def register(
    db: Session,
    *,
    phone: str,
    code: str,
    password: str,
    name: str | None = None,
    depot_address: str = "北京市朝阳区望京SOHO",
    depot_city: str = "北京",
) -> Coach:
    """手机号 + 验证码 + 密码 注册一个新教练。"""
    phone = (phone or "").strip()
    if not PHONE_RE.match(phone):
        raise ValidationError("手机号格式不正确")
    if len(password or "") < 6:
        raise ValidationError("密码至少 6 位")
    if not (depot_address or "").strip():
        raise ValidationError("请填写出发地址（排课的起点）")

    exists = db.execute(select(Coach.id).where(Coach.phone == phone)).scalar_one_or_none()
    if exists is not None:
        raise ConflictError("这个手机号已经注册过了，请直接登录")

    _check_verify_code(phone, (code or "").strip())

    try:
        point = get_map_provider().geocode(depot_address.strip(), depot_city or "北京")
    except Exception as exc:  # noqa: BLE001 - 地图错误统一转成可读提示
        raise ValidationError(f"出发地址解析失败：{exc}") from exc

    coach = Coach(
        name=(name or "").strip() or "教练",
        phone=phone,
        password_hash=hash_password(password),
        depot_address=depot_address.strip(),
        depot_city=depot_city or "北京",
        depot_lng=point.lng,
        depot_lat=point.lat,
    )
    db.add(coach)
    db.flush()
    return coach


def authenticate(db: Session, phone: str, password: str) -> Coach | None:
    """按手机号 + 密码找教练。找不到或密码不对返回 None。"""
    coach = db.execute(
        select(Coach).where(Coach.phone == (phone or "").strip())
    ).scalar_one_or_none()
    if coach is None or not verify_password(password, coach.password_hash):
        return None
    return coach
