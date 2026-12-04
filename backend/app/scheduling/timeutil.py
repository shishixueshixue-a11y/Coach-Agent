"""时间解析与工作窗换算。

求解器内部统一用"相对分钟"：08:00 记 0，20:00 记 720。
好处是 CP-SAT 里全是整数，不用跟 datetime 打交道；输出时再加回基准。
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta


def parse_hhmm(value: str) -> int:
    """'08:30' → 510 分钟（当天 0 点起算）。"""
    hour, minute = value.strip().split(":")
    return int(hour) * 60 + int(minute)


def time_to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def minutes_to_hhmm(minutes: int, base: time) -> str:
    """相对分钟 → 'HH:MM'（基准是教练上班时间）。"""
    absolute = time_to_minutes(base) + minutes
    return f"{absolute // 60:02d}:{absolute % 60:02d}"


def iso_week_key(day: date) -> tuple[int, int]:
    iso = day.isocalendar()
    return iso.year, iso.week


def date_range(start: date, end: date) -> list[date]:
    """闭区间展开，最多 31 天（防止一次排三个月）。"""
    if end < start:
        raise ValueError("结束日期不能早于开始日期")
    days = (end - start).days + 1
    if days > 31:
        raise ValueError(f"排课周期最多 31 天，当前 {days} 天")
    return [start + timedelta(days=i) for i in range(days)]


def availability_window(availability: dict | None) -> tuple[int, int] | None:
    """从 availability 里取"允许时段"，返回相对上班时间的 [起, 止] 分钟。"""
    if not availability:
        return None
    window = availability.get("allowed_window")
    if not window or len(window) != 2:
        return None
    return parse_hhmm(window[0]), parse_hhmm(window[1])


def preferred_window(availability: dict | None) -> tuple[int, int] | None:
    if not availability:
        return None
    window = availability.get("preferred_window")
    if not window or len(window) != 2:
        return None
    return parse_hhmm(window[0]), parse_hhmm(window[1])


def allowed_weekdays(availability: dict | None) -> set[int] | None:
    """允许的星期（ISO：周一=1）。None 表示不限。"""
    if not availability:
        return None
    days = availability.get("allowed_days")
    if not days:
        return None
    return {int(day) for day in days}


def merged_allowed_days(
    availability: dict | None, preferred_weekdays: list[int] | None
) -> set[int] | None:
    """「硬性可上课日」与「偏好星期」取交集；两边都为空表示不限。

    智能排课和手动建课必须用同一口径，否则会出现"求解器说周三不行、
    手动却能排进周三"的矛盾。
    """
    hard = allowed_weekdays(availability)
    preferred = {int(day) for day in (preferred_weekdays or [])} or None
    if hard is None:
        return preferred
    if preferred is None:
        return hard
    return hard & preferred


def now_minutes(base: datetime) -> int:  # pragma: no cover - 辅助函数
    return base.hour * 60 + base.minute
