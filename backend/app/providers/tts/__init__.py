"""TTS Provider 工厂。

三种模式：
- `auto`（默认）：有 SILICONFLOW_API_KEY 就用服务端合成，没有就交给浏览器 speechSynthesis；
- `siliconflow`：强制服务端合成（Key 没配会报 503，便于早发现配置漏了）；
- `mock`：服务端返回 0.4 秒静音 WAV，仅供测试/断网演示。
"""

from __future__ import annotations

from functools import lru_cache

from app.config import get_settings
from app.providers.tts.base import Speech, TTSError, TTSProvider
from app.providers.tts.mock import MockTTSProvider
from app.providers.tts.siliconflow import SiliconFlowTTS

__all__ = ["Speech", "TTSError", "TTSProvider", "get_tts_provider", "tts_mode", "tts_provider_name"]


def tts_provider_name() -> str:
    settings = get_settings()
    name = (settings.tts_provider or "auto").strip().lower()
    if name == "auto":
        return "siliconflow" if settings.siliconflow_api_key else "browser"
    return name


def tts_mode() -> str:
    """server = 调 /api/tts/speak；client = 前端用 speechSynthesis。"""
    return "client" if tts_provider_name() == "browser" else "server"


@lru_cache(maxsize=4)
def _provider_for(
    name: str, api_key: str, base_url: str, model: str, voice: str, timeout: float
) -> TTSProvider:
    """复用实例：省掉每次请求 0.6 秒的 SSL 上下文初始化。"""
    if name == "mock":
        return MockTTSProvider()
    if name == "siliconflow":
        return SiliconFlowTTS(
            api_key=api_key, base_url=base_url, model=model, voice=voice, timeout=timeout
        )
    raise RuntimeError(f"未知的 TTS_PROVIDER={name}，只支持 auto / mock / siliconflow / browser")


def get_tts_provider() -> TTSProvider:
    settings = get_settings()
    name = tts_provider_name()

    if name == "browser":
        raise RuntimeError("TTS_PROVIDER=browser：由浏览器 speechSynthesis 朗读，服务端不合成")

    return _provider_for(
        name,
        settings.siliconflow_api_key,
        settings.tts_base_url,
        settings.tts_model,
        settings.tts_voice,
        settings.tts_timeout,
    )
