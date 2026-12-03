"""硅基流动语音合成（/audio/speech）：返回二进制音频。

音色名必须带模型前缀（`FunAudioLLM/CosyVoice2-0.5B:anna`），只写 `anna` 会 400。
"""

from __future__ import annotations

import httpx

from app.config import get_settings
from app.providers.tts.base import Speech, TTSError


class SiliconFlowTTS:
    name = "siliconflow"

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        model: str | None = None,
        voice: str | None = None,
        timeout: float = 30.0,
        client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key
        self.base_url = (base_url or settings.tts_base_url).rstrip("/")
        self.model = model or settings.tts_model
        self.voice = voice or settings.tts_voice
        self._client = client or httpx.Client(timeout=timeout)

    def synthesize(self, text: str) -> Speech:
        if not self.api_key:
            raise TTSError("未配置 SILICONFLOW_API_KEY", retryable=False)
        text = text.strip()
        if not text:
            raise TTSError("待合成文本为空", retryable=False)

        try:
            response = self._client.post(
                f"{self.base_url}/audio/speech",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "input": text,
                    "voice": self.voice,
                    "response_format": "mp3",
                    "stream": False,
                },
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TTSError(f"语音合成请求失败：{exc}") from exc

        if response.status_code == 401:
            raise TTSError("语音合成鉴权失败：SILICONFLOW_API_KEY 无效", retryable=False)
        if response.status_code == 429:
            raise TTSError("语音合成被限流，请稍后重试", retryable=True)
        if response.status_code >= 500:
            raise TTSError(f"语音合成服务异常（HTTP {response.status_code}）", retryable=True)
        if response.status_code >= 400:
            raise TTSError(
                f"语音合成失败（HTTP {response.status_code}）：{response.text[:200]}",
                retryable=False,
            )

        audio = response.content
        if not audio:
            raise TTSError("语音合成返回空音频", retryable=True)
        return Speech(
            audio=audio,
            media_type=response.headers.get("content-type", "audio/mpeg"),
            provider=self.name,
        )
