"""对话接口的请求/响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = Field(default=None, description="不传则新建一个会话")


class ToolCallOut(BaseModel):
    name: str
    arguments: dict = Field(default_factory=dict)


class ChatOut(BaseModel):
    thread_id: str
    status: str  # replied | confirm_required
    reply: str | None = None
    tool_calls: list[ToolCallOut] = Field(default_factory=list)
    interrupt: dict | None = None


class ResumeIn(BaseModel):
    thread_id: str
    decision: str = Field(description="yes 执行 / no 取消")
