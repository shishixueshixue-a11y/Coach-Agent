"""对话与消息：让"历史对话"能持久化、可回看、可续聊。

为什么不只依赖 LangGraph 的 checkpointer：
- checkpointer 存的是图状态，结构随框架版本变化，不适合直接展示；
- 列表页需要"标题 + 最后一条 + 时间"这类查询，用关系表最直接；
- 进程重启后内存检查点会丢，靠这里的消息回溯可以重建上下文。

两者分工：`conversations.thread_id` 关联图状态，`chat_messages` 负责展示与回溯。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class Conversation(TimestampMixin, Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    coach_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("coaches.id", ondelete="CASCADE"), nullable=False
    )

    # 与 LangGraph 的 thread_id 一一对应：coach_id:uuid
    thread_id: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(80), nullable=False, default="新对话")

    # 列表按"最后活动时间"倒序；消息数用于展示
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    message_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )

    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan", order_by="ChatMessage.id"
    )

    __table_args__ = (Index("ix_conversations_coach_last", "coach_id", "last_message_at"),)


class ChatMessage(TimestampMixin, Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )

    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user / assistant
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # 工具调用摘要（展示"调用了 create_lesson"这类信息），不存模型原始响应
    tool_calls: Mapped[list | None] = mapped_column(JSONB)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")

    __table_args__ = (Index("ix_chat_messages_conversation", "conversation_id", "id"),)
