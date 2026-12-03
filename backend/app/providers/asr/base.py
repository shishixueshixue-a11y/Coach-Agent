"""语音识别 Provider 接口。

业务层只依赖这个 Protocol；Mock 与硅基流动靠 `.env` 的 `ASR_PROVIDER` 切换，
`/api/asr/transcribe` 的入参出参形状完全不变 —— 这是"Mock 与真实服务可配置切换"的落点。
"""

from __future__ import annotations

from typing import NamedTuple, Protocol, runtime_checkable


class ASRError(RuntimeError):
    """识别失败（鉴权、限流、格式不支持、网络超时）。

    retryable 用来区分"换个时机再试可能成功"和"配置/参数错了，重试也是错"。
    """

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


class Transcript(NamedTuple):
    text: str
    provider: str


@runtime_checkable
class ASRProvider(Protocol):
    name: str

    def transcribe(self, audio: bytes, filename: str) -> Transcript:
        """把音频转成文字。失败抛 ASRError，不要返回空字符串。"""
        ...
