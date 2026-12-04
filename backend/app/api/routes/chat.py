"""对话接口：把"一轮对话"落到数据库，并支持几天后接着聊。

上下文重建逻辑（关键）：
- 正常情况下，LangGraph 的 checkpointer 里有这个 thread 的状态，只传新消息；
- 进程重启 / 内存检查点丢失时，用 `chat_messages` 里最近 20 条把上下文塞回去，
  所以"隔几天再打开"依然能听懂"那节课""他"。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.checkpoint import get_checkpointer
from app.agent.graph import build_graph
from app.api.deps import get_current_coach_id, get_db
from app.models import Conversation
from app.schemas.agent import ChatIn, ChatOut, ResumeIn, ToolCallOut
from app.services import conversation_service
from app.services.conversation_service import create_conversation, get_conversation
from app.services.errors import NotFoundError, ValidationError

router = APIRouter(prefix="/chat", tags=["chat"])

# 每个教练一张编译好的图（节点与工具缓存）；checkpointer 共享
_GRAPHS: dict[int, Any] = {}


def _graph_for(coach_id: int):  # noqa: ANN202
    graph = _GRAPHS.get(coach_id)
    if graph is None:
        graph = build_graph(coach_id, checkpointer=get_checkpointer())
        _GRAPHS[coach_id] = graph
    return graph


def _resolve_conversation(db: Session, coach_id: int, payload: ChatIn) -> Conversation:
    if payload.conversation_id:
        return get_conversation(db, coach_id, payload.conversation_id)
    if payload.thread_id:
        existing = db.execute(
            select(Conversation).where(Conversation.thread_id == payload.thread_id)
        ).scalar_one_or_none()
        if existing is not None:
            # thread_id 全局唯一：命中别人的会话时不能拿同一个 id 再建一条
            # （会撞唯一约束变 500，更糟的是可能读到别人的检查点状态）。
            if existing.coach_id != coach_id:
                raise NotFoundError("找不到对应的对话")
            return existing
        return create_conversation(db, coach_id, thread_id=payload.thread_id)
    return create_conversation(db, coach_id)


def _seed_messages(history: list[tuple[str, str]]) -> list:
    seeded: list = []
    for role, content in history:
        seeded.append(
            HumanMessage(content=content) if role == "user" else AIMessage(content=content)
        )
    return seeded


def _prior_messages(graph, config: dict) -> list:
    try:
        snapshot = graph.get_state(config)
    except Exception:  # noqa: BLE001 - 没有检查点时按空处理
        return []
    values = getattr(snapshot, "values", None) or {}
    return list(values.get("messages") or [])


def _extract(state: dict) -> tuple[str, str | None, list[dict], dict | None]:
    interrupts = state.get("__interrupt__") or []
    if interrupts:
        payload = getattr(interrupts[0], "value", None) or {}
        return "confirm_required", None, [], payload if isinstance(payload, dict) else {}

    last = state["messages"][-1]
    calls = [
        {"name": call["name"], "arguments": call.get("args", {})}
        for call in (getattr(last, "tool_calls", None) or [])
    ]
    content = last.content if isinstance(last.content, str) else ""
    return "replied", content, calls, None


def _to_out(
    conversation: Conversation, status: str, reply: str | None, calls: list, interrupt: dict | None
) -> ChatOut:
    return ChatOut(
        conversation_id=conversation.id,
        thread_id=conversation.thread_id,
        status=status,
        reply=reply,
        tool_calls=[ToolCallOut(**item) for item in calls],
        interrupt=interrupt,
        conversation_created_at=conversation.created_at,
        last_message_at=conversation.last_message_at,
    )


@router.post("", response_model=ChatOut)
def chat(
    payload: ChatIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> ChatOut:
    conversation = _resolve_conversation(db, coach_id, payload)

    # 先取历史（不含这一条），用于检查点丢失时重建上下文
    history = conversation_service.history_for_seed(db, conversation)
    conversation_service.append_message(db, conversation, "user", payload.message)
    db.flush()

    graph = _graph_for(coach_id)
    config = {"configurable": {"thread_id": conversation.thread_id}}

    prior = _prior_messages(graph, config)
    new_message = HumanMessage(content=payload.message)
    input_messages = [new_message] if prior else [*_seed_messages(history), new_message]

    try:
        state = graph.invoke({"messages": input_messages, "coach_id": coach_id}, config)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ValidationError(f"对话处理失败：{exc}") from exc

    status, reply, calls, interrupt = _extract(state)

    if status == "confirm_required":
        summary = "、".join(item.get("tool", "") for item in (interrupt or {}).get("summary", []))
        stored = f"（等待确认：{summary or '写操作'}）"
    else:
        stored = reply or ""

    conversation_service.append_message(
        db, conversation, "assistant", stored, tool_calls=calls or None
    )
    db.commit()
    db.refresh(conversation)

    return _to_out(conversation, status, reply, calls, interrupt)


@router.post("/resume", response_model=ChatOut)
def resume(
    payload: ResumeIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> ChatOut:
    if payload.conversation_id:
        conversation = get_conversation(db, coach_id, payload.conversation_id)
    elif payload.thread_id:
        conversation = db.execute(
            select(Conversation).where(Conversation.thread_id == payload.thread_id)
        ).scalar_one_or_none()
        if conversation is None or conversation.coach_id != coach_id:
            raise NotFoundError("找不到对应的对话")
    else:
        raise ValidationError("需要 conversation_id 或 thread_id")

    graph = _graph_for(coach_id)
    config = {"configurable": {"thread_id": conversation.thread_id}}

    try:
        state = graph.invoke(Command(resume=payload.decision), config)
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        raise ValidationError(f"恢复对话失败：{exc}") from exc

    status, reply, calls, interrupt = _extract(state)
    stored = reply or ("（已取消）" if payload.decision != "yes" else "（已执行）")
    conversation_service.append_message(
        db, conversation, "assistant", stored, tool_calls=calls or None
    )
    db.commit()
    db.refresh(conversation)

    return _to_out(conversation, status, reply, calls, interrupt)
