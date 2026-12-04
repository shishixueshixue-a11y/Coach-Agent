"""业务异常：service 抛这些，API 层统一翻译成 HTTP 状态码 + 错误体。

为什么不直接 raise HTTPException：service 不该知道 HTTP 的存在，
否则想换个入口（CLI 脚本、Agent 工具调用）就得 import fastapi。
"""

from __future__ import annotations


class AppError(Exception):
    """所有业务异常的基类。code 给前端做判断，message 给教练看。"""

    code: str = "INTERNAL_ERROR"
    status_code: int = 400

    def __init__(self, message: str, **details: object) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, object] = details

    def to_dict(self) -> dict[str, object]:
        body: dict[str, object] = {"code": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        return body


class UnauthorizedError(AppError):
    """未登录或登录凭证已失效。前端据此清 token 并跳登录页。"""

    code = "UNAUTHORIZED"
    status_code = 401


class ValidationError(AppError):
    """输入不合法：手机号格式、时长档位、时间先后等。"""

    code = "VALIDATION_ERROR"
    status_code = 422


class ConflictError(AppError):
    """与现有数据冲突：手机号重复、时间重叠、通勤不足、状态不允许。"""

    code = "CONFLICT"
    status_code = 409


class NotFoundError(AppError):
    """对象不存在，或不属于当前教练（不区分，避免泄露他人数据是否存在）。"""

    code = "NOT_FOUND"
    status_code = 404


class ServiceUnavailable(AppError):
    """外部能力暂时不可用（视觉模型、识别服务）。503 而不是 500。"""

    code = "SERVICE_UNAVAILABLE"
    status_code = 503
