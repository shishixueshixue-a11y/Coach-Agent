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
    availability_window,
    iso_week_key,
    merged_allowed_days,
    preferred_window,
)
from app.scheduling.types import FixedLesson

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
    return merged_allowed_days(spec.availability, spec.preferred_weekdays)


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


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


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
        if window is not None:
            # 只看"学员窗口本身的长度"不够：窗口可能在教练上班时间之外，
            # 交集放不下同样排不出来，必须在进求解器之前说清楚。
            usable_start = max(window[0], work_start_minute)
            usable_end = min(window[1], work_end_minute)
            if usable_end - usable_start < spec.duration:
                if usable_end <= usable_start:
                    reason = (
                        f"允许时段 {_hhmm(window[0])}-{_hhmm(window[1])} 与教练工作时间 "
                        f"{_hhmm(work_start_minute)}-{_hhmm(work_end_minute)} 没有交集"
                    )
                else:
                    reason = (
                        f"允许时段 {_hhmm(window[0])}-{_hhmm(window[1])} 与工作时间的交集只有 "
                        f"{usable_end - usable_start} 分钟，放不下一节 {spec.duration} 分钟的课"
                    )
                reasons.append(Precheck(spec.id, spec.name, reason))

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
    fixed: list[FixedLesson] | None = None,
) -> ModelBundle:
    """建模型。调用前必须先跑 precheck()，否则边界情况会表现成"莫名 infeasible"。

    fixed 是周期内已经存在的课程：它们不参与决策，但必须占住时间，
    否则"再排一周"会排出和现有课重叠的方案，确认时才 409。
    """
    model = cp_model.CpModel()
    n = len(students)
    n_days = len(days)
    horizon = work_end_minute - work_start_minute
    fixed = fixed or []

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
        if window:
            lower_abs = max(window[0], work_start_minute)
            upper_abs = min(window[1], work_end_minute)
        else:
            lower_abs, upper_abs = work_start_minute, work_end_minute
        lower = max(0, lower_abs - work_start_minute)
        upper = min(horizon, upper_abs - work_start_minute) - spec.duration
        # 窗口放不下一节课：这个学员每天都不能排，而不是把上界抬到 lower
        # 后在窗口外排（那会同时违反 H4 与学员可用时段）。
        window_ok = upper >= lower
        if not window_ok:
            upper = 0

        # 软偏好只影响目标函数，绝不能把模型变成 infeasible：
        # 先把偏好窗口投影到工作窗内，early/late 的惩罚就不会溢出变量域。
        pref = preferred_window(spec.availability)
        pref_start: int | None = None
        pref_end: int | None = None
        if pref:
            pref_start = min(max(0, pref[0] - work_start_minute), horizon)
            pref_end = min(max(0, pref[1] - work_start_minute), horizon)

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
            # H4：课程必须在上完班的时刻之前结束（回程不算工时）。
            model.Add(start + spec.duration <= horizon).OnlyEnforceIf(busy)
            if not window_ok:
                model.Add(busy == 0)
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
    # 已有课程也要计入上限，否则求解器按"新排的课"算 H7、写入口按
    # "已有 + 新排"算 H7，确认时会出现 409。
    fixed_minutes = [0] * n_days
    for item in fixed:
        if 0 <= item.day_index < n_days and item.buffered:
            fixed_minutes[item.day_index] += max(0, item.end_minute - item.start_minute)
    for d in range(n_days):
        model.Add(
            sum(y[(si, d)] * students[si].duration for si in range(n))
            + fixed_minutes[d]
            <= daily_max_minutes
        )

    # 已有课程（手工排的、上一轮已确认的）是不可移动的占用：
    # 新课程要么在它之前结束并留出通勤，要么在它之后开始并留出通勤。
    # 没有这一层，第二次排同一段时间会生成"看着可行、确认时 409"的方案。
    for f in fixed:
        if not (0 <= f.day_index < n_days):
            continue
        for si, spec in enumerate(students):
            busy = y[(si, f.day_index)]
            start = st[(si, f.day_index)]
            before = model.NewBoolVar(f"fixed_before_{si}_{f.day_index}_{f.start_minute}")
            after = model.NewBoolVar(f"fixed_after_{si}_{f.day_index}_{f.start_minute}")
            model.AddBoolOr([before, after]).OnlyEnforceIf(busy)

            before_limit = f.start_minute
            after_limit = f.end_minute
            if f.buffered and f.node >= 0:
                before_limit -= travel[si + 1][f.node]
                after_limit += travel[f.node][si + 1]
            model.Add(start + spec.duration <= before_limit).OnlyEnforceIf([busy, before])
            model.Add(start >= after_limit).OnlyEnforceIf([busy, after])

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
