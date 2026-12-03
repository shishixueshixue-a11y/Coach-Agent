"""Mock 短信：打印到控制台，返回假 message_id。

P0 阶段用它跑通闭环；"发出去"这件事在演示时靠控制台输出 + notifications 表双重佐证。
它也实现了验证码接口，方便在没有阿里云账号时把"验证码确认"整条链路跑通。
"""

from __future__ import annotations

import logging
import uuid

from app.providers.sms.base import SendResult, VerifySendResult

logger = logging.getLogger(__name__)

# Mock 通道的固定验证码：前端提示、测试断言都用它
MOCK_VERIFY_CODE = "123456"


class MockSmsProvider:
    name = "mock"
    supports_notice = True

    def send(self, phone: str, content: str) -> SendResult:
        message_id = f"mock-{uuid.uuid4().hex[:12]}"
        # 演示时这一段就是"学员收到的短信"，务必真实打印，别只写日志文件
        print(f"\n[Mock短信] → {phone}\n  {content}\n  (message_id={message_id})")
        logger.info("发送 Mock 短信 phone=%s msg_id=%s", phone, message_id)
        return SendResult(message_id=message_id, ok=True)

    def send_verify_code(self, phone: str) -> VerifySendResult:
        message_id = f"mock-{uuid.uuid4().hex[:12]}"
        print(
            f"\n[Mock短信] → {phone}\n  【验证码】{MOCK_VERIFY_CODE}（5 分钟内有效）\n"
            f"  (message_id={message_id})"
        )
        return VerifySendResult(
            message_id=message_id,
            out_id=f"mock-out-{uuid.uuid4().hex[:8]}",
            debug_code=MOCK_VERIFY_CODE,
        )

    def check_verify_code(self, phone: str, code: str, out_id: str | None = None) -> bool:
        return (code or "").strip() == MOCK_VERIFY_CODE
