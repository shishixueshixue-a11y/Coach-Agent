"""健康检查：给 Docker healthcheck、云监控、上线验收用。"""

import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health", response_model=None)
def health(db: Session = Depends(get_db)) -> dict[str, str] | JSONResponse:
    """进程活着 + 数据库可连，才返回 200；数据库挂了返回 503，便于容器重启。"""
    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - 健康检查不能因为异常类型不同而崩
        logger.warning("health check: database unreachable", exc_info=True)
        return JSONResponse(status_code=503, content={"status": "degraded", "db": "down"})
    return {"status": "ok", "db": "ok"}
