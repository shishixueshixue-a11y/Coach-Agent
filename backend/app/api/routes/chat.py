"""对话接口：一轮对话 → 要么直接回复，要么返回"待确认卡片"。

为什么确认状态放在图里而不是前端：写操作可能是异步的（排课 30 秒），
刷新页面、换设备、服务重启都要能续上。这套状态存在 checkpointer 里。
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from sqlalchemy.orm import Session

from app.agent.checkpoint import get_checkpointer
from app.agent.graph import build_graph
from app.api.deps import get_current_coach_id, get_db
from app.schemas.agent import ChatIn, ChatOut, ResumeIn, ToolCallOut
from app.services.errors import ValidationError

router = APIRouter(prefix="/chat", tags=["chat"])

# 每个教练一张编译好的图（图里缓存了工具与节点）；checkpointer 共享
_GRAPHS: dict[int, Any] = {}


def _graph_for(coach_id: int):  # noqa: ANN202
    graph = _GRAPHS.get(coach_id)
    if graph is None:
        graph = build_graph(coach_id, checkpointer=get_checkpointer())
        _GRAPHS[coach_id] = graph
    return graph


def _to_reply(state: dict, thread_id: str) -> ChatOut:
    interrupts = state.get("__interrupt__") or []
    if interrupts:
        first = interrupts[0]
        payload = getattr(first, "value", None) or {}
        return ChatOut(
            thread_id=thread_id,
            status="confirm_required",
            interrupt=payload if isinstance(payload, dict) else {"raw": str(payload)},
        )

    last = state["messages"][-1]
    calls = [
        ToolCallOut(name=call["name"], arguments=call.get("args", {}))
        for call in (getattr(last, "tool_calls", None) or [])
    ]
    content = last.content if isinstance(last.content, str) else ""
    return ChatOut(thread_id=thread_id, status="replied", reply=content, tool_calls=calls)


@router.post("", response_model=ChatOut)
def chat(
    payload: ChatIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> ChatOut:
    thread_id = payload.thread_id or f"{coach_id}:{uuid4().hex[:12]}"
    graph = _graph_for(coach_id)
    config = {"configurable": {"thread_id": thread_id}}

    try:
        state = graph.invoke(
            {"messages": [HumanMessage(payload.message)], "coach_id": coach_id},
            config,
        )
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(f"对话处理失败：{exc}") from exc

    return _to_reply(state, thread_id)


@router.post("/resume", response_model=ChatOut)
def resume(
    payload: ResumeIn,
    db: Session = Depends(get_db),
    coach_id: int = Depends(get_current_coach_id),
) -> ChatOut:
    graph = _graph_for(coach_id)
    config = {"configurable": {"thread_id": payload.thread_id}}

    try:
        state = graph.invoke(Command(resume=payload.decision), config)
    except Exception as exc:  # noqa: BLE001
        raise ValidationError(f"恢复对话失败：{exc}") from exc

    return _to_reply(state, payload.thread_id)
