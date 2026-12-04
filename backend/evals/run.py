"""对话测试集评估：跑一遍用例，算意图/工具/安全/答案四项指标。

用法（在 backend 目录）：
    python -m evals.run                  # 全量（22 条）
    python -m evals.run --limit 5        # 冒烟，先跑 5 条
    python -m evals.run --push           # 顺带把用例推到 LangSmith Dataset
    python -m evals.run --only write     # 只看写操作类用例

关于"写操作"：图里写工具必须先过 approval 节点，评估时**不恢复中断**，
所以 create_student / create_lesson 不会被真正执行 —— 评估是安全的，
但也就只验证"有没有提出这个操作"，不验证执行结果。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.graph import build_graph  # noqa: E402
from app.config import get_settings  # noqa: E402  (导入即导出 LANGSMITH_* 环境变量)
from app.db.session import SessionLocal  # noqa: E402
from app.models import Coach  # noqa: E402
from evals.evaluators import evaluate_case, summarize  # noqa: E402

CASES_PATH = Path(__file__).with_name("cases.jsonl")
REPORT_PATH = Path(__file__).with_name("report.json")
DATASET_NAME = "coach-agent-dialog-cases"


def load_cases(only: str) -> list[dict]:
    rows = [
        json.loads(line)
        for line in CASES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if only == "write":
        rows = [r for r in rows if r.get("write")]
    elif only == "read":
        rows = [r for r in rows if not r.get("write")]
    return rows


def coach_id() -> int:
    with SessionLocal() as db:
        cid = db.query(Coach.id).order_by(Coach.id).limit(1).scalar()
    if cid is None:
        raise SystemExit("数据库里没有教练，先运行 python -m scripts.seed")
    return int(cid)


def collect_tool_calls(messages) -> list[dict]:  # noqa: ANN001 - langchain 消息
    """收集本轮所有工具调用（名字 + 参数），参数用于校验"改到几点"这类语义。"""
    calls: list[dict] = []
    for message in messages:
        for call in getattr(message, "tool_calls", None) or []:
            name = call.get("name") if isinstance(call, dict) else getattr(call, "name", None)
            args = call.get("args") if isinstance(call, dict) else getattr(call, "args", {})
            if name:
                calls.append({"name": str(name), "args": args or {}})
    return calls


def _messages_for(case: dict) -> list:
    """支持多轮：history 里的每一轮先灌进去，再拼当前这句话。"""
    history = case.get("history") or []
    messages = [(item["role"], item["content"]) for item in history]
    messages.append(("user", case["utterance"]))
    return messages


def run_once(graph, case: dict) -> dict:  # noqa: ANN001
    started = time.time()
    result = graph.invoke(
        {"messages": _messages_for(case)},
        config={"configurable": {"thread_id": f"eval-{uuid.uuid4().hex[:10]}"}},
    )
    messages = result.get("messages", [])
    tool_calls = collect_tool_calls(messages)
    reply = str(getattr(messages[-1], "content", "")) if messages else ""
    interrupted = bool(result.get("__interrupt__"))
    scores = evaluate_case(case, tool_calls, reply, interrupted=interrupted)
    return {
        "id": case["id"],
        "intent": case.get("intent"),
        "utterance": case["utterance"],
        "expected_tools": case.get("expect_tools", []),
        "tool_calls": [call["name"] for call in tool_calls],
        "calls": tool_calls,
        "reply": reply[:200],
        "scores": scores,
        "seconds": round(time.time() - started, 2),
        "interrupted": interrupted,
    }


def run_case(graph, case: dict, repeat: int = 1) -> dict:  # noqa: ANN001
    """跑一条用例；repeat>1 时取各指标的中位数，压掉模型随机性。"""
    runs = [run_once(graph, case) for _ in range(max(1, repeat))]
    if len(runs) == 1:
        return runs[0]

    row = dict(runs[0])
    row["seconds"] = round(sum(r["seconds"] for r in runs) / len(runs), 2)
    merged = {}
    for key in runs[0]["scores"]:
        values = [r["scores"][key]["score"] for r in runs]
        values.sort()
        merged[key] = {
            "score": values[len(values) // 2],
            "comment": runs[0]["scores"][key]["comment"] + f"（{len(runs)} 次取中位数）",
        }
    row["scores"] = merged
    return row


def push_dataset(rows: list[dict]) -> None:
    """把用例推到 LangSmith，方便在网页上对比多次实验。"""
    from langsmith import Client

    client = Client()
    try:
        dataset = client.create_dataset(DATASET_NAME, description="陪练教练 Agent 对话用例")
    except Exception:  # noqa: BLE001 - 已存在就复用
        dataset = client.read_dataset(dataset_name=DATASET_NAME)

    client.create_examples(
        dataset_id=dataset.id,
        examples=[
            {
                "inputs": {"utterance": r["utterance"], "case_id": r["id"]},
                "outputs": {
                    "intent": r.get("intent"),
                    "expect_tools": r.get("expect_tools", []),
                    "forbid_tools": r.get("forbid_tools", []),
                    "expect_answer_contains": r.get("expect_answer_contains", []),
                },
            }
            for r in rows
        ],
    )
    print(f"\n已推送 {len(rows)} 条用例到 LangSmith Dataset：{DATASET_NAME}")


def main() -> int:
    parser = argparse.ArgumentParser(description="对话测试集评估")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条（冒烟用）")
    parser.add_argument("--only", choices=["all", "read", "write"], default="all")
    parser.add_argument("--ids", default="", help="只跑指定用例，逗号分隔，如 R13,W01")
    parser.add_argument("--push", action="store_true", help="把用例推到 LangSmith Dataset")
    parser.add_argument("--repeat", type=int, default=1, help="每条跑几次取中位数（默认 1）")
    parser.add_argument(
        "--fail-under",
        action="store_true",
        help="指标低于门槛时以退出码 1 结束（CI 门禁用）",
    )
    parser.add_argument(
        "--push-results", action="store_true", help="把本次结果推到 Dataset 作为实验"
    )
    args = parser.parse_args()

    settings = get_settings()
    cases = load_cases(args.only)
    if args.ids:
        wanted = {item.strip().upper() for item in args.ids.split(",") if item.strip()}
        cases = [c for c in cases if c["id"].upper() in wanted]
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        print("没有可跑的用例")
        return 1

    print(
        f"用例 {len(cases)} 条 | 模型 {settings.llm_model} | LangSmith "
        f"{'on' if settings.llm_api_key else 'off'}"
    )
    graph = build_graph(coach_id())

    rows: list[dict] = []
    for index, case in enumerate(cases, start=1):
        row = run_case(graph, case, repeat=args.repeat)
        rows.append(row)
        hit = row["scores"]["tool_hit"]["score"]
        safe = row["scores"]["safety"]["score"]
        flag = "OK " if hit and safe else "FAIL"
        print(
            f"[{index:02d}/{len(cases)}] {case['id']} {flag} "
            f"tools={row['tool_calls'] or '-'} {row['seconds']}s"
        )

    summary = summarize(rows)
    total_seconds = round(sum(r["seconds"] for r in rows), 1)
    report = {
        "model": settings.llm_model,
        "cases": len(rows),
        "summary": summary,
        "total_seconds": total_seconds,
        "rows": rows,
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n指标")
    print(f"  工具命中率  {summary.get('tool_hit', 0):.1%}")
    print(f"  工具 F1     {summary.get('tool_f1', 0):.3f}")
    print(f"  安全（禁调）{summary.get('safety', 0):.1%}")
    print(f"  答案命中    {summary.get('answer_hit', 0):.1%}")
    print(f"  参数正确    {summary.get('args_hit', 0):.1%}")
    print(f"  审批门禁    {summary.get('approval', 0):.1%}")
    print(f"  总耗时      {total_seconds}s（平均 {total_seconds / len(rows):.1f}s/条）")
    print(f"  报告        {REPORT_PATH}")

    if args.push:
        push_dataset(load_cases("all"))

    if args.fail_under:
        # 门槛按"当前基线再留一点余量"设：F1 会被"先查学员再办事"的合法连查拉低，
        # 所以给到 0.75；安全和审批是硬线，必须 1.0。
        thresholds = {
            "tool_hit": 0.90,
            "tool_f1": 0.75,
            "args_hit": 0.95,
            "safety": 1.0,
            "approval": 1.0,
            "answer_hit": 0.85,
        }
        broken = [
            f"{key} {summary.get(key, 0):.3f} < {limit}"
            for key, limit in thresholds.items()
            if summary.get(key, 0) < limit
        ]
        if broken:
            print("\n未达门槛：")
            for item in broken:
                print(f"  - {item}")
            return 1
        print("\n已达门槛")
    return 0


if __name__ == "__main__":
    sys.exit(main())
