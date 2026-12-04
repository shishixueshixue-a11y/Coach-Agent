"""求解器的入参 / 出参结构。

刻意不用 Pydantic：这一层不该依赖 HTTP。API 层自己定义 schema 再转成这些 dataclass，
CLI 直接构造 —— 两边共用同一份"真相"。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

SolveStatus = Literal["optimal", "feasible", "infeasible", "timeout"]


@dataclass(frozen=True)
class SolveRequest:
    coach_id: int
    start_date: date
    end_date: date
    student_ids: list[int]
    weekly_freq: int = 1
    daily_max_minutes: int | None = None
    daily_lesson_limit: int = 1
    default_duration: int = 90
    seed: int = 42
    max_seconds: float = 30.0
    return_to_depot: bool = True


@dataclass
class RouteStop:
    student_id: int
    student_name: str
    start_minute: int  # 相对教练上班时间（08:00 = 0）
    duration_minutes: int

    @property
    def end_minute(self) -> int:
        return self.start_minute + self.duration_minutes


@dataclass(frozen=True)
class FixedLesson:
    """排课周期内已经存在的课程，作为不可移动的占用参与建模。

    start/end 是相对教练上班时间的分钟数；node 是通勤矩阵里的下标
    （-1 表示没有坐标/个人事务，不产生通勤缓冲）。
    """

    day_index: int
    start_minute: int
    end_minute: int
    node: int = -1
    buffered: bool = True


@dataclass
class DayPlan:
    date: date
    stops: list[RouteStop] = field(default_factory=list)
    travel_minutes: int = 0


@dataclass
class InfeasibleReason:
    student_id: int | None
    student_name: str | None
    reason: str


@dataclass
class SolveResult:
    status: SolveStatus
    objective_value: int | None = None
    total_travel_minutes: int | None = None
    preference_penalty: int | None = None
    days: list[DayPlan] = field(default_factory=list)
    infeasible: list[InfeasibleReason] = field(default_factory=list)
    solve_seconds: float = 0.0

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "objective_value": self.objective_value,
            "total_travel_minutes": self.total_travel_minutes,
            "preference_penalty": self.preference_penalty,
            "solve_seconds": round(self.solve_seconds, 3),
            "days": [
                {
                    "date": day.date.isoformat(),
                    "travel_minutes": day.travel_minutes,
                    "stops": [
                        {
                            "student_id": stop.student_id,
                            "student_name": stop.student_name,
                            "start_minute": stop.start_minute,
                            "end_minute": stop.end_minute,
                            "duration_minutes": stop.duration_minutes,
                        }
                        for stop in day.stops
                    ],
                }
                for day in self.days
            ],
            "infeasible": [
                {
                    "student_id": item.student_id,
                    "student_name": item.student_name,
                    "reason": item.reason,
                }
                for item in self.infeasible
            ],
        }
