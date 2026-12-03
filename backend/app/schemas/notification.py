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
    sent_at: datetime | None
    confirmed_at: datetime | None
