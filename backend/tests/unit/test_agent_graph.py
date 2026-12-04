"""Agent 图的行为测试：用假模型，不联网、不烧 token。

重点验证"写操作必须确认"这条安全边界：
- 未经确认，工具不得执行；
- 教练回 no，什么都不能落库；
- 只读工具不打断对话。
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agent.graph import build_graph
from app.models import Student
from tests.helpers import shared_session_factory

PHONE = "13911112233"


class FakeLLM:
    """按脚本依次返回预设消息。supervisor 与专家共用同一个实例。"""

    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.bound_tools: list[str] = []

    def bind_tools(self, tools):  # noqa: ANN001
        self.bound_tools = [tool.name for tool in tools]
        return self

    def invoke(self, _messages):  # noqa: ANN001
        if not self.responses:
            raise AssertionError("假模型的消息脚本用完了，说明图多走了一步")
        return self.responses.pop(0)


def tool_call(name: str, args: dict, call_id: str = "call_1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


def make_graph(db, coach_id: int, responses: list[Any]):  # noqa: ANN001
    llm = FakeLLM(responses)
    graph = build_graph(
        coach_id,
        llm=llm,
        checkpointer=MemorySaver(),
        session_factory=shared_session_factory(db),
    )
    return graph, llm


def student_count(db) -> int:  # noqa: ANN001
    return db.query(Student).filter(Student.phone == PHONE).count()


def test_write_tool_is_blocked_until_confirmed(coach, db) -> None:
    graph, _llm = make_graph(
        db,
        coach.id,
        [
            AIMessage(content="student"),
            tool_call(
                "create_student",
                {"name": "图测试", "phone": PHONE, "address": "北京市朝阳区望京SOHO"},
            ),
        ],
    )
    config = {"configurable": {"thread_id": "t-reject"}}

    state = graph.invoke(
        {"messages": [HumanMessage("帮我给图测试建档")], "coach_id": coach.id}, config
    )

    assert "__interrupt__" in state, "写操作必须先弹确认"
    assert student_count(db) == 0, "确认之前绝不能落库"

    graph.invoke(Command(resume="no"), config)
    assert student_count(db) == 0, "教练取消后依然不能落库"


def test_write_tool_executes_after_confirmation(coach, db) -> None:
    graph, _llm = make_graph(
        db,
        coach.id,
        [
            AIMessage(content="student"),
            tool_call(
                "create_student",
                {"name": "图测试", "phone": PHONE, "address": "北京市朝阳区望京SOHO"},
            ),
            AIMessage(content="已为「图测试」建档。"),
        ],
    )
    config = {"configurable": {"thread_id": "t-confirm"}}

    graph.invoke({"messages": [HumanMessage("帮我给图测试建档")], "coach_id": coach.id}, config)
    assert student_count(db) == 0

    state = graph.invoke(Command(resume="yes"), config)

    assert student_count(db) == 1, "确认后应当落库"
    assert state["messages"][-1].content == "已为「图测试」建档。"


def test_read_only_tool_does_not_interrupt(coach, db) -> None:
    graph, _llm = make_graph(
        db,
        coach.id,
        [
            AIMessage(content="lesson"),
            tool_call("list_lessons", {}),
            AIMessage(content="明天没有课。"),
        ],
    )
    config = {"configurable": {"thread_id": "t-read"}}

    state = graph.invoke(
        {"messages": [HumanMessage("我明天有几节课")], "coach_id": coach.id}, config
    )

    assert "__interrupt__" not in state, "只读查询不该打断教练"
    assert state["messages"][-1].content == "明天没有课。"


def test_chitchat_ends_without_tools(coach, db) -> None:
    graph, llm = make_graph(
        db,
        coach.id,
        [
            AIMessage(content="chitchat"),  # supervisor 的路由结果
            AIMessage(content="你好，我可以帮你建档、排课。"),  # 闲聊回复
        ],
    )
    config = {"configurable": {"thread_id": "t-chat"}}

    state = graph.invoke({"messages": [HumanMessage("你好")], "coach_id": coach.id}, config)

    assert "__interrupt__" not in state
    assert "建档" in state["messages"][-1].content
    assert llm.bound_tools == [], "闲聊不该绑定工具"


# ---------------- 重复调用检测 ----------------

from app.agent.graph import repeated_call_in_last_message  # noqa: E402


def test_repeated_call_detected_when_same_args() -> None:
    history = [tool_call("list_lessons", {"day": "2026-12-07"}, "c1")]
    last = tool_call("list_lessons", {"day": "2026-12-07"}, "c2")
    assert repeated_call_in_last_message([*history, last]) is True


def test_repeated_call_allows_same_tool_with_different_args() -> None:
    history = [tool_call("list_lessons", {"day": "2026-12-07"}, "c1")]
    last = tool_call("list_lessons", {"day": "2026-12-08"}, "c2")
    assert repeated_call_in_last_message([*history, last]) is False


def test_repeated_call_ignores_plain_messages() -> None:
    assert repeated_call_in_last_message([AIMessage(content="好的")]) is False


def test_graph_wraps_up_instead_of_calling_tool_twice(coach, db) -> None:
    graph, _llm = make_graph(
        db,
        coach.id,
        [
            AIMessage(content="lesson"),
            tool_call("list_lessons", {}, "c1"),
            tool_call("list_lessons", {}, "c2"),
            AIMessage(content="这周的课已经查过了，结果见上。"),
        ],
    )
    state = graph.invoke(
        {"messages": [HumanMessage("这周有啥课")], "coach_id": coach.id},
        config={"configurable": {"thread_id": "dup-1"}},
    )
    assert state["messages"][-1].content == "这周的课已经查过了，结果见上。"
    # 第二次调用没执行，只补了一条"已跳过"的 ToolMessage 把历史闭合
    tool_messages = [m for m in state["messages"] if getattr(m, "type", "") == "tool"]
    skipped = [m for m in tool_messages if "已跳过" in str(m.content)]
    assert len(skipped) == 1
    assert len(tool_messages) == 2


def test_three_calls_to_same_tool_also_wraps_up() -> None:
    history = [
        tool_call("list_lessons", {"day": "2026-12-07"}, "c1"),
        tool_call("list_lessons", {"day": "2026-12-08"}, "c2"),
    ]
    last = tool_call("list_lessons", {"day": "2026-12-09"}, "c3")
    assert repeated_call_in_last_message([*history, last]) is True


def test_three_parallel_calls_in_one_message_are_allowed() -> None:
    """一次查三天是合法批量查询，不是原地打转。"""
    last = AIMessage(
        content="",
        tool_calls=[
            {"name": "list_lessons", "args": {"day": "2026-12-07"}, "id": "a"},
            {"name": "list_lessons", "args": {"day": "2026-12-08"}, "id": "b"},
            {"name": "list_lessons", "args": {"day": "2026-12-09"}, "id": "c"},
        ],
    )
    assert repeated_call_in_last_message([HumanMessage("这周有啥课"), last]) is False


def test_same_tool_in_three_successive_rounds_wraps_up() -> None:
    """连续三轮都在查同一个工具（参数不同）才算打转。"""
    rounds = [
        tool_call("list_lessons", {"day": "2026-12-07"}, "c1"),
        tool_call("list_lessons", {"day": "2026-12-08"}, "c2"),
        tool_call("list_lessons", {"day": "2026-12-09"}, "c3"),
    ]
    assert repeated_call_in_last_message([HumanMessage("再查查"), *rounds]) is True


def test_cancelled_call_in_previous_turn_can_be_retried() -> None:
    """上一轮被取消的同参调用，这一轮说"还是执行吧"不能被误杀。"""
    previous_turn = tool_call("cancel_lesson", {"lesson_id": 3}, "c1")
    current_turn = tool_call("cancel_lesson", {"lesson_id": 3}, "c2")
    assert (
        repeated_call_in_last_message(
            [HumanMessage("取消第 3 节课"), previous_turn, HumanMessage("还是取消吧"), current_turn]
        )
        is False
    )
