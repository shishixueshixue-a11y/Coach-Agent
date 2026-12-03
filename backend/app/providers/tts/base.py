"""语音合成 Provider 接口。

前端默认用浏览器内置 `speechSynthesis`（0 成本、无网络）；只有需要"统一音色/服务端存档"
时才切到硅基流动。两条路都能用，靠 `.env` 的 `TTS_PROVIDER` 决定。
"""

from __future__ import annotations

from typing import NamedTuple, Protocol, runtime_checkable


class TTSError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.message = message
        self.retryable = retryable


class Speech(NamedTuple):
    audio: bytes
    media_type: str
    provider: str


@runtime_checkable
class TTSProvider(Protocol):
    name: str

    def synthesize(self, text: str) -> Speech:
        """返回音频字节。失败抛 TTSError。"""
        ...
