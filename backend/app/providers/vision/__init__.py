"""视觉 Provider 工厂。默认 mock：手册允许"模型可 Mock"，且不依赖网络与额度。"""

from app.config import get_settings
from app.providers.vision.base import VisionError, VisionProvider
from app.providers.vision.mock import MockVisionProvider

__all__ = ["VisionError", "VisionProvider", "get_vision_provider"]


def get_vision_provider() -> VisionProvider:
    settings = get_settings()
    provider = settings.vision_provider

    if provider == "mock":
        return MockVisionProvider()

    if provider == "qwen":
        from app.providers.vision.qwen import QwenVisionProvider

        return QwenVisionProvider(
            settings.vision_api_key,
            model=settings.vision_model,
            base_url=settings.vision_base_url,
        )

    raise RuntimeError(f"未知的 VISION_PROVIDER={provider}，只支持 mock / qwen")
