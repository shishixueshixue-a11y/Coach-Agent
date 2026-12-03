"""ASR Provider 工厂：按 .env 的 ASR_PROVIDER 选实现。

`auto` 的语义是"有 Key 就走真实通道，没 Key 就 Mock"——这样 `.env` 只填一个 Key
就能生效，而 clone 下来没填任何 Key 的人也不会 500。
"""

from __future__ import annotations

from functools import lru_cache

from app.config import get_settings
from app.providers.asr.base import ASRError, ASRProvider, Transcript
from app.providers.asr.mock import MockASRProvider
from app.providers.asr.siliconflow import SiliconFlowASR

__all__ = ["ASRError", "ASRProvider", "Transcript", "asr_provider_name", "get_asr_provider"]


def asr_provider_name() -> str:
    settings = get_settings()
    name = (settings.asr_provider or "auto").strip().lower()
    if name == "auto":
        return "siliconflow" if settings.siliconflow_api_key else "mock"
    return name


@lru_cache(maxsize=4)
def _provider_for(
    name: str, api_key: str, base_url: str, model: str, timeout: float
) -> ASRProvider:
    """复用实例：httpx.Client 初始化要加载 CA 证书（实测 0.6 秒），别每个请求建一个。"""
    if name == "mock":
        return MockASRProvider()
    if name == "siliconflow":
        return SiliconFlowASR(api_key=api_key, base_url=base_url, model=model, timeout=timeout)
    raise RuntimeError(f"未知的 ASR_PROVIDER={name}，只支持 auto / mock / siliconflow")


def get_asr_provider() -> ASRProvider:
    settings = get_settings()
    return _provider_for(
        asr_provider_name(),
        settings.siliconflow_api_key,
        settings.asr_base_url,
        settings.asr_model,
        settings.asr_timeout,
    )
