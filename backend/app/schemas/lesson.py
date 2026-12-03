"""课程的请求/响应模型。"""

from __future__ import annotations

from datetime import date as date_type
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LessonCreate(BaseModel):
    student_id: int | None = None
    type: Literal["lesson", "event"] = "lesson"
    start_at: datetime
    end_at: datetime
    duration_minutes: int
    address: str | None = None
    lng: float | None = None
    lat: float | None = None


class LessonUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: int | None = None
    type: Literal["lesson", "event"] | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    duration_minutes: int | None = None
    address: str | None = None
    lng: float | None = None
    lat: float | None = None


class LessonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    coach_id: int
    student_id: int | None
    student_name: str | None = None
    type: str
    date: date_type
    start_at: datetime
    end_at: datetime
    duration_minutes: int = Field(description="只能是 60 / 90 / 120")
    address: str | None
    status: str
    completed_at: datetime | None
