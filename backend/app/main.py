"""FastAPI 入口：只做装配（中间件、路由、异常映射），不写业务逻辑。"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import (
    asr,
    auth,
    chat,
    confirm,
    conversations,
    health,
    lessons,
    map,
    notifications,
    schedules,
    students,
    tts,
    vision,
)
from app.config import get_settings
from app.providers.map.errors import MapServiceError
from app.services.errors import AppError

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


@app.exception_handler(AppError)
async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
    """把业务异常翻译成统一错误体：{code, message, details}。

    好处是前端可以按 code 判断（比如 CONFLICT + requires_confirmation
    就弹二次确认框），而不是靠解析中文文案。
    """
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict())


@app.exception_handler(MapServiceError)
async def handle_map_error(_request: Request, exc: MapServiceError) -> JSONResponse:
    """地图服务不可用时返回 503，而不是 500。

    503 的语义是"依赖的外部服务暂时不可用，稍后重试可能成功"，
    这跟"我们的代码有 bug"（500）是两回事。带上 infocode 方便运维判断
    是配额（10003/10004）还是 Key（10001/10009）问题。
    """
    return JSONResponse(
        status_code=503,
        content={
            "code": "MAP_SERVICE_UNAVAILABLE",
            "message": exc.message,
            "details": {"infocode": exc.infocode} if exc.infocode else {},
        },
    )


app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(map.router, prefix="/api")
app.include_router(students.router, prefix="/api")
app.include_router(lessons.router, prefix="/api")
app.include_router(schedules.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(conversations.router, prefix="/api")
app.include_router(notifications.router, prefix="/api")
app.include_router(vision.router, prefix="/api")
app.include_router(asr.router, prefix="/api")
app.include_router(tts.router, prefix="/api")
app.include_router(confirm.router)


@app.get("/", tags=["meta"])
def root() -> dict[str, str]:
    return {"name": "coach-agent", "docs": "/docs", "health": "/api/health"}
