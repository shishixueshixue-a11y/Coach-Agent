"""从真实对话里捞"值得变成测试用例"的候选。

为什么要有这个脚本：测试集靠人想是造不出真实分布的，
价值最高的用例永远是线上真正翻车过的那几条。这里用 5 条规则从
`chat_messages` 里捞可疑对话，输出 `evals/candidates.jsonl`，人工筛 10 分钟即可入库。

用法（backend 目录）：
    python -m scripts.mine_eval_candidates              # 最近 30 天
    python -m scripts.mine_eval_candidates --days 7 --limit 50
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import ChatMessage, Conversation
from app.services.lesson_service import CST

OUT_PATH = Path(__file__).resolve().parents[1] / "evals" / "candidates.jsonl"

# 规则 1：用户明显在办事，但模型一个工具都没调
ACTION_WORDS = re.compile(r"(建|新建|添加|加个|排|改|取消|删|暂停|毕业|查|找|有几节)")
# 规则 3：等待确认后用户选择取消
PENDING_PREFIX = "（等待确认"
CANCEL_WORDS = {"no", "取消", "算了", "不用了", "n", "否"}


def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a or "", b or "").ratio()


def _tool_names(message: ChatMessage) -> list[str]:
    calls = message.tool_calls or []
    names = []
    for call in calls:
        name = call.get("name") if isinstance(call, dict) else getattr(call, "name", None)
        if name and name not in names:
            names.append(str(name))
    return names


def _candidate(rule: str, message: ChatMessage, reply: str = "", note: str = "") -> dict:
    return {
        "rule": rule,
        "conversation_id": message.conversation_id,
        "message_id": message.id,
        "utterance": message.content,
        "assistant_reply": (reply or "")[:200],
        "tool_calls": _tool_names(message),
        "note": note,
        "created_at": message.created_at.isoformat() if message.created_at else None,
    }


def mine(days: int, limit: int) -> list[dict]:
    since = datetime.now(CST) - timedelta(days=days)
    found: dict[int, dict] = {}

    with SessionLocal() as db:
        conversations = db.execute(
            select(Conversation).where(Conversation.last_message_at >= since)
        ).scalars()
        for conversation in conversations:
            messages = list(
                db.execute(
                    select(ChatMessage)
                    .where(ChatMessage.conversation_id == conversation.id)
                    .order_by(ChatMessage.id)
                ).scalars()
            )
            for index, message in enumerate(messages):
                if message.role != "user":
                    continue
                reply = messages[index + 1].content if index + 1 < len(messages) else ""

                # 规则 1：说要办事，但紧接着的助手回复没调任何工具
                next_message = messages[index + 1] if index + 1 < len(messages) else None
                called = _tool_names(next_message) if next_message else []
                # 老数据可能没记 tool_calls，所以再用"回复很短"兜一层：
                # 真要办事却没动手时，模型通常只回一句追问，不会甩出课表/学员详情。
                looks_like_clarify = len(reply) < 40
                if ACTION_WORDS.search(message.content or "") and not called and looks_like_clarify:
                    found.setdefault(message.id, _candidate("no_tool", message, reply))

                # 规则 2：用户连续两条说法高度相似 = 上一轮没答到点上
                if index > 0:
                    prev = messages[index - 1]
                    if prev.role == "user" and _similar(prev.content, message.content) >= 0.6:
                        found.setdefault(message.id, _candidate("rephrase", message, reply))

                # 规则 3：模型给了确认卡片，用户取消了
                cancelled = (message.content or "").strip().lower() in CANCEL_WORDS
                if reply.startswith(PENDING_PREFIX) and cancelled:
                    found.setdefault(message.id, _candidate("cancelled_approval", message, reply))

            # 规则 4：工具返回 ok:false（写在 assistant 的 tool_calls 上，靠内容判断）
            for message in messages:
                if message.role == "assistant" and '"ok": false' in (message.content or ""):
                    found.setdefault(message.id, _candidate("tool_failed", message, ""))

            # 规则 5：聊了 6 轮以上，却没有任何写操作成功
            user_messages = [m for m in messages if m.role == "user"]
            if len(user_messages) >= 6 and not any(
                name in {"create_student", "create_lesson", "reschedule_lesson", "cancel_lesson"}
                for m in messages
                for name in _tool_names(m)
            ):
                found.setdefault(user_messages[0].id, _candidate("stuck", user_messages[0], ""))

    rows = sorted(found.values(), key=lambda item: item["created_at"] or "", reverse=True)
    return rows[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description="捞取评估用例候选")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()

    rows = mine(args.days, args.limit)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + ("\n" if rows else ""),
        encoding="utf-8",
    )

    stats: dict[str, int] = defaultdict(int)
    for row in rows:
        stats[row["rule"]] += 1
    print(f"候选 {len(rows)} 条 → {OUT_PATH}")
    for rule, count in sorted(stats.items()):
        print(f"  {rule:20s} {count}")
    if not rows:
        print(f"（近 {args.days} 天没有可疑对话，说明用得还不多，先攒一点真实对话）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
