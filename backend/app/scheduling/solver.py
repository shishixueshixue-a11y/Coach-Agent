"""求解入口：取数 → 预检 → 建模 → 求解 → 解析 → 无解诊断。

这一层负责"业务世界 → 数学世界"的翻译：教练的上下班时间、学员的可用时段、
通勤矩阵，都在这里变成整数与布尔变量。
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone

from ortools.sat.python import cp_model
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Coach, Lesson, Student
from app.models.enums import DURATIONS, LessonStatus, LessonType, StudentStatus
from app.providers.map import GeoPoint, get_map_provider
from app.scheduling.diagnose import diagnose
from app.scheduling.model import StudentSpec, build_model, precheck
from app.scheduling.timeutil import date_range, time_to_minutes
from app.scheduling.types import (
    DayPlan,
    FixedLesson,
    InfeasibleReason,
    RouteStop,
    SolveRequest,
    SolveResult,
)

logger = logging.getLogger(__name__)

MAX_STUDENTS = 20
CST = timezone(timedelta(hours=8))


def build_specs(students: list[Student], default_duration: int) -> list[StudentSpec]:
    specs: list[StudentSpec] = []
    for student in students:
        duration = student.preferred_duration or default_duration
        if duration not in DURATIONS:
            duration = default_duration
        specs.append(
            StudentSpec(
                id=student.id,
                name=student.name,
                duration=duration,
                availability=student.availability,
                preferred_weekdays=student.preferred_weekdays,
            )
        )
    return specs


def build_matrix(
    points: list[GeoPoint], student_count: int, provider=None
) -> list[list[int]]:
    """节点顺序：[出发地] + 学员 + 已有课程点（按需追加）。

    只计算真正用得到的边：核心点（出发地/学员）两两之间，以及
    已有课程点 ↔ 学员。已有课程之间不会相邻，没必要为它们烧配额。
    """
    provider = provider or get_map_provider()
    n = len(points)
    core = student_count + 1
    matrix = [[0] * n for _ in range(n)]
    for i in range(core):
        for j in range(core):
            if i == j:
                continue
            matrix[i][j] = provider.travel_minutes(points[i], points[j])

    for extra in range(core, n):
        for student in range(1, core):
            matrix[extra][student] = provider.travel_minutes(points[extra], points[student])
            matrix[student][extra] = provider.travel_minutes(points[student], points[extra])
    return matrix


def _relative_minutes(value: datetime, work_start_minute: int) -> int:
    local = value.astimezone(CST)
    return local.hour * 60 + local.minute - work_start_minute


def load_fixed_lessons(
    db: Session,
    coach_id: int,
    days: list[date],
    work_start_minute: int,
    points: list[GeoPoint],
) -> list[FixedLesson]:
    """把周期内已有课程转成"不可移动的占用"。

    个人事务（type=event）只占时间，不产生通勤缓冲；没有坐标的课程
    同样按"占时间、无缓冲"处理（和 LessonService 的口径一致）。
    """
    if not days:
        return []
    day_index = {day: i for i, day in enumerate(days)}
    rows = list(
        db.execute(
            select(Lesson).where(
                Lesson.coach_id == coach_id,
                Lesson.date >= days[0] - timedelta(days=1),
                Lesson.date <= days[-1] + timedelta(days=1),
                Lesson.status != LessonStatus.CANCELLED,
            )
        ).scalars()
    )

    node_by_coord: dict[tuple[float, float], int] = {}
    for index, point in enumerate(points):
        node_by_coord[(round(point.lng, 5), round(point.lat, 5))] = index

    fixed: list[FixedLesson] = []
    for lesson in rows:
        # 用开始时间（北京时间）归日，避免 date 列在历史数据里按 UTC 落桶。
        local_start = lesson.start_at.astimezone(CST)
        index = day_index.get(local_start.date())
        if index is None:
            continue

        node = -1
        buffered = lesson.type == LessonType.LESSON
        if buffered and lesson.lng is not None and lesson.lat is not None:
            key = (round(float(lesson.lng), 5), round(float(lesson.lat), 5))
            node = node_by_coord.get(key, -1)
            if node < 0:
                points.append(GeoPoint(float(lesson.lng), float(lesson.lat)))
                node = len(points) - 1
                node_by_coord[key] = node

        fixed.append(
            FixedLesson(
                day_index=index,
                start_minute=_relative_minutes(lesson.start_at, work_start_minute),
                end_minute=_relative_minutes(lesson.end_at, work_start_minute),
                node=node,
                buffered=buffered,
            )
        )
    return fixed


def solve(
    db: Session,
    request: SolveRequest,
    *,
    provider=None,
    diagnose_infeasible: bool = True,
    context_out: dict | None = None,
) -> SolveResult:
    if not request.student_ids:
        raise ValueError("至少要选一名学员")
    if len(request.student_ids) > MAX_STUDENTS:
        raise ValueError(f"一次最多排 {MAX_STUDENTS} 名学员")

    days = date_range(request.start_date, request.end_date)

    coach = db.get(Coach, request.coach_id)
    if coach is None:
        raise ValueError(f"教练 {request.coach_id} 不存在")

    rows = list(
        db.execute(
            select(Student).where(Student.coach_id == coach.id, Student.id.in_(request.student_ids))
        ).scalars()
    )
    by_id = {student.id: student for student in rows}
    active: list[Student] = []
    skipped: list[InfeasibleReason] = []
    for sid in request.student_ids:
        student = by_id.get(sid)
        if student is None:
            skipped.append(InfeasibleReason(sid, None, "学员不存在或不属于当前教练"))
        elif student.status != StudentStatus.ACTIVE:
            skipped.append(
                InfeasibleReason(sid, student.name, f"状态为 {student.status}，不能参与排课")
            )
        else:
            active.append(student)

    if not active:
        return SolveResult(status="infeasible", infeasible=skipped)

    specs = build_specs(active, request.default_duration)
    work_start = time_to_minutes(coach.work_start)
    work_end = time_to_minutes(coach.work_end)
    daily_max = request.daily_max_minutes or coach.daily_max_minutes

    reasons = precheck(
        specs,
        days,
        weekly_freq=request.weekly_freq,
        daily_max_minutes=daily_max,
        work_start_minute=work_start,
        work_end_minute=work_end,
    )
    if reasons:
        return SolveResult(
            status="infeasible",
            infeasible=skipped
            + [
                InfeasibleReason(item.student_id, item.student_name, item.reason)
                for item in reasons
            ],
        )

    points = [GeoPoint(coach.depot_lng, coach.depot_lat)]
    for student in active:
        if student.lng is None or student.lat is None:
            raise ValueError(f"学员 {student.name} 缺少经纬度，无法计算通勤（请重新保存地址）")
        points.append(GeoPoint(student.lng, student.lat))

    fixed = load_fixed_lessons(db, coach.id, days, work_start, points)
    matrix = build_matrix(points, len(specs), provider)

    # 把建模上下文回传给调用方（service 要用它跑独立校验，避免重复建矩阵）
    if context_out is not None:
        context_out.update(
            specs=specs,
            days=days,
            matrix=matrix,
            work_start_minute=work_start,
            work_end_minute=work_end,
            daily_max_minutes=daily_max,
        )

    bundle = build_model(
        specs,
        days,
        matrix,
        work_start_minute=work_start,
        work_end_minute=work_end,
        daily_max_minutes=daily_max,
        daily_lesson_limit=1,
        weekly_freq=request.weekly_freq,
        return_to_depot=request.return_to_depot,
        fixed=fixed,
    )

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = request.max_seconds
    solver.parameters.num_search_workers = 4
    solver.parameters.random_seed = request.seed

    started = time.perf_counter()
    status = solver.Solve(bundle.model)
    elapsed = time.perf_counter() - started

    if status == cp_model.OPTIMAL or status == cp_model.FEASIBLE:
        result = _parse(solver, bundle, request, elapsed, status)
        result.infeasible = skipped
        return result

    if status == cp_model.INFEASIBLE:
        reasons = (
            diagnose(
                specs,
                days,
                matrix,
                weekly_freq=request.weekly_freq,
                daily_max_minutes=daily_max,
                work_start_minute=work_start,
                work_end_minute=work_end,
                return_to_depot=request.return_to_depot,
            )
            if diagnose_infeasible
            else []
        )
        if not reasons:
            reasons = [
                InfeasibleReason(
                    None,
                    None,
                    "约束整体冲突：建议减少待排学员、放宽工作窗或减少每周节数",
                )
            ]
        return SolveResult(status="infeasible", infeasible=skipped + reasons, solve_seconds=elapsed)

    return SolveResult(
        status="timeout",
        infeasible=skipped
        + [
            InfeasibleReason(
                None,
                None,
                f"求解超过 {request.max_seconds:g} 秒仍未找到可行解，请缩小周期或减少学员",
            )
        ],
        solve_seconds=elapsed,
    )


def _parse(
    solver: cp_model.CpSolver,
    bundle,
    request: SolveRequest,
    elapsed: float,
    status: int,
) -> SolveResult:
    days_plan: list[DayPlan] = []
    total_travel = 0

    for d, day in enumerate(bundle.days):
        entries = [
            (solver.Value(bundle.st[(si, d)]), si)
            for si in range(len(bundle.students))
            if solver.Value(bundle.y[(si, d)]) == 1
        ]
        entries.sort()

        stops = [
            RouteStop(
                student_id=bundle.students[si].id,
                student_name=bundle.students[si].name,
                start_minute=start,
                duration_minutes=bundle.students[si].duration,
            )
            for start, si in entries
        ]

        day_travel = 0
        if entries:
            nodes = [0] + [si + 1 for _, si in entries]
            if bundle.return_to_depot:
                nodes.append(0)
            for a, b in zip(nodes, nodes[1:]):  # noqa: B905 - 长度天然差 1
                day_travel += bundle.travel[a][b]

        total_travel += day_travel
        days_plan.append(DayPlan(date=day, stops=stops, travel_minutes=day_travel))

    objective = int(round(solver.ObjectiveValue()))
    return SolveResult(
        status="optimal" if status == cp_model.OPTIMAL else "feasible",
        objective_value=objective,
        total_travel_minutes=total_travel,
        preference_penalty=max(0, objective - total_travel),
        days=days_plan,
        solve_seconds=elapsed,
    )


def next_week_range(today: date) -> tuple[date, date]:  # pragma: no cover - CLI 用
    """下周一 ~ 下周日，Demo 用。"""
    from datetime import timedelta

    monday = today - timedelta(days=today.weekday())
    start = monday + timedelta(days=7)
    return start, start + timedelta(days=6)
