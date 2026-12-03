"""工具测试：每个工具都要能独立跑通，且失败时返回可读 JSON 而不是抛异常。

工具用独立的会话工厂，测试里注入"包住事务"的会话，这样工具写入的行
测试结束会一起回滚，不会污染种子数据。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from app.agent.tools import WRITE_TOOLS, build_tools, tool_by_name
from app.services.lesson_service import CST
from tests.helpers import shared_session_factory

PHONE = "13911112244"


def tools_for(coach_id: int, db):  # noqa: ANN001, ANN201
    return tool_by_name(build_tools(coach_id, shared_session_factory(db)))


def test_create_and_search_student(coach, db) -> None:
    tools = tools_for(coach.id, db)

    created = json.loads(
        tools["create_student"].invoke(
            {"name": "工具测试", "phone": PHONE, "address": "北京市朝阳区望京SOHO"}
        )
    )
    assert created["ok"] is True

    found = json.loads(tools["search_students"].invoke({"keyword": "工具测试"}))
    assert found["ok"] is True
    assert any(item["phone"] == PHONE for item in found["students"])


def test_invalid_phone_returns_error_not_exception(coach, db) -> None:
    tools = tools_for(coach.id, db)
    result = json.loads(
        tools["create_student"].invoke({"name": "错号", "phone": "12345", "address": "望京SOHO"})
    )
    assert result["ok"] is False
    assert "手机号" in result["error"]


def test_create_lesson_and_conflict(coach, db, student_wangjing) -> None:
    tools = tools_for(coach.id, db)
    start = datetime(2027, 8, 2, 9, 0, tzinfo=CST)

    first = json.loads(
        tools["create_lesson"].invoke(
            {
                "student_id": student_wangjing.id,
                "start_at": start.strftime("%Y-%m-%d %H:%M"),
                "end_at": (start + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"),
                "duration_minutes": 60,
            }
        )
    )
    assert first["ok"] is True

    conflict = json.loads(
        tools["create_lesson"].invoke(
            {
                "student_id": student_wangjing.id,
                "start_at": (start + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M"),
                "end_at": (start + timedelta(minutes=90)).strftime("%Y-%m-%d %H:%M"),
                "duration_minutes": 60,
            }
        )
    )
    assert conflict["ok"] is False
    assert "重叠" in conflict["error"] or "冲突" in conflict["error"]


def test_list_lessons_tool(coach, db, student_wangjing) -> None:
    tools = tools_for(coach.id, db)
    result = json.loads(tools["list_lessons"].invoke({"day": "2027-09-01"}))
    assert result["ok"] is True
    assert isinstance(result["lessons"], list)


def test_write_tools_declared(coach, db) -> None:
    """写工具集合必须覆盖所有会改数据的工具，漏一个就是确认机制失效。"""
    tools = tools_for(coach.id, db)
    expected = {
        "create_student",
        "change_student_status",
        "create_lesson",
        "reschedule_lesson",
        "cancel_lesson",
        "solve_schedule",
    }
    assert WRITE_TOOLS == expected
    assert expected <= set(tools), "WRITE_TOOLS 里有不存在的工具名"
