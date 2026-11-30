"""FastAPI 入口：只做装配（中间件、路由、生命周期），不写业务逻辑。"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health
from app.config import get_settings

settings = get_settings()

app = FastAPI(
    title="陪练教练智能助手 API",
    version="0.1.0",
    description="建档 / 排课 / 通知 / 确认闭环",
)

# 开发时前端走 Vite 代理（同源），这里保留 CORS 是为了直连 8000 调试的场景
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api")


@app.get("/", tags=["meta"])
def root() -> dict[str, str]:
    return {"name": "coach-agent", "docs": "/docs", "health": "/api/health"}
