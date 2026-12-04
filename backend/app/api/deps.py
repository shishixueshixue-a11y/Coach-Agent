"""HTTP 层依赖集合：数据库会话、当前教练。

教练身份来自登录凭证（`Authorization: Bearer <token>`），token 里带 coach_id，
所以"注册的新教练只能看到自己的学员"这件事由这里保证，路由不用各自判断。

没有携带凭证时（历史脚本、部分集成测试）退回到第一个教练 —— 这是 P0 单教练
行为的兼容口子，线上应当关闭；真正多租户时把这个分支删掉即可。
"""

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_db
from app.models import Coach
from app.services.auth_service import verify_token
from app.services.errors import NotFoundError, UnauthorizedError, ValidationError

__all__ = ["get_current_coach_id", "get_db"]


def _first_coach_id(db: Session) -> int:
    coach_id = db.execute(select(Coach.id).order_by(Coach.id).limit(1)).scalar_one_or_none()
    if coach_id is None:
        raise NotFoundError("系统里还没有教练，请先运行 python -m scripts.seed")
    return coach_id


def get_current_coach_id(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> int:
    if authorization and authorization.lower().startswith("bearer "):
        data = verify_token(authorization[7:].strip())
        coach_id = int(data["coach_id"])
        if db.get(Coach, coach_id) is None:
            raise ValidationError("登录的教练不存在，请重新登录")
        return coach_id

    # 没带凭证：默认拒绝。只有本地脚本 / 演示显式打开 ALLOW_ANONYMOUS_COACH 时
    # 才回落到第一个教练（曾经的默认行为，线上等于把 coach #1 的数据全部公开）。
    if get_settings().allow_anonymous_coach:
        return _first_coach_id(db)
    raise UnauthorizedError("请先登录")
