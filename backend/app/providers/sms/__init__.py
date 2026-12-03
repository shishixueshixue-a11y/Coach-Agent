"""短信 Provider 工厂：按 .env 的 SMS_PROVIDER 选实现。"""

from app.config import get_settings
from app.providers.sms.base import SendResult, SmsError, SmsProvider
from app.providers.sms.mock import MockSmsProvider

__all__ = ["SendResult", "SmsError", "SmsProvider", "get_sms_provider"]


def get_sms_provider() -> SmsProvider:
    settings = get_settings()
    provider = settings.sms_provider

    if provider == "mock":
        return MockSmsProvider()

    if provider == "aliyun":
        raise RuntimeError(
            "SMS_PROVIDER=aliyun，但阿里云短信实现属于 P1：需要企业资质、签名与模板报备。"
            "本期请用 SMS_PROVIDER=mock（会打印到控制台并写 notifications 表）。"
        )

    raise RuntimeError(f"未知的 SMS_PROVIDER={provider}，只支持 mock / aliyun")
