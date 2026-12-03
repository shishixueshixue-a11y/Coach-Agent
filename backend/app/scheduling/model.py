"""CP-SAT 建模：把"排课"翻译成约束优化问题。

结构（与 design.md §7 一一对应）：
- 每天一条回路（AddCircuit），节点 0 = 教练出发地，1..n = 学员；
  "没课的学员"用自环表示，这样回路只串起当天真正要跑的节点。
- 开始时间 st[s,d] 相对上班时间记分钟，CP-SAT 里全是整数。
- 目标 = 总通勤（含回程，可配置）+ λ·软偏好偏差。

两个容易写错的地方，这里都显式处理了：
1. 大 M 约束：用 `OnlyEnforceIf(弧被选中)` 表达"如果 i→j 直达，则 j 必须晚于 i + 时长 + 通勤"，
   未选中时约束不生效（否则会凭空限制所有节点）。
2. 没课的学员：st 置 0 且自环；否则回路会把它也串进去。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ortools.sat.python import cp_model

from app.models.enums import DURATIONS
from app.scheduling.timeutil import (
    allowed_weekdays,
    availability_window,
    iso_week_key,
    preferred_window,
)

PREFERENCE_WEIGHT = 1  # λ1：1 分钟偏好偏差 ≈ 1 分钟通勤


@dataclass(frozen=True)
class StudentSpec:
    """建模只需要这几样，不依赖 ORM，方便单测直接构造。"""

    id: int
    name: str
    duration: int
    availability: dict | None = None
    # 学员"偏好星期"（1=周一…7=周日）。与 availability 的硬性可上课日取交集；
    # 两者都为空表示不限。
    preferred_weekdays: list[int] | None = None


def effective_allowed_days(spec: StudentSpec) -> set[int] | None:
    """把「硬性可上课日」和「偏好星期」合起来：有交集就用交集，否则空集。"""
    hard = allowed_weekdays(spec.availability)
    pref = {int(d) for d in (spec.preferred_weekdays or [])} or None
    if hard is None:
        return pref
    if pref is None:
        return hard
    return hard & pref


@dataclass
class Precheck:
    student_id: int | None
    student_name: str | None
    reason: str


@dataclass
class ModelBundle:
    model: cp_model.CpModel
    y: dict[tuple[int, int], cp_model.Variable]
    st: dict[tuple[int, int], cp_model.Variable]
    arc: dict[tuple[int, int, int], cp_model.Variable]
    students: list[StudentSpec]
    days: list[date]
    travel: list[list[int]]
    horizon: int
    work_start_minute: int
    return_to_depot: bool
    travel_terms: list = field(default_factory=list)


def precheck(
    students: list[StudentSpec],
    days: list[date],
    *,
    weekly_freq: int,
    daily_max_minutes: int,
    work_start_minute: int,
    work_end_minute: int,
) -> list[Precheck]:
    """建模前先做"人的常识"检查，避免把明显无解的情况丢给求解器。

    这样即使 CP-SAT 说 infeasible，我们也能给出人能读懂的原因；
    而且省掉一次昂贵求解。
    """
    reasons: list[Precheck] = []
    weekdays = {day.isoweekday() for day in days}

    for spec in students:
        if spec.duration not in DURATIONS:
            reasons.append(
                Precheck(spec.id, spec.name, f"课时 {spec.duration} 分钟不在 60/90/120 档位内")
            )
            continue

        if spec.duration > daily_max_minutes:
            reasons.append(
                Precheck(
                    spec.id,
                    spec.name,
                    f"单节课 {spec.duration} 分钟超过教练每日上限 {daily_max_minutes} 分钟",
                )
            )

        allowed = effective_allowed_days(spec)
        usable_days = [day for day in days if allowed is None or day.isoweekday() in allowed]
        if not usable_days:
            reasons.append(
                Precheck(
                    spec.id,
                    spec.name,
                    f"允许上课的星期 {sorted(allowed or [])} 与排课周期 "
                    f"{sorted(weekdays)} 没有交集",
                )
            )
            continue

        window = availability_window(spec.availability)
        if window is not None and (window[1] - window[0]) < spec.duration:
            reasons.append(
                Precheck(
                    spec.id,
                    spec.name,
                    f"允许时段只有 {window[1] - window[0]} 分钟，"
                    f"放不下一节 {spec.duration} 分钟的课",
                )
            )

        if weekly_freq > len(usable_days):
            reasons.append(
                Precheck(
                    spec.id,
                    spec.name,
                    f"每周需要 {weekly_freq} 节，但周期内只有 {len(usable_days)} 个可上课日",
                )
            )

    return reasons


def build_model(
    students: list[StudentSpec],
    days: list[date],
    travel: list[list[int]],
    *,
    work_start_minute: int,
    work_end_minute: int,
    daily_max_minutes: int,
    daily_lesson_limit: int,
    weekly_freq: int,
    return_to_depot: bool = True,
) -> ModelBundle:
    """建模型。调用前必须先跑 precheck()，否则边界情况会表现成"莫名 infeasible"。"""
    model = cp_model.CpModel()
    n = len(students)
    n_days = len(days)
    horizon = work_end_minute - work_start_minute

    y: dict[tuple[int, int], cp_model.Variable] = {}
    st: dict[tuple[int, int], cp_model.Variable] = {}
    arc: dict[tuple[int, int, int], cp_model.Variable] = {}
    travel_terms: list = []
    penalty_terms: list = []

    # 按 ISO 周分组，供 H6 使用
    weeks: dict[tuple[int, int], list[int]] = {}
    for d, day in enumerate(days):
        weeks.setdefault(iso_week_key(day), []).append(d)
    # 只有"整周都在周期内"的周才要求恰好 weekly_freq 节；
    # 被周期截断的周只能给上限，否则跨月排课会永远无解。
    full_weeks = {key for key, week_days in weeks.items() if len(week_days) == 7}

    for si, spec in enumerate(students):
        allowed = effective_allowed_days(spec)
        window = availability_window(spec.availability)
        lower_abs, upper_abs = window if window else (work_start_minute, work_end_minute)
        lower = max(0, lower_abs - work_start_minute)
        upper = min(horizon, upper_abs - work_start_minute) - spec.duration
        upper = max(lower, upper)

        pref = preferred_window(spec.availability)
        pref_start = max(0, pref[0] - work_start_minute) if pref else None
        pref_end = min(horizon, pref[1] - work_start_minute) if pref else None

        for d in range(n_days):
            busy = model.NewBoolVar(f"y_{si}_{d}")
            # 注意：st 的下界必须是 0 而不是 lower。
            # 因为"没课"时要把 st 钉成 0，如果域从 lower（比如 18:00 对应的 600）开始，
            # 0 就不在域里，每天都会直接不可行 —— 这个坑排查起来非常费劲。
            start = model.NewIntVar(0, upper, f"st_{si}_{d}")
            y[(si, d)] = busy
            st[(si, d)] = start

            model.Add(start >= lower).OnlyEnforceIf(busy)
            model.Add(start == 0).OnlyEnforceIf(busy.Not())
            if allowed is not None and days[d].isoweekday() not in allowed:
                model.Add(busy == 0)

            if pref_start is not None and pref_end is not None:
                early = model.NewIntVar(0, horizon, f"early_{si}_{d}")
                late = model.NewIntVar(0, horizon, f"late_{si}_{d}")
                model.Add(early >= pref_start - start).OnlyEnforceIf(busy)
                model.Add(late >= start + spec.duration - pref_end).OnlyEnforceIf(busy)
                model.Add(early == 0).OnlyEnforceIf(busy.Not())
                model.Add(late == 0).OnlyEnforceIf(busy.Not())
                penalty_terms.extend([early, late])

        if not full_weeks:
            # 周期不足一整周（比如只排 3 天）：把整个周期当成"一周"，
            # 必须排够 min(freq, 可上课天数) 节。
            # 早期写成"零碎周只给上限"，于是最小化通勤的最优解就是"一节都不排"。
            usable = [
                d for d in range(n_days) if allowed is None or days[d].isoweekday() in allowed
            ]
            target = min(weekly_freq, len(usable))
            if target > 0:
                model.Add(sum(y[(si, d)] for d in range(n_days)) == target)
            else:
                model.Add(sum(y[(si, d)] for d in range(n_days)) == 0)
        else:
            for week_key, week_days in weeks.items():
                lessons_this_week = sum(y[(si, d)] for d in week_days)
                if week_key in full_weeks:
                    # 手册："每名学员每周默认 1 次"——整周内必须排够，不是"最多"
                    model.Add(lessons_this_week == weekly_freq)
                else:
                    model.Add(lessons_this_week <= weekly_freq)

    # H7：每日教学分钟数上限（不含通勤）。
    # "每人每天最多 1 节"由 y 是 BoolVar 天然保证，不需要额外约束。
    for d in range(n_days):
        model.Add(sum(y[(si, d)] * students[si].duration for si in range(n)) <= daily_max_minutes)

    # H2 + H5：每天一条回路，串起当天所有有课的学员
    for d in range(n_days):
        total_lessons = sum(y[(si, d)] for si in range(n))
        day_arcs = []
        for i in range(n + 1):
            for j in range(n + 1):
                if i == j:
                    lit = model.NewBoolVar(f"loop_{d}_{i}")
                    day_arcs.append((i, i, lit))
                    if i == 0:
                        # 当天没课：出发地自环；有课：出发地必须进入回路
                        model.Add(total_lessons == 0).OnlyEnforceIf(lit)
                        model.Add(total_lessons >= 1).OnlyEnforceIf(lit.Not())
                    else:
                        model.Add(lit + y[(i - 1, d)] == 1)
                    continue

                lit = model.NewBoolVar(f"arc_{d}_{i}_{j}")
                day_arcs.append((i, j, lit))
                arc[(d, i, j)] = lit

                # 只有两端都"在回路里"这条弧才可能被选中
                if i == 0:
                    model.AddImplication(lit, y[(j - 1, d)])
                elif j == 0:
                    model.AddImplication(lit, y[(i - 1, d)])
                else:
                    model.AddImplication(lit, y[(i - 1, d)])
                    model.AddImplication(lit, y[(j - 1, d)])

                # 时间推进
                if i == 0:
                    model.Add(st[(j - 1, d)] >= travel[0][j]).OnlyEnforceIf(lit)
                elif j == 0:
                    # 回程只计入成本，不要求在工作窗内结束：
                    # work_end 的语义是"最后一节课上完"，教练开回家不算工时。
                    # 早期写成 st + dur + travel <= H，导致远郊学员永远排不进去。
                    pass
                else:
                    model.Add(
                        st[(j - 1, d)] >= st[(i - 1, d)] + students[i - 1].duration + travel[i][j]
                    ).OnlyEnforceIf(lit)

        model.AddCircuit(day_arcs)

    for (_d, i, j), lit in arc.items():
        if j == 0 and not return_to_depot:
            continue  # 回程不计成本
        travel_terms.append(travel[i][j] * lit)

    model.Minimize(sum(travel_terms) + PREFERENCE_WEIGHT * sum(penalty_terms))

    return ModelBundle(
        model=model,
        y=y,
        st=st,
        arc=arc,
        students=students,
        days=days,
        travel=travel,
        horizon=horizon,
        work_start_minute=work_start_minute,
        return_to_depot=return_to_depot,
        travel_terms=travel_terms,
    )
