"""LangGraph 状态图：supervisor → 专家 → 确认 → 工具 → 专家。

图结构本身就是安全边界：**只有 `approval` 能连到 `tools`**，所以任何写工具
都不可能绕过确认。靠提示词要求模型"先确认"是不可靠的，靠边就可靠。
"""

from __future__ import annotations

import json
import logging
from datetime import date

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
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


def _call_signature(call: dict) -> tuple[str, str]:
    """工具名 + 参数（JSON 规范化）作为"同一次调用"的指纹。"""
    args = call.get("args") or {}
    return (
        str(call.get("name") or ""),
        json.dumps(args, sort_keys=True, ensure_ascii=False, default=str),
    )


def repeated_call_in_last_message(messages) -> bool:  # noqa: ANN001 - langchain 消息
    """最后一条 AI 消息是否让图"原地打转"。

    判据（命中任意一条就强制收尾）：
    1. 同一条消息里出现两次完全相同（同名同参数）的调用；
    2. 本轮（最近一条用户消息之后）已经出现过同名同参数的调用；
    3. 同一个工具连续三轮都在调（参数在变的"换着花样查"）。

    关键：**同一条消息里并发查多个不同日期不算重复**。模型经常一口气
    调 3 个 `list_lessons`（今天/明天/后天），按调用次数算会误杀这种
    合法批量查询，让"这周还有几节课"直接答不出来。
    """
    if not messages:
        return False
    last = messages[-1]
    calls = getattr(last, "tool_calls", None) or []
    if not calls:
        return False

    # 只统计"本轮"：上一轮被取消/失败的调用不应阻止这一轮重新执行。
    turn_start = 0
    for index in range(len(messages) - 1, -1, -1):
        if isinstance(messages[index], HumanMessage):
            turn_start = index + 1
            break
    earlier = messages[turn_start:-1]

    earlier_signatures: set[tuple[str, str]] = set()
    rounds_by_name: dict[str, int] = {}
    for message in earlier:
        message_calls = getattr(message, "tool_calls", None) or []
        names = set()
        for call in message_calls:
            earlier_signatures.add(_call_signature(call))
            names.add(str(call.get("name") or ""))
        for name in names:
            rounds_by_name[name] = rounds_by_name.get(name, 0) + 1

    local_signatures: set[tuple[str, str]] = set()
    local_names: set[str] = set()
    for call in calls:
        signature = _call_signature(call)
        if signature in local_signatures:
            return True  # 同一条消息里重复了同一个调用
        local_signatures.add(signature)
        if signature in earlier_signatures:
            return True  # 本轮已经调过一模一样的
        local_names.add(str(call.get("name") or ""))

    # 第 3 轮再调同一个工具才收尾；第 2 轮允许（模型可能需要补充参数）。
    return any(rounds_by_name.get(name, 0) >= 2 for name in local_names)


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

    def no_repeat(state: AgentState) -> dict:
        """同一工具同参数第二次出现：禁止再调工具，让模型基于已有结果收尾。

        为什么是节点而不是提示词：模型在"再查一次也许就对了"的循环里出不来，
        提示词拦不住；把它从图结构上掐断才可靠。
        """
        messages = state["messages"]
        calls = getattr(messages[-1], "tool_calls", None) or []
        # 必须给每个 tool_call 补一条 ToolMessage，否则历史里留下"悬空的
        # assistant.tool_calls"，下一轮模型调用会被 OpenAI 兼容接口判为 400。
        closing = [
            ToolMessage(content="（该调用与之前的重复，已跳过执行）", tool_call_id=call["id"])
            for call in calls
        ]
        note = HumanMessage(
            "刚才那次工具调用与之前重复（同名同参数，或同一工具反复调用），我已跳过。"
            "请不要再调用任何工具，直接用已有结果回答教练；如果信息不足，说明还缺什么。"
        )
        reply = llm.invoke([*messages, *closing, note])
        logger.info("检测到重复工具调用，强制收尾")
        return {"messages": [*closing, reply], "approved": False}

    def after_specialist(state: AgentState) -> str:
        return "no_repeat" if repeated_call_in_last_message(state["messages"]) else "approval"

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
        builder.add_conditional_edges(
            f"{route}_agent",
            after_specialist,
            {"no_repeat": "no_repeat", "approval": "approval"},
        )
    builder.add_node("approval", approval)
    builder.add_node("no_repeat", no_repeat)
    builder.add_edge("no_repeat", END)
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
