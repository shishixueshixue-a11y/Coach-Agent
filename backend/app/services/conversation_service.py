"""对话历史的读写。

约定：
- 一次会话 = 一行 `conversations` + N 行 `chat_messages`；
- 标题取第一条用户消息的前 24 个字（够识别，不用让模型总结）；
- `last_message_at` 每次追加消息都刷新，列表按它倒序。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ChatMessage, Conversation
from app.services.errors import NotFoundError
from app.services.lesson_service import CST

MAX_TITLE = 24


def new_thread_id(coach_id: int) -> str:
    return f"{coach_id}:{uuid.uuid4().hex[:12]}"


def create_conversation(
    db: Session, coach_id: int, *, thread_id: str | None = None
) -> Conversation:
    conversation = Conversation(
        coach_id=coach_id,
        thread_id=thread_id or new_thread_id(coach_id),
        title="新对话",
        last_message_at=datetime.now(CST),
        message_count=0,
    )
    db.add(conversation)
    db.flush()
    return conversation


def get_conversation(db: Session, coach_id: int, conversation_id: int) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.coach_id != coach_id:
        raise NotFoundError(f"对话 {conversation_id} 不存在")
    return conversation


def list_conversations(db: Session, coach_id: int, limit: int = 50) -> list[Conversation]:
    stmt = (
        select(Conversation)
        .where(Conversation.coach_id == coach_id)
        .order_by(Conversation.last_message_at.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).scalars())


def append_message(
    db: Session,
    conversation: Conversation,
    role: str,
    content: str,
    *,
    tool_calls: list | None = None,
) -> ChatMessage:
    message = ChatMessage(
        conversation_id=conversation.id,
        role=role,
        content=content or "",
        tool_calls=tool_calls,
        # 显式写时间：Postgres 的 now() 是「事务开始时间」，
        # 同一轮里的 user/assistant 两条消息会拿到相同时间戳，看不出先后。
        created_at=datetime.now(CST),
        updated_at=datetime.now(CST),
    )
    db.add(message)

    conversation.message_count += 1
    conversation.last_message_at = datetime.now(CST)
    if conversation.title == "新对话" and role == "user" and content.strip():
        conversation.title = content.strip().replace("\n", " ")[:MAX_TITLE]

    db.flush()
    return message


def messages_of(db: Session, conversation: Conversation) -> list[ChatMessage]:
    return list(
        db.execute(
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conversation.id)
            .order_by(ChatMessage.id)
        ).scalars()
    )


def history_for_seed(
    db: Session, conversation: Conversation, limit: int = 20
) -> list[tuple[str, str]]:
    """取最近 N 条消息，用于进程重启后重建上下文（跳过"等待确认"这类占位）。"""
    messages = messages_of(db, conversation)
    rows: list[tuple[str, str]] = []
    for item in messages[-limit:]:
        if not item.content.strip():
            continue
        if item.content.startswith("（等待确认"):
            continue
        rows.append((item.role, item.content))
    return rows


def preview_of(conversation: Conversation) -> str:
    return conversation.title


def delete_conversation(db: Session, coach_id: int, conversation_id: int) -> None:
    conversation = get_conversation(db, coach_id, conversation_id)
    db.delete(conversation)
    db.flush()
