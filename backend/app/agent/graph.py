"""LangGraph 状态图：supervisor → 专家 → 确认 → 工具 → 专家。

图结构本身就是安全边界：**只有 `approval` 能连到 `tools`**，所以任何写工具
都不可能绕过确认。靠提示词要求模型"先确认"是不可靠的，靠边就可靠。
"""

from __future__ import annotations

import logging
from datetime import date

from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.types import interrupt

from app.agent.llm import build_llm
from app.agent.prompts import (
    CHITCHAT_PROMPT,
    LESSON_PROMPT,
    SCHEDULE_PROMPT,
    STUDENT_PROMPT,
    SUPERVISOR_PROMPT,
)
from app.agent.state import AgentState
from app.agent.tools import WRITE_TOOLS, build_tools, tool_by_name

logger = logging.getLogger(__name__)

ROUTES = ("student", "lesson", "schedule")
_WEEKDAYS = "一二三四五六日"


def _today_note() -> str:
    """把"今天"告诉模型。

    没有它，教练说"明天有几节课"模型只能反问今天是几号 —— 实测确实会这样。
    日期放在提示词里而不是让模型猜，是最省事也最稳的做法。
    """
    today = date.today()
    return f"\n\n今天是 {today.isoformat()}（周{_WEEKDAYS[today.weekday()]}）。"


def _route_of(text: str) -> str:
    lowered = (text or "").strip().lower()
    for route in ROUTES:
        if route in lowered:
            return route
    return "chitchat"


def build_graph(coach_id: int, *, llm=None, checkpointer=None, session_factory=None):  # noqa: ANN001
    llm = llm or build_llm()
    checkpointer = checkpointer or MemorySaver()

    tools = build_tools(coach_id, session_factory)
    index = tool_by_name(tools)
    tool_node = ToolNode(tools)

    subsets = {
        "student": ["search_students", "create_student", "change_student_status"],
        "lesson": [
            "search_students",
            "list_lessons",
            "create_lesson",
            "reschedule_lesson",
            "cancel_lesson",
        ],
        "schedule": ["search_students", "list_lessons", "solve_schedule"],
    }
    prompts = {"student": STUDENT_PROMPT, "lesson": LESSON_PROMPT, "schedule": SCHEDULE_PROMPT}

    def supervisor(state: AgentState) -> dict:
        recent = state["messages"][-6:]
        response = llm.invoke([SystemMessage(SUPERVISOR_PROMPT), *recent])
        route = _route_of(response.content) if isinstance(response.content, str) else "chitchat"

        if route == "chitchat":
            reply = llm.invoke([SystemMessage(CHITCHAT_PROMPT + _today_note()), *recent])
            return {"route": "chitchat", "messages": [reply]}
        return {"route": route}

    def make_specialist(route: str):
        subset = [index[name] for name in subsets[route]]

        def node(state: AgentState) -> dict:
            # 延迟绑定工具：闲聊路径根本不该碰工具，也就不该 bind
            bound = llm.bind_tools(subset)
            system = SystemMessage(prompts[route] + _today_note())
            response = bound.invoke([system, *state["messages"]])
            return {"messages": [response]}

        return node

    def approval(state: AgentState) -> dict:
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", None) or []
        if not calls:
            return {"approved": False}

        write_calls = [call for call in calls if call.get("name") in WRITE_TOOLS]
        if not write_calls:
            return {"approved": True}

        summary = [
            {"tool": call["name"], "arguments": call.get("args", {})} for call in write_calls
        ]
        decision = interrupt(
            {
                "type": "confirm_required",
                "summary": summary,
                "hint": "回复 yes 执行，回复 no 取消",
            }
        )

        if str(decision).strip().lower() in {"yes", "y", "ok", "true", "1", "确认", "好"}:
            return {"approved": True}

        cancelled = [
            ToolMessage(content="教练取消了该操作，未执行。", tool_call_id=call["id"])
            for call in calls
        ]
        return {"approved": False, "messages": cancelled}

    def after_supervisor(state: AgentState) -> str:
        route = state.get("route", "chitchat")
        return f"{route}_agent" if route in ROUTES else "end"

    def after_approval(state: AgentState) -> str:
        last = state["messages"][-1]
        has_calls = bool(getattr(last, "tool_calls", None))
        return "tools" if has_calls and state.get("approved") else "end"

    def after_tools(state: AgentState) -> str:
        return f"{state.get('route', 'lesson')}_agent"

    builder = StateGraph(AgentState)
    builder.add_node("supervisor", supervisor)
    for route in ROUTES:
        builder.add_node(f"{route}_agent", make_specialist(route))
        builder.add_edge(f"{route}_agent", "approval")
    builder.add_node("approval", approval)
    builder.add_node("tools", tool_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        after_supervisor,
        {**{f"{route}_agent": f"{route}_agent" for route in ROUTES}, "end": END},
    )
    builder.add_conditional_edges("approval", after_approval, {"tools": "tools", "end": END})
    builder.add_conditional_edges(
        "tools",
        after_tools,
        {f"{route}_agent": f"{route}_agent" for route in ROUTES},
    )

    return builder.compile(checkpointer=checkpointer)


__all__ = ["ROUTES", "build_graph"]
