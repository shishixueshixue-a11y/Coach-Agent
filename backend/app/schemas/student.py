"""学员的请求/响应模型。

请求模型做"形状"校验（必填、类型）；业务规则（手机号号段、状态流转）
一律留在 service —— 否则同一套规则要在 API 和脚本里各写一遍。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StudentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    phone: str
    address: str = Field(min_length=1, max_length=255)
    city: str | None = None
    purchased_minutes: int = Field(default=0, ge=0)
    preferred_duration: int | None = None
    preferred_weekdays: list[int] | None = None
    time_preference_hard: str | None = None
    time_preference_soft: str | None = None
    note: str | None = None
    lng: float | None = None
    lat: float | None = None


class StudentUpdate(BaseModel):
    # extra="forbid"：写错字段名要立刻报错，而不是被静默忽略
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    phone: str | None = None
    address: str | None = None
    city: str | None = None
    preferred_duration: int | None = None
    preferred_weekdays: list[int] | None = None
    time_preference_hard: str | None = None
    time_preference_soft: str | None = None
    note: str | None = None


class StudentStatusUpdate(BaseModel):
    status: str


class AdjustMinutesRequest(BaseModel):
    """手工修正课时。reason 必填是刻意的：没有原因就不许改账。"""

    driving_delta: int = 0
    work_delta: int = 0
    reason: str = Field(min_length=1, max_length=255)


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    coach_id: int
    name: str
    phone: str
    address: str
    city: str | None
    lng: float | None
    lat: float | None
    status: str
    purchased_minutes: int
    driving_minutes: int
    work_minutes: int
    preferred_duration: int | None
    preferred_weekdays: list[int] | None
    time_preference_hard: str | None
    time_preference_soft: str | None
    note: str | None
