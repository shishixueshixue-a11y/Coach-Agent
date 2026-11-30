"""HTTP 层依赖集合：数据库会话、当前教练。

路由统一从这里 import 依赖，而不是直接 import app.db.session。
Day 7 加鉴权时，只需在 get_current_coach_id 里换成"从 JWT 解析"，
所有路由的签名都不用改。
"""

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Coach
from app.services.errors import NotFoundError

__all__ = ["get_current_coach_id", "get_db"]


def get_current_coach_id(db: Session = Depends(get_db)) -> int:
    """P0 是单教练系统：直接取库里唯一那个教练。

    还没 seed 就跑接口时，给出可操作的错误，而不是返回一个不存在的 id。
    """
    coach_id = db.execute(select(Coach.id).order_by(Coach.id).limit(1)).scalar_one_or_none()
    if coach_id is None:
        raise NotFoundError("系统里还没有教练，请先运行 python -m scripts.seed")
    return coach_id
