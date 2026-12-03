"""通知的请求/响应模型。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class MockReceiptIn(BaseModel):
    lesson_id: int


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lesson_id: int
    channel: str
    template: str | None
    content: str
    status: str
    retry_count: int
    phone: str | None = None
    # 验证码通道会带 {"verify": true, "out_id": ...}；前端据此提示"学员需输验证码"
    payload: dict | None = None
    # 学员确认页的完整地址（教练可直接复制转发）
    confirm_url: str | None = None
    sent_at: datetime | None
    confirmed_at: datetime | None
