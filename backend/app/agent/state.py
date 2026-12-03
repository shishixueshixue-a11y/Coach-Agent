"""Agent 状态。"""

from __future__ import annotations

from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list, add_messages]
    coach_id: int
    route: str  # supervisor 判定：student / lesson / schedule / chitchat
    approved: bool  # approval 的结论：True=执行，False=取消
