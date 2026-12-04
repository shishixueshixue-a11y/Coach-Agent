"""FastAPI 入口：只做装配（中间件、路由、异常映射），不写业务逻辑。"""

import logging
import time
import uuid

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

# 统一日志格式：带时间、级别、请求号，方便和 LangSmith 的 trace 对照
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)

logger = logging.getLogger("app.request")

# 线上配置自检：默认密钥 + 匿名回落都是"部署即失守"的组合。
# 本地 dev/test 不拦，只把问题喊出来；生产直接拒绝启动。
if settings.app_env not in {"dev", "test"}:
    insecure = []
    if (
        settings.jwt_secret in {"change-me", "change-me-in-production"}
        or len(settings.jwt_secret) < 32
    ):
        insecure.append("JWT_SECRET 仍是默认值或长度不足 32")
    if settings.allow_anonymous_coach:
        insecure.append("ALLOW_ANONYMOUS_COACH 不能在生产开启")
    if insecure:
        raise RuntimeError("生产配置不安全：" + "；".join(insecure))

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


@app.middleware("http")
async def request_logging(request: Request, call_next):  # noqa: ANN001, ANN201
    """一次请求一行日志：方法、路径、状态码、耗时、请求号。

    请求号同时回写到 `X-Request-ID` 响应头：前端报错时截个图，
    后端凭这个号能直接定位到那一条日志和对应的 LangSmith trace。
    """
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        cost = (time.perf_counter() - started) * 1000
        logger.exception(
            "%s %s -> 500 %.0fms rid=%s",
            request.method,
            request.url.path,
            cost,
            request_id,
        )
        raise

    cost = (time.perf_counter() - started) * 1000
    response.headers["X-Request-ID"] = request_id
    level = logging.WARNING if response.status_code >= 500 else logging.INFO
    logger.log(
        level,
        "%s %s -> %s %.0fms rid=%s",
        request.method,
        request.url.path,
        response.status_code,
        cost,
        request_id,
    )
    return response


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
