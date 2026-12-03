"""Mock 短信：打印到控制台，返回假 message_id。

P0 阶段用它跑通闭环；"发出去"这件事在演示时靠控制台输出 + notifications 表双重佐证。
"""

from __future__ import annotations

import logging
import uuid

from app.providers.sms.base import SendResult

logger = logging.getLogger(__name__)


class MockSmsProvider:
    name = "mock"

    def send(self, phone: str, content: str) -> SendResult:
        message_id = f"mock-{uuid.uuid4().hex[:12]}"
        # 演示时这一段就是"学员收到的短信"，务必真实打印，别只写日志文件
        print(f"\n[Mock短信] → {phone}\n  {content}\n  (message_id={message_id})")
        logger.info("发送 Mock 短信 phone=%s msg_id=%s", phone, message_id)
        return SendResult(message_id=message_id, ok=True)
