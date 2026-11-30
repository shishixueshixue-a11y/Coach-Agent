"""FastAPI 入口：只做装配（中间件、路由、异常映射），不写业务逻辑。"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import health, lessons, students
from app.config import get_settings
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


app.include_router(health.router, prefix="/api")
app.include_router(students.router, prefix="/api")
app.include_router(lessons.router, prefix="/api")


@app.get("/", tags=["meta"])
def root() -> dict[str, str]:
    return {"name": "coach-agent", "docs": "/docs", "health": "/api/health"}
