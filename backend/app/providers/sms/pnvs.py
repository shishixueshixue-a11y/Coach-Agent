"""阿里云「号码认证服务 - 短信认证」：真正能发短信出去，但只发验证码。

为什么用它而不是短信服务：个人实名即可开通，**不用申请签名和模板**，
平台赠送一套预置签名 + 验证码模板，当天就能发；短信服务的签名要
备案域名/公众号等资质，报备还要 10–15 个工作日。

能力边界必须说清楚：它只能发"验证码"，不能把课程内容写进短信。
所以我们的流程是「短信收码 + 确认页输码」：
  1. 发送时调 SendSmsVerifyCode → 学员收到 6 位验证码；
  2. 学员打开确认链接（教练微信转过去），页面显示课程信息；
  3. 输入验证码 → 调 CheckSmsVerifyCode（核验免费）→ 课程确认。

签名与模板用控制台里的「系统赠送」那一套，两者必须配套，不能交叉使用。
"""

from __future__ import annotations

import logging

from alibabacloud_dypnsapi20170525 import models as dypns_models
from alibabacloud_dypnsapi20170525.client import Client as DypnsClient
from alibabacloud_tea_openapi import models as open_api_models
from alibabacloud_tea_util import models as util_models

from app.providers.sms.base import SendResult, SmsError, VerifySendResult

logger = logging.getLogger(__name__)

ENDPOINT = "dypnsapi.aliyuncs.com"

# 这些错误码代表"过一会儿再试可能成功"，其余（号码非法、模板不对）重试没意义
_RETRYABLE_CODES = {
    "isv.BUSINESS_LIMIT_CONTROL",
    "isv.FLOW_CONTROL",
    "isv.SYSTEM_BUSY",
    "ServiceUnavailable",
}


class PnvsSmsProvider:
    name = "pnvs"
    # 号码认证只能发验证码，业务层据此改走验证码分支
    supports_notice = False

    def __init__(
        self,
        access_key_id: str,
        access_key_secret: str,
        sign_name: str,
        template_code: str,
        *,
        valid_minutes: int = 5,
        code_length: int = 6,
        return_verify_code: bool = False,
        client: object | None = None,
    ) -> None:
        if not (access_key_id and access_key_secret):
            raise SmsError("SMS_PROVIDER=pnvs 但未配置 AccessKey", retryable=False)
        if not (sign_name and template_code):
            raise SmsError(
                "SMS_PROVIDER=pnvs 但未配置 SMS_SIGN_NAME / SMS_TEMPLATE_CODE"
                "（控制台「系统赠送」的签名与模板，必须配套使用）",
                retryable=False,
            )
        self.sign_name = sign_name
        self.template_code = template_code
        self.valid_minutes = valid_minutes
        self.code_length = code_length
        # 调试开关：为 True 时阿里云会把验证码回传（仅建议在测试环境开）
        self.return_verify_code = return_verify_code
        self._runtime = util_models.RuntimeOptions(read_timeout=10000, connect_timeout=5000)
        self._client = client or self._build_client(access_key_id, access_key_secret)

    @staticmethod
    def _build_client(access_key_id: str, access_key_secret: str) -> DypnsClient:
        config = open_api_models.Config(
            access_key_id=access_key_id,
            access_key_secret=access_key_secret,
        )
        config.endpoint = ENDPOINT
        return DypnsClient(config)

    # ------------------------------------------------------------------ 通知
    def send(self, phone: str, content: str) -> SendResult:  # noqa: ARG002
        raise SmsError(
            "号码认证服务的短信认证只能发验证码，不能发通知内容。"
            "要发带课程信息的通知短信，请等短信服务签名报备通过后把 SMS_PROVIDER 改为 aliyun。",
            retryable=False,
        )

    # ------------------------------------------------------------ 验证码
    def send_verify_code(self, phone: str) -> VerifySendResult:
        request = dypns_models.SendSmsVerifyCodeRequest(
            phone_number=phone,
            sign_name=self.sign_name,
            template_code=self.template_code,
            valid_time=self.valid_minutes,
            code_length=self.code_length,
            interval=60,
            return_verify_code=self.return_verify_code,
        )
        try:
            response = self._client.send_sms_verify_code_with_options(request, self._runtime)
        except Exception as exc:  # noqa: BLE001 - SDK 会抛 TeaException / 网络异常
            raise SmsError(f"验证码短信发送失败：{exc}") from exc

        body = response.body
        if body is None or body.code != "OK":
            code = getattr(body, "code", "") or ""
            message = getattr(body, "message", "") or "未知错误"
            raise SmsError(
                f"验证码短信被拒绝：{message}（{code}）",
                retryable=code in _RETRYABLE_CODES,
            )

        model = body.model
        return VerifySendResult(
            message_id=body.request_id or "",
            out_id=getattr(model, "out_id", None),
            debug_code=getattr(model, "verify_code", None) if self.return_verify_code else None,
        )

    def check_verify_code(self, phone: str, code: str, out_id: str | None = None) -> bool:
        request = dypns_models.CheckSmsVerifyCodeRequest(
            phone_number=phone,
            verify_code=(code or "").strip(),
            out_id=out_id,
        )
        try:
            response = self._client.check_sms_verify_code_with_options(request, self._runtime)
        except Exception as exc:  # noqa: BLE001
            logger.warning("验证码核验异常：%s", exc)
            raise SmsError(f"验证码核验失败：{exc}") from exc

        body = response.body
        if body is None or body.code != "OK":
            code_str = getattr(body, "code", "") or ""
            message = getattr(body, "message", "") or "未知错误"
            raise SmsError(f"验证码核验被拒绝：{message}（{code_str}）", retryable=False)

        model = body.model
        return getattr(model, "verify_result", "") == "PASS"
