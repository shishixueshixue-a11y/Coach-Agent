"""短信 Provider 接口。

业务层只依赖这些 Protocol；Mock / 阿里云短信 / 阿里云号码认证（短信认证）
靠 `.env` 的 `SMS_PROVIDER` 切换，业务代码零改动。

**为什么要区分两种能力**：
- 阿里云「短信服务」可以发通知短信（自定义模板 + 链接），但签名要报备；
- 阿里云「号码认证服务 - 短信认证」当天可用、个人免资质，但**只能发验证码**。
两者能力不同，所以接口拆成 `send()`（发通知）与 `send_verify_code()`（发验证码），
Provider 用 `supports_notice` 声明自己属于哪一类，业务层据此走不同分支。
"""

from __future__ import annotations

from typing import NamedTuple, Protocol, runtime_checkable


class SendResult(NamedTuple):
    message_id: str
    ok: bool


class VerifySendResult(NamedTuple):
    """验证码短信的发送结果。

    - message_id：平台返回的 RequestId，用于排障；
    - out_id：本次验证码的业务流水号，核验时要带上；
    - debug_code：只有 Mock 或显式要求回传时才有值，线上应为 None。
    """

    message_id: str
    out_id: str | None = None
    debug_code: str | None = None


class SmsError(RuntimeError):
    """发送失败（网络、限流、模板未报备、号码非法）。调用方据此决定是否重试。"""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


@runtime_checkable
class SmsProvider(Protocol):
    name: str
    # 能不能发"通知"（自由文本 + 链接）。号码认证服务的短信认证为 False。
    supports_notice: bool

    def send(self, phone: str, content: str) -> SendResult:
        """发送一条通知短信。能力不支持时抛不可重试的 SmsError。"""
        ...


@runtime_checkable
class VerifyCodeProvider(Protocol):
    name: str

    def send_verify_code(self, phone: str) -> VerifySendResult:
        """发送 4-6 位验证码短信。失败抛 SmsError。"""
        ...

    def check_verify_code(self, phone: str, code: str, out_id: str | None = None) -> bool:
        """核验验证码。平台侧会做过期与错误次数控制，不要自己再存一份。"""
        ...
