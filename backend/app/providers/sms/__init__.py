"""短信 Provider 工厂：按 .env 的 SMS_PROVIDER 选实现。

三种实现的能力不一样，业务层靠 `supports_notice` 判断走哪条分支：
- `mock`：打印到控制台，通知与验证码都支持（验证码固定 123456）；
- `pnvs`：阿里云号码认证·短信认证，真发短信，但**只能发验证码**，个人免资质、当天可用；
- `aliyun`：阿里云短信服务，可发通知短信，需要签名与模板报备（尚未实现）。
"""

from app.config import get_settings
from app.providers.sms.base import (
    SendResult,
    SmsError,
    SmsProvider,
    VerifyCodeProvider,
    VerifySendResult,
)
from app.providers.sms.mock import MOCK_VERIFY_CODE, MockSmsProvider

__all__ = [
    "MOCK_VERIFY_CODE",
    "SendResult",
    "SmsError",
    "SmsProvider",
    "VerifyCodeProvider",
    "VerifySendResult",
    "get_sms_provider",
]


def get_sms_provider() -> SmsProvider:
    settings = get_settings()
    provider = (settings.sms_provider or "mock").strip().lower()

    if provider == "mock":
        return MockSmsProvider()

    if provider == "pnvs":
        from app.providers.sms.pnvs import PnvsSmsProvider

        return PnvsSmsProvider(
            access_key_id=settings.sms_access_key_id,
            access_key_secret=settings.sms_access_key_secret,
            sign_name=settings.sms_sign_name,
            template_code=settings.sms_template_code,
            template_param=settings.sms_template_param,
            valid_minutes=settings.sms_verify_valid_minutes,
            code_length=settings.sms_verify_code_length,
            return_verify_code=settings.sms_verify_return_code,
        )

    if provider == "aliyun":
        raise RuntimeError(
            "SMS_PROVIDER=aliyun 需要短信服务的签名与模板报备（个人较难申请）。"
            "想马上能收到短信，用 SMS_PROVIDER=pnvs（号码认证·短信认证，只发验证码）。"
        )

    raise RuntimeError(f"未知的 SMS_PROVIDER={provider}，只支持 mock / pnvs / aliyun")
