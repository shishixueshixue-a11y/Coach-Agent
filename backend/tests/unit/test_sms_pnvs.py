"""号码认证（pnvs）短信 Provider 的契约测试：不联网，用假 client。

重点验证三件事：
1. 发给阿里云的参数对不对（签名/模板/有效期/长度）；
2. 错误码能翻译成"可重试 / 不可重试"；
3. 它**不能**发通知短信——这个能力边界要在代码层挡住，而不是靠文档。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.providers.sms.base import SmsError
from app.providers.sms.mock import MOCK_VERIFY_CODE, MockSmsProvider
from app.providers.sms.pnvs import PnvsSmsProvider


class FakeBody:
    def __init__(self, code="OK", message="", request_id="req-1", model=None):
        self.code = code
        self.message = message
        self.request_id = request_id
        self.model = model


class FakeResponse:
    def __init__(self, body):
        self.body = body


class FakeClient:
    def __init__(self, send_body=None, check_body=None, error=None):
        self.send_body = send_body or FakeBody(
            model=SimpleNamespace(out_id="out-1", verify_code="654321")
        )
        self.check_body = check_body or FakeBody(model=SimpleNamespace(verify_result="PASS"))
        self.error = error
        self.send_request = None
        self.check_request = None

    def send_sms_verify_code_with_options(self, request, runtime):  # noqa: ARG002
        if self.error:
            raise self.error
        self.send_request = request
        return FakeResponse(self.send_body)

    def check_sms_verify_code_with_options(self, request, runtime):  # noqa: ARG002
        if self.error:
            raise self.error
        self.check_request = request
        return FakeResponse(self.check_body)


def make_provider(client: FakeClient, **kwargs) -> PnvsSmsProvider:
    return PnvsSmsProvider(
        access_key_id="ak",
        access_key_secret="sk",
        sign_name="阿里云短信认证",
        template_code="100001",
        client=client,
        **kwargs,
    )


def test_send_verify_code_passes_preset_sign_and_template():
    client = FakeClient()
    provider = make_provider(client)

    result = provider.send_verify_code("13800138000")

    request = client.send_request
    assert request.phone_number == "13800138000"
    assert request.sign_name == "阿里云短信认证"
    assert request.template_code == "100001"
    # 预设验证码模板必须带这个变量，否则阿里云报 MissingTemplateParam
    assert request.template_param == '{"code":"##code##","min":"5"}'
    # 占位符模式要求传 CodeType（1=纯数字），否则 INVALID_PARAMETERS
    assert request.code_type == 1
    # ValidTime 的单位是秒：5 分钟 = 300 秒
    assert request.valid_time == 300
    assert request.code_length == 6
    assert result.message_id == "req-1"
    assert result.out_id == "out-1"
    # 默认不回传验证码，debug_code 必须为空
    assert result.debug_code is None


def test_send_verify_code_can_return_code_for_debug():
    client = FakeClient()
    provider = make_provider(client, return_verify_code=True)
    result = provider.send_verify_code("13800138000")
    assert result.debug_code == "654321"


def test_illegal_phone_is_not_retryable():
    client = FakeClient(send_body=FakeBody(code="isv.MOBILE_NUMBER_ILLEGAL", message="号码非法"))
    provider = make_provider(client)

    with pytest.raises(SmsError) as exc:
        provider.send_verify_code("123")

    assert exc.value.retryable is False
    assert "号码非法" in exc.value.message


def test_rate_limit_is_retryable():
    client = FakeClient(send_body=FakeBody(code="isv.BUSINESS_LIMIT_CONTROL", message="触发限流"))
    provider = make_provider(client)

    with pytest.raises(SmsError) as exc:
        provider.send_verify_code("13800138000")

    assert exc.value.retryable is True


def test_check_verify_code_pass_and_fail():
    client = FakeClient()
    provider = make_provider(client)

    assert provider.check_verify_code("13800138000", " 123456 ", "out-1") is True
    assert client.check_request.verify_code == "123456"
    assert client.check_request.out_id == "out-1"

    client.check_body = FakeBody(model=SimpleNamespace(verify_result="UNKNOWN"))
    assert provider.check_verify_code("13800138000", "000000", "out-1") is False


def test_notice_sms_is_rejected_with_clear_message():
    provider = make_provider(FakeClient())
    assert provider.supports_notice is False

    with pytest.raises(SmsError) as exc:
        provider.send("13800138000", "课程通知")

    assert exc.value.retryable is False
    assert "只能发验证码" in exc.value.message


def test_missing_sign_config_fails_fast():
    with pytest.raises(SmsError) as exc:
        PnvsSmsProvider(
            access_key_id="ak",
            access_key_secret="sk",
            sign_name="",
            template_code="",
            client=FakeClient(),
        )
    assert "SMS_SIGN_NAME" in exc.value.message


def test_sdk_4xx_exception_is_not_retryable():
    """SDK 对 4xx 直接抛异常，不能当成网络抖动去重试（曾把 MissingTemplateParam 标成可重试）。"""

    class TeaError(Exception):
        def __init__(self):
            super().__init__("MissingTemplateParam")
            self.code = "MissingTemplateParam"
            self.status_code = 400
            self.message = "TemplateParam is mandatory for this action."

    provider = make_provider(FakeClient(error=TeaError()))

    with pytest.raises(SmsError) as exc:
        provider.send_verify_code("13800138000")

    assert exc.value.retryable is False
    assert "MissingTemplateParam" in exc.value.message


def test_sdk_5xx_exception_is_retryable():
    class TeaError(Exception):
        def __init__(self):
            super().__init__("InternalError")
            self.code = "InternalError"
            self.status_code = 503
            self.message = "service busy"

    provider = make_provider(FakeClient(error=TeaError()))

    with pytest.raises(SmsError) as exc:
        provider.send_verify_code("13800138000")

    assert exc.value.retryable is True


def test_mock_provider_supports_both_channels():
    provider = MockSmsProvider()
    assert provider.supports_notice is True

    sent = provider.send_verify_code("13800138000")
    assert sent.debug_code == MOCK_VERIFY_CODE
    assert provider.check_verify_code("13800138000", MOCK_VERIFY_CODE) is True
    assert provider.check_verify_code("13800138000", "000000") is False
