"""Agent 的工具集：把已有 service 包成 LLM 能调用的函数。

三条约定：
1. **不抛异常**：一律返回 JSON 字符串。工具抛异常会让整轮对话 500，而教练
   需要的是"手机号格式不对"这种可读反馈。
2. **不猜 id**：学员查不到就返回候选列表或明确报错，绝不编一个 id 去执行。
3. **写操作单独标记**：`WRITE_TOOLS` 是 approval 节点的唯一依据 —— 靠图结构
   保证必须确认，而不是靠提示词求模型自觉。
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from langchain_core.tools import BaseTool, tool

from app.db.session import SessionLocal
from app.models import Coach
from app.models.enums import DURATIONS
from app.scheduling.timeutil import minutes_to_hhmm
from app.services.errors import AppError
from app.services.lesson_service import CST, LessonService
from app.services.student_service import StudentService

WRITE_TOOLS = {
    "create_student",
    "change_student_status",
    "create_lesson",
    "reschedule_lesson",
    "cancel_lesson",
    "solve_schedule",
}


def _ok(**payload: Any) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _err(message: str, **extra: Any) -> str:
    return json.dumps({"ok": False, "error": message, **extra}, ensure_ascii=False)


def _parse_dt(value: str) -> datetime:
    """接受 '2026-12-07 08:00' 或 ISO 串；不带时区按北京时间。"""
    text = value.strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=CST)
        except ValueError:
            continue
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=CST)


def build_tools(coach_id: int, session_factory=None) -> list[BaseTool]:  # noqa: ANN001
    """按教练构造工具集。coach_id 用闭包固定，避免让模型自己传（它会编）。

    session_factory 可注入：测试里传一个包住事务的会话工厂，工具就能看到
    尚未提交的教练/学员数据；也为将来"整轮对话一个事务"留了口子。
    """

    _session = session_factory or SessionLocal

    @tool
    def search_students(keyword: str = "", status: str = "") -> str:
        """按姓名（模糊）、手机号（精确）或状态查询学员。

        status 可为 active/paused/graduated/deleted，留空表示全部。
        """
        with _session() as db:
            try:
                students = StudentService(db).search(
                    coach_id, keyword=keyword or None, status=status or None, limit=20
                )
            except AppError as exc:
                return _err(exc.message)
            return _ok(
                students=[
                    {
                        "id": s.id,
                        "name": s.name,
                        "phone": s.phone,
                        "address": s.address,
                        "status": s.status,
                        "driving_minutes": s.driving_minutes,
                        "work_minutes": s.work_minutes,
                    }
                    for s in students
                ]
            )

    @tool
    def create_student(
        name: str,
        phone: str,
        address: str,
        purchased_minutes: int = 0,
        preferred_duration: int = 0,
        note: str = "",
    ) -> str:
        """为新学员建档。

        name/phone/address 必填；purchased_minutes 为购买课时（分钟）；
        preferred_duration 只能是 60/90/120，0 表示不设置。
        信息不全时不要调用本工具，先向教练追问。
        """
        with _session() as db:
            try:
                student = StudentService(db).create(
                    coach_id,
                    name=name,
                    phone=phone,
                    address=address,
                    purchased_minutes=purchased_minutes,
                    preferred_duration=preferred_duration or None,
                    note=note or None,
                )
                db.commit()
            except AppError as exc:
                return _err(exc.message)
            return _ok(student_id=student.id, name=student.name)

    @tool
    def change_student_status(student_id: int, status: str) -> str:
        """切换学员状态。status 只能是 active/paused/graduated/deleted。"""
        with _session() as db:
            try:
                student = StudentService(db).change_status(coach_id, student_id, status)
                db.commit()
            except AppError as exc:
                return _err(exc.message)
            return _ok(student_id=student.id, status=student.status)

    @tool
    def list_lessons(day: str = "", student_id: int = 0) -> str:
        """查询课程。day 形如 2026-12-07（留空表示全部）；student_id 传 0 表示不限学员。"""
        with _session() as db:
            try:
                filters: dict[str, Any] = {}
                if day:
                    filters["day"] = date.fromisoformat(day.strip())
                if student_id:
                    filters["student_id"] = student_id
                lessons = LessonService(db).search(coach_id, **filters)
            except (ValueError, AppError) as exc:
                return _err(str(exc))
            return _ok(
                lessons=[
                    {
                        "id": item.id,
                        "date": item.date.isoformat(),
                        "start": item.start_at.astimezone(CST).strftime("%H:%M"),
                        "end": item.end_at.astimezone(CST).strftime("%H:%M"),
                        "duration_minutes": item.duration_minutes,
                        "student": item.student.name if item.student else "(个人事务)",
                        "status": item.status,
                        "address": item.address,
                    }
                    for item in lessons
                ]
            )

    @tool
    def create_lesson(student_id: int, start_at: str, end_at: str, duration_minutes: int) -> str:
        """为学员建一节课。时间格式 '2026-12-07 08:00'；duration_minutes 只能是 60/90/120，
        且必须等于起止时间之差。会做重叠与通勤校验，冲突时返回原因。"""
        with _session() as db:
            try:
                lesson = LessonService(db).create(
                    coach_id,
                    student_id=student_id,
                    start_at=_parse_dt(start_at),
                    end_at=_parse_dt(end_at),
                    duration_minutes=duration_minutes,
                )
                db.commit()
            except AppError as exc:
                return _err(exc.message, details=exc.details)
            return _ok(lesson_id=lesson.id, status=lesson.status)

    @tool
    def reschedule_lesson(
        lesson_id: int, start_at: str = "", end_at: str = "", address: str = ""
    ) -> str:
        """改课：调整时间或地点。只传要改的项。已确认的课程改时间/地点会自动回退为待确认并重发通知。"""
        patch: dict[str, Any] = {}
        if start_at:
            patch["start_at"] = _parse_dt(start_at)
        if end_at:
            patch["end_at"] = _parse_dt(end_at)
        if address:
            patch["address"] = address
        if not patch:
            return _err("没有要修改的内容")

        with _session() as db:
            try:
                lesson = LessonService(db).update(coach_id, lesson_id, **patch)
                db.commit()
            except AppError as exc:
                return _err(exc.message, details=exc.details)
            return _ok(lesson_id=lesson.id, status=lesson.status)

    @tool
    def cancel_lesson(lesson_id: int, force: bool = False) -> str:
        """取消课程。已确认的课程第一次调用会返回"需要二次确认"，教练确认后带 force=true 再调用。"""
        with _session() as db:
            try:
                lesson = LessonService(db).delete(coach_id, lesson_id, force=force)
                db.commit()
            except AppError as exc:
                return _err(exc.message, details=exc.details)
            return _ok(lesson_id=lesson.id, status=lesson.status)

    @tool
    def solve_schedule(
        start_date: str, end_date: str, student_ids: list[int], weekly_freq: int = 1
    ) -> str:
        """为若干学员排课。日期格式 2026-12-07。只生成方案（写 schedules），不直接建课。
        无解时会返回每个冲突学员的原因。"""
        from app.scheduling.service import solve_and_persist
        from app.scheduling.types import SolveRequest

        with _session() as db:
            coach = db.get(Coach, coach_id)
            if coach is None:
                return _err("教练不存在")
            try:
                schedule, result, violations = solve_and_persist(
                    db,
                    SolveRequest(
                        coach_id=coach_id,
                        start_date=date.fromisoformat(start_date.strip()),
                        end_date=date.fromisoformat(end_date.strip()),
                        student_ids=student_ids,
                        weekly_freq=weekly_freq,
                    ),
                )
            except (ValueError, AppError) as exc:
                return _err(str(exc))
            return _ok(
                schedule_id=schedule.id,
                status=result.status,
                objective_value=result.objective_value,
                total_travel_minutes=result.total_travel_minutes,
                solve_seconds=round(result.solve_seconds, 2),
                days=[
                    {
                        "date": day.date.isoformat(),
                        "stops": [
                            {
                                "student": stop.student_name,
                                "start": minutes_to_hhmm(stop.start_minute, coach.work_start),
                                "duration": stop.duration_minutes,
                            }
                            for stop in day.stops
                        ],
                    }
                    for day in result.days
                    if day.stops
                ],
                infeasible=[
                    {"student": item.student_name, "reason": item.reason}
                    for item in result.infeasible
                ],
                violations=violations,
            )

    return [
        search_students,
        create_student,
        change_student_status,
        list_lessons,
        create_lesson,
        reschedule_lesson,
        cancel_lesson,
        solve_schedule,
    ]


def tool_by_name(tools: list[BaseTool]) -> dict[str, BaseTool]:
    return {tool.name: tool for tool in tools}


__all__ = ["DURATIONS", "WRITE_TOOLS", "build_tools", "tool_by_name"]
