"""独立校验器：只吃"输入 + 结果"，把 H1–H8 重新算一遍。

为什么必须独立：求解器"自己验证自己"是没有意义的 —— 建模时把 H5 写错，
校验器复用同一段代码只会一起错。所以这里只依赖矩阵与结果 JSON，
连模型文件都不 import。

返回 violations 列表，空列表 = 通过。
"""

from __future__ import annotations

from datetime import date

from app.models.enums import DURATIONS
from app.scheduling.model import StudentSpec
from app.scheduling.timeutil import (
    allowed_weekdays,
    availability_window,
    iso_week_key,
)
from app.scheduling.types import SolveRequest, SolveResult


def _allowed_days(spec: StudentSpec) -> set[int] | None:
    """校验器自己实现一遍"硬性可上课日 ∩ 偏好星期"，不复用 model 的函数。"""
    hard = allowed_weekdays(spec.availability)
    pref = {int(day) for day in (spec.preferred_weekdays or [])} or None
    if hard is None:
        return pref
    if pref is None:
        return hard
    return hard & pref


def validate(
    request: SolveRequest,
    specs: list[StudentSpec],
    days: list[date],
    travel: list[list[int]],
    result: SolveResult,
    *,
    work_start_minute: int,
    work_end_minute: int,
    weekly_freq: int,
    daily_max_minutes: int,
    return_to_depot: bool,
) -> list[str]:
    violations: list[str] = []
    if result.status not in {"optimal", "feasible"}:
        return violations

    horizon = work_end_minute - work_start_minute
    index_by_id = {spec.id: i + 1 for i, spec in enumerate(specs)}
    spec_by_id = {spec.id: spec for spec in specs}
    day_set = set(days)

    weekly_counts: dict[tuple[int, tuple[int, int]], int] = {}
    daily_minutes: dict[date, int] = {}
    total_travel = 0

    for plan in result.days:
        if plan.date not in day_set:
            violations.append(f"{plan.date} 不在排课周期内")
        if not plan.stops:
            continue

        day_minutes = 0
        previous_end: int | None = None
        previous_node: int | None = None
        day_travel = 0

        for position, stop in enumerate(plan.stops):
            node = index_by_id.get(stop.student_id)
            if node is None:
                violations.append(f"{plan.date} 出现未参与排课的学员 {stop.student_id}")
                continue
            spec = spec_by_id[stop.student_id]

            # H3：时长档位与学员设定一致
            if stop.duration_minutes not in DURATIONS:
                violations.append(
                    f"{plan.date} {spec.name} 时长 {stop.duration_minutes} 不在档位内"
                )
            if stop.duration_minutes != spec.duration:
                violations.append(
                    f"{plan.date} {spec.name} 时长 {stop.duration_minutes} "
                    f"与设定 {spec.duration} 不符"
                )

            # H4：工作窗内
            if stop.start_minute < 0 or stop.end_minute > horizon:
                violations.append(f"{plan.date} {spec.name} 落在工作窗之外")

            # H8-硬：允许的星期（硬性可上课日 ∩ 偏好星期）与时段
            allowed = _allowed_days(spec)
            if allowed is not None and plan.date.isoweekday() not in allowed:
                violations.append(
                    f"{plan.date}（周{plan.date.isoweekday()}）不是 {spec.name} 的允许上课日"
                )
            window = availability_window(spec.availability)
            if window is not None:
                lower = window[0] - work_start_minute
                upper = window[1] - work_start_minute
                if stop.start_minute < lower or stop.end_minute > upper:
                    violations.append(
                        f"{plan.date} {spec.name} 超出允许时段 "
                        f"{window[0] // 60:02d}:{window[0] % 60:02d}-"
                        f"{window[1] // 60:02d}:{window[1] % 60:02d}"
                    )

            # H2：不重叠；顺序必须按时间递增
            if previous_end is not None and stop.start_minute < previous_end:
                violations.append(f"{plan.date} {spec.name} 与上一节课时间重叠")
            # H5：相邻两节之间留足通勤
            if previous_node is not None:
                need = travel[previous_node][node]
                gap = stop.start_minute - (previous_end or 0)
                day_travel += need
                if gap < need:
                    violations.append(
                        f"{plan.date} {spec.name} 与前课的间隔 {gap} 分钟 < 通勤 {need} 分钟"
                    )

            if position == 0:
                first_leg = travel[0][node]
                day_travel += first_leg
                if stop.start_minute < first_leg:
                    violations.append(f"{plan.date} {spec.name} 之前没有留出从出发地开来的时间")

            previous_end = stop.end_minute
            previous_node = node
            day_minutes += stop.duration_minutes
            key = (stop.student_id, iso_week_key(plan.date))
            weekly_counts[key] = weekly_counts.get(key, 0) + 1

        if previous_node is not None and return_to_depot:
            # 回程计入通勤成本，但允许在 work_end 之后（教练回家不算工时）
            day_travel += travel[previous_node][0]

        if day_travel != plan.travel_minutes:
            violations.append(
                f"{plan.date} 通勤 {plan.travel_minutes} 分钟与逐段累加 {day_travel} 分钟不一致"
            )

        daily_minutes[plan.date] = day_minutes
        if day_minutes > daily_max_minutes:
            violations.append(
                f"{plan.date} 教学 {day_minutes} 分钟超过每日上限 {daily_max_minutes}"
            )

        total_travel += day_travel

    # H1：只有活跃学员能被排
    for plan in result.days:
        for stop in plan.stops:
            if stop.student_id not in spec_by_id:
                violations.append(f"{plan.date} 出现非活跃或未选中的学员 {stop.student_id}")

    # H6：完整周内每人恰好 weekly_freq 节（少排和多排都算违规）；
    # 被周期截断的周只要求不超过。注意：
    # - 周期里一个完整周都没有时，模型把整个周期当成"一周"，要求排够
    #   min(freq, 该学员可上课天数)，校验器必须用同一语义；
    # - 星期口径要和模型一致（硬性 allowed_days ∩ preferred_weekdays）。
    week_days: dict[tuple[int, int], int] = {}
    for day in days:
        key = iso_week_key(day)
        week_days[key] = week_days.get(key, 0) + 1
    full_weeks = {key for key, count in week_days.items() if count == 7}

    for spec in specs:
        if not full_weeks:
            allowed = _allowed_days(spec)
            usable = [day for day in days if allowed is None or day.isoweekday() in allowed]
            target = min(weekly_freq, len(usable))
            total = sum(weekly_counts.get((spec.id, week), 0) for week in week_days)
            if total != target:
                violations.append(
                    f"{spec.name} 在周期内排了 {total} 节，"
                    f"应为 {target} 节（每周 {weekly_freq} 节与可上课天数的较小值）"
                )
            continue

        for week in full_weeks:
            count = weekly_counts.get((spec.id, week), 0)
            if count != weekly_freq:
                violations.append(
                    f"{spec.name} 在完整周内排了 {count} 节，与每周 {weekly_freq} 节不符"
                )
        for week in week_days:
            if week in full_weeks:
                continue
            count = weekly_counts.get((spec.id, week), 0)
            if count > weekly_freq:
                violations.append(
                    f"{spec.name} 在不完整周内排了 {count} 节，超过每周上限 {weekly_freq}"
                )

    # 目标值自洽
    if result.total_travel_minutes is not None and result.total_travel_minutes != total_travel:
        violations.append(
            f"结果里的总通勤 {result.total_travel_minutes} 与校验重算 {total_travel} 不一致"
        )

    return violations
