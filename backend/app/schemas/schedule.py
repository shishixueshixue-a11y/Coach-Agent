"""排课接口的请求 / 响应模型。"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class ScheduleSolveIn(BaseModel):
    start_date: date
    end_date: date
    student_ids: list[int] = Field(min_length=1, max_length=20)
    weekly_freq: int = Field(default=1, ge=1, le=5)
    daily_max_minutes: int | None = Field(default=None, ge=60, le=720)
    default_duration: int = 90
    seed: int = 42
    max_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    return_to_depot: bool = True


class ScheduleSolveOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    schedule_id: int
    status: str
    objective_value: int | None
    total_travel_minutes: int | None
    preference_penalty: int | None
    solve_seconds: float
    days: list[dict]
    infeasible: list[dict]
    violations: list[str]
