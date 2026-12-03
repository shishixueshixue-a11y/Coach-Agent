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
