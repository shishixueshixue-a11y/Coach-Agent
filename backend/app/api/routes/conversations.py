"""对话历史接口：列表、详情、删除。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_coach_id, get_db
from app.schemas.agent import ConversationDetailOut, ConversationOut, MessageOut
from app.services import conversation_service as service

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> list[ConversationOut]:
    rows = service.list_conversations(db, coach_id, limit=limit)
    return [ConversationOut.model_validate(item) for item in rows]


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> ConversationDetailOut:
    conversation = service.get_conversation(db, coach_id, conversation_id)
    messages = [
        MessageOut(
            id=item.id,
            role=item.role,
            content=item.content,
            tool_calls=item.tool_calls,
            created_at=item.created_at,
        )
        for item in service.messages_of(db, conversation)
    ]
    return ConversationDetailOut(
        id=conversation.id,
        title=conversation.title,
        thread_id=conversation.thread_id,
        message_count=conversation.message_count,
        created_at=conversation.created_at,
        last_message_at=conversation.last_message_at,
        messages=messages,
    )


@router.delete("/{conversation_id}")
def delete_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> dict:
    service.delete_conversation(db, coach_id, conversation_id)
    db.commit()
    return {"deleted": True, "conversation_id": conversation_id}
