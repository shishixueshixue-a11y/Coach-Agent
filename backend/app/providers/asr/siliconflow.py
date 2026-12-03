"""硅基流动语音识别（OpenAI 兼容的 /audio/transcriptions）。

一个 Key 同时供 ASR 与 TTS 使用，模型与地址都在 .env 里，换模型不改代码。
"""

from __future__ import annotations

from pathlib import PurePath

import httpx

from app.config import get_settings
from app.providers.asr.base import ASRError, Transcript

# 各浏览器/手机录出来的容器格式 → Content-Type。猜错时按 octet-stream 传，服务端多半也能收。
_MIME_BY_SUFFIX = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
}


def guess_mime(filename: str) -> str:
    return _MIME_BY_SUFFIX.get(PurePath(filename).suffix.lower(), "application/octet-stream")


class SiliconFlowASR:
    name = "siliconflow"

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key
        self.base_url = (base_url or settings.asr_base_url).rstrip("/")
        self.model = model or settings.asr_model
        self._client = client or httpx.Client(timeout=timeout)

    def transcribe(self, audio: bytes, filename: str) -> Transcript:
        if not self.api_key:
            raise ASRError("未配置 SILICONFLOW_API_KEY", retryable=False)
        if not audio:
            raise ASRError("音频为空", retryable=False)

        url = f"{self.base_url}/audio/transcriptions"
        try:
            response = self._client.post(
                url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": (filename, audio, guess_mime(filename))},
                data={"model": self.model},
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ASRError(f"语音识别请求失败：{exc}") from exc

        if response.status_code == 401:
            raise ASRError("语音识别鉴权失败：SILICONFLOW_API_KEY 无效", retryable=False)
        if response.status_code == 429:
            raise ASRError("语音识别被限流，请稍后重试", retryable=True)
        if response.status_code >= 500:
            raise ASRError(f"语音识别服务异常（HTTP {response.status_code}）", retryable=True)
        if response.status_code >= 400:
            raise ASRError(
                f"语音识别失败（HTTP {response.status_code}）：{response.text[:200]}",
                retryable=False,
            )

        text = ""
        try:
            text = (response.json().get("text") or "").strip()
        except ValueError as exc:  # 返回体不是 JSON，说明服务端行为变了
            raise ASRError("语音识别返回格式异常", retryable=False) from exc

        if not text:
            # 静音/风声会被识别成空串，这属于"换个音频再试"，标可重试
            raise ASRError("没有识别到语音内容，请靠近麦克风再说一次", retryable=True)
        return Transcript(text=text, provider=self.name)
