"""全局配置：所有环境变量只在这里读一次。

约定：
- 变量名 = 字段名的大写（AMAP_KEY -> amap_key），由 pydantic-settings 自动映射；
- 仓库根目录的 .env 同时服务本地开发与 Docker Compose，避免两份配置漂移；
- 任何模块都不允许直接 os.environ["XXX"]，一律 get_settings().xxx，便于测试替换。
"""

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> backend/app -> backend -> 仓库根
ROOT_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT_DIR / ".env"

# LangSmith 的 tracer 直接读 os.environ，不认 pydantic 的 .env 文件。
# 不把这两个前缀同步进环境，就会出现"key 填了、trace 一条没有"的情况。
_TRACING_PREFIXES = ("LANGSMITH_", "LANGCHAIN_")


def _export_tracing_env() -> None:
    if not ENV_FILE.exists():
        return
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        # setdefault：命令行/CI 里显式设的值优先，不会被 .env 覆盖
        if key.startswith(_TRACING_PREFIXES) and value:
            os.environ.setdefault(key, value)


_export_tracing_env()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/coach"
    frontend_origin: str = "http://localhost:5173"
    # 短信里确认链接用的域名（本地演示直接指向 API）
    public_base_url: str = "http://127.0.0.1:8000"
    jwt_secret: str = "change-me"
    # 兼容口子：没有 Authorization 时是否回落成"第一个教练"。
    # 仅供本地脚本/演示使用；线上必须为 false，否则整个 API 等于免登录。
    allow_anonymous_coach: bool = False

    # 演示用登录账号（P0 单教练；真实鉴权是 P1）
    auth_phone: str = "13900000001"
    auth_password: str = "coach123"

    amap_key: str = ""
    map_provider: str = "amap"  # amap | mock

    # Agent 检查点：memory（默认，重启丢确认状态）| postgres（断点恢复）
    agent_checkpointer: str = "memory"

    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"

    # 视觉：mock（默认，手册允许"模型可 Mock"）/ qwen（需 dashscope 可用）
    vision_provider: str = "mock"

    vision_api_key: str = ""
    vision_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    vision_model: str = "qwen-vl-max"

    # mock：打印到控制台；pnvs：号码认证·短信认证（只发验证码，个人免资质）
    # aliyun：短信服务的通知短信（需要签名与模板报备）
    sms_provider: str = "mock"
    sms_access_key_id: str = ""
    sms_access_key_secret: str = ""
    sms_sign_name: str = ""
    sms_template_code: str = ""
    # 模板变量：阿里云预设验证码模板要求必须传 {"code":"##code##"}，
    # 其中 ##code## 会被平台替换成实际验证码；自定义模板时按模板内容改这里。
    sms_template_param: str = '{"code":"##code##","min":"5"}'
    # 验证码有效期（分钟）与长度；仅在 pnvs 通道生效
    sms_verify_valid_minutes: int = 5
    sms_verify_code_length: int = 6
    # 调试用：让阿里云把验证码回传（只在测试环境开）
    sms_verify_return_code: bool = False

    # 语音：硅基流动一个 Key 同时管 ASR + TTS（https://api.siliconflow.cn/v1）
    # provider=auto 的语义：配了 Key 就用真实通道，没配就退回 Mock，保证 clone 下来能跑。
    siliconflow_api_key: str = ""
    asr_provider: str = "auto"  # auto | mock | siliconflow
    asr_base_url: str = "https://api.siliconflow.cn/v1"
    asr_model: str = "FunAudioLLM/SenseVoiceSmall"
    asr_timeout: float = 30.0
    tts_provider: str = "auto"  # auto | mock | siliconflow
    tts_base_url: str = "https://api.siliconflow.cn/v1"
    tts_model: str = "FunAudioLLM/CosyVoice2-0.5B"
    tts_voice: str = "FunAudioLLM/CosyVoice2-0.5B:anna"
    tts_timeout: float = 30.0


@lru_cache
def get_settings() -> Settings:
    """进程内只构造一次；测试里可用 get_settings.cache_clear() 重置。"""
    return Settings()
