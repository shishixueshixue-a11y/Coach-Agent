"""LLM 客户端：指向 DeepSeek 的 OpenAI 兼容接口。

两个容易踩的点：
1. DeepSeek 的 base_url 既接受 `https://api.deepseek.com` 也接受 `.../v1`，
   但 langchain-openai 拼路径时要求带 `/v1`，所以这里统一补齐。
2. 温度默认 0：这是业务系统，要的是"照规则办事"，不是"有创意"。
"""

from __future__ import annotations

from langchain_openai import ChatOpenAI

from app.config import get_settings


def normalize_base_url(url: str) -> str:
    base = (url or "").rstrip("/")
    if not base.endswith("/v1"):
        base = f"{base}/v1"
    return base


def build_llm(*, model: str | None = None, temperature: float = 0.0) -> ChatOpenAI:
    settings = get_settings()
    if not settings.llm_api_key:
        raise RuntimeError("LLM_API_KEY 为空：请在仓库根 .env 填入 DeepSeek Key")
    return ChatOpenAI(
        model=model or settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=normalize_base_url(settings.llm_base_url),
        temperature=temperature,
        timeout=60,
        max_retries=2,
    )
