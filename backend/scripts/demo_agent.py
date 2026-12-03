"""多轮对话 Demo（走真实 DeepSeek）。

用法：
    python -m scripts.demo_agent                         # 进入交互式对话
    python -m scripts.demo_agent -m "帮我查一下李明"      # 单轮
    python -m scripts.demo_agent --thread demo-1         # 指定会话（可续上确认）

写操作会先弹"确认卡片"：输入 yes 执行、no 取消。
"""

from __future__ import annotations

import argparse

from langchain_core.messages import HumanMessage
from langgraph.types import Command

from app.agent.checkpoint import get_checkpointer
from app.agent.graph import build_graph
from app.db.session import SessionLocal
from app.models import Coach


def make_graph(coach_id: int):  # noqa: ANN201
    return build_graph(coach_id, checkpointer=get_checkpointer())


def render(state: dict) -> None:  # noqa: ANN001
    interrupts = state.get("__interrupt__") or []
    if interrupts:
        payload = getattr(interrupts[0], "value", None) or {}
        print("\n[需要确认]")
        for item in payload.get("summary", []):
            print(f"  - 将执行 {item['tool']}，参数 {item['arguments']}")
        print("  回复 yes 执行，no 取消")
        return

    last = state["messages"][-1]
    calls = getattr(last, "tool_calls", None) or []
    if calls:
        print(f"\n[调用工具] {[c['name'] for c in calls]}")
    if isinstance(last.content, str) and last.content.strip():
        print(f"\n助手：{last.content}")


def run_once(graph, config: dict, message: str) -> dict:  # noqa: ANN001
    state = graph.invoke(
        {"messages": [HumanMessage(message)], "coach_id": config["coach_id"]}, config
    )
    render(state)
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description="Agent 对话 Demo")
    parser.add_argument("-m", "--message", default=None, help="单轮消息；不传则进入交互模式")
    parser.add_argument("--thread", default=None, help="会话 id，默认 demo")
    args = parser.parse_args()

    with SessionLocal() as db:
        coach = db.query(Coach).order_by(Coach.id).first()
        if coach is None:
            raise SystemExit("库里没有教练，先跑 python -m scripts.seed")
        coach_id = coach.id

    graph = make_graph(coach_id)
    config = {
        "configurable": {"thread_id": args.thread or f"demo:{coach_id}"},
        "coach_id": coach_id,
    }

    if args.message:
        state = graph.invoke(
            {"messages": [HumanMessage(args.message)], "coach_id": coach_id}, config
        )
        render(state)
        if state.get("__interrupt__"):
            decision = input("确认？(yes/no) ").strip() or "no"
            state = graph.invoke(Command(resume=decision), config)
            render(state)
        return 0

    print(f"陪练教练助手（thread={config['configurable']['thread_id']}）。输入 exit 退出。")
    while True:
        try:
            message = input("\n教练：").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if message.lower() in {"exit", "quit", "q"}:
            return 0
        if not message:
            continue

        state = graph.invoke({"messages": [HumanMessage(message)], "coach_id": coach_id}, config)
        render(state)

        while state.get("__interrupt__"):
            decision = input("确认？(yes/no) ").strip() or "no"
            state = graph.invoke(Command(resume=decision), config)
            render(state)


if __name__ == "__main__":
    raise SystemExit(main())
