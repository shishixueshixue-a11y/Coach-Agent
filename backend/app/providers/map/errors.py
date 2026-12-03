"""地图服务的异常类型。

单独放一个模块，而不是塞进 services/errors.py：providers 层不应该依赖 services 层，
否则"接口层 → 业务层 → 外部服务层"的依赖方向就被破坏了。
上层（service）捕获 MapServiceError 后，再翻译成对教练友好的话。
"""

from __future__ import annotations


class MapServiceError(RuntimeError):
    """地图服务不可用、配额耗尽、Key 无效、地址解析不出来。

    刻意不复用 AppError：这一层不知道 HTTP 状态码的存在，
    由 services 决定"这是 503 还是 422"。
    """

    def __init__(self, message: str, *, infocode: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.infocode = infocode
