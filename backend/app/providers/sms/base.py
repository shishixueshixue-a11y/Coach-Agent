"""短信 Provider 接口。

业务层只依赖这个 Protocol；Mock 与阿里云靠 `.env` 的 `SMS_PROVIDER` 切换，
业务代码零改动 —— 这是手册"Mock 与真实服务可配置切换"的落点。
"""

from __future__ import annotations

from typing import NamedTuple, Protocol, runtime_checkable


class SendResult(NamedTuple):
    message_id: str
    ok: bool


class SmsError(RuntimeError):
    """发送失败（网络、限流、模板未报备）。调用方据此决定是否重试。"""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


@runtime_checkable
class SmsProvider(Protocol):
    name: str

    def send(self, phone: str, content: str) -> SendResult:
        """发送一条短信。失败抛 SmsError，不要返回 None。"""
        ...
