"""对话接口的请求/响应模型。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = Field(default=None, description="继续某个历史对话")
    thread_id: str | None = Field(default=None, description="兼容旧调用方")


class ToolCallOut(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


class ChatOut(BaseModel):
    conversation_id: int
    thread_id: str
    status: str  # replied | confirm_required
    reply: str | None = None
    tool_calls: list[ToolCallOut] = Field(default_factory=list)
    interrupt: dict | None = None
    conversation_created_at: datetime
    last_message_at: datetime


class ResumeIn(BaseModel):
    decision: str = Field(description="yes 执行 / no 取消")
    conversation_id: int | None = None
    thread_id: str | None = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    thread_id: str
    message_count: int
    created_at: datetime
    last_message_at: datetime


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    tool_calls: list | None = None
    created_at: datetime


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut] = Field(default_factory=list)
