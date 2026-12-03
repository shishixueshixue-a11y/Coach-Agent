"""无解诊断：回答"到底是谁排不进去、为什么"。

做法是"逐个移除学员再求解"：
- 去掉某人之后变得可行 → 这个人就是冲突源，给出可读原因；
- 去掉谁都不行 → 说明是多人的约束叠加（例如 6 个人抢 2 个可行时段），
  这时给建议而不是硬编一个"责任人"。

比 CP-SAT 的 `sufficient_assumptions_for_infeasibility` 更直白，也更容易向教练解释；
代价是最多 6 次额外求解，只发生在"本来就无解"的路径上，可以接受。
"""

from __future__ import annotations

from datetime import date

from ortools.sat.python import cp_model

from app.scheduling.model import StudentSpec, build_model, precheck
from app.scheduling.types import InfeasibleReason

DIAGNOSE_SECONDS = 5.0


def _subset_matrix(matrix: list[list[int]], keep: list[int]) -> list[list[int]]:
    """保留 0 号节点与 keep 里的学员，重新拼一张子矩阵。"""
    idx = [0] + [i + 1 for i in keep]
    return [[matrix[a][b] for b in idx] for a in idx]


def _solve_subset(
    specs: list[StudentSpec],
    keep: list[int],
    days: list[date],
    matrix: list[list[int]],
    *,
    weekly_freq: int,
    daily_max_minutes: int,
    work_start_minute: int,
    work_end_minute: int,
    return_to_depot: bool,
) -> bool:
    subset = [specs[i] for i in keep]
    sub_matrix = _subset_matrix(matrix, keep)

    reasons = precheck(
        subset,
        days,
        weekly_freq=weekly_freq,
        daily_max_minutes=daily_max_minutes,
        work_start_minute=work_start_minute,
        work_end_minute=work_end_minute,
    )
    if reasons:
        return False

    bundle = build_model(
        subset,
        days,
        sub_matrix,
        work_start_minute=work_start_minute,
        work_end_minute=work_end_minute,
        daily_max_minutes=daily_max_minutes,
        daily_lesson_limit=1,
        weekly_freq=weekly_freq,
        return_to_depot=return_to_depot,
    )
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = DIAGNOSE_SECONDS
    solver.parameters.num_search_workers = 2
    status = solver.Solve(bundle.model)
    return status in (cp_model.OPTIMAL, cp_model.FEASIBLE)


def diagnose(
    specs: list[StudentSpec],
    days: list[date],
    matrix: list[list[int]],
    *,
    weekly_freq: int,
    daily_max_minutes: int,
    work_start_minute: int,
    work_end_minute: int,
    return_to_depot: bool,
) -> list[InfeasibleReason]:
    if len(specs) < 2:
        return []

    reasons: list[InfeasibleReason] = []
    for index, spec in enumerate(specs):
        keep = [i for i in range(len(specs)) if i != index]
        if _solve_subset(
            specs,
            keep,
            days,
            matrix,
            weekly_freq=weekly_freq,
            daily_max_minutes=daily_max_minutes,
            work_start_minute=work_start_minute,
            work_end_minute=work_end_minute,
            return_to_depot=return_to_depot,
        ):
            reasons.append(
                InfeasibleReason(
                    spec.id,
                    spec.name,
                    f"去掉「{spec.name}」后即可排出可行课表，说明它的时间窗/偏好与其他人冲突",
                )
            )

    return reasons
