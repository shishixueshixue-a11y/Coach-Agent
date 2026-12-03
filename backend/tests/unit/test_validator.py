"""校验器测试：故意造出错误方案，确认 H1–H8 能被独立抓出来。

这是"防止求解器自证清白"的关键测试：如果校验器跟模型犯同样的错，
这里就应该是绿的——所以每条违规都用了与建模不同的构造方式。

周期固定为完整一周（周一到周日），因为"整周必须排够 weekly_freq 节"
这条规则只在完整周生效，用单日周期测不出来。
"""

from __future__ import annotations

from datetime import date, timedelta

from app.scheduling.model import StudentSpec
from app.scheduling.types import DayPlan, RouteStop, SolveRequest, SolveResult
from app.scheduling.validator import validate

DAY = date(2027, 3, 1)  # 周一
WEEK = [DAY + timedelta(days=i) for i in range(7)]
SPECS = [
    StudentSpec(id=1, name="甲", duration=60),
    StudentSpec(id=2, name="乙", duration=90),
]
# 0=出发地, 1=甲, 2=乙
MATRIX = [
    [0, 20, 40],
    [20, 0, 30],
    [40, 30, 0],
]
REQUEST = SolveRequest(
    coach_id=1, start_date=DAY, end_date=WEEK[-1], student_ids=[1, 2], weekly_freq=1
)


def validate_result(result: SolveResult) -> list[str]:
    return validate(
        REQUEST,
        SPECS,
        WEEK,
        MATRIX,
        result,
        work_start_minute=480,
        work_end_minute=1200,
        weekly_freq=1,
        daily_max_minutes=480,
        return_to_depot=True,
    )


def make_valid_result() -> SolveResult:
    # 出发地→甲(20) → 30 分钟通勤 → 乙 → 回程 40 = 90 分钟；其余 6 天没课
    days = [DayPlan(date=day) for day in WEEK]
    days[0].stops = [RouteStop(1, "甲", 20, 60), RouteStop(2, "乙", 110, 90)]
    days[0].travel_minutes = 90
    return SolveResult(
        status="optimal",
        objective_value=90,
        total_travel_minutes=90,
        preference_penalty=0,
        days=days,
    )


def test_valid_result_passes() -> None:
    assert validate_result(make_valid_result()) == []


def test_overlap_is_detected() -> None:
    result = make_valid_result()
    result.days[0].stops[1].start_minute = 60  # 甲还没结束
    violations = validate_result(result)
    assert any("重叠" in item for item in violations)


def test_insufficient_travel_buffer_is_detected() -> None:
    result = make_valid_result()
    # 甲 20 开始、80 结束，乙原本 110 开始；改成 90 就只剩 10 分钟通勤（需要 30）
    result.days[0].stops[1].start_minute = 90
    violations = validate_result(result)
    assert any("通勤" in item for item in violations)


def test_travel_total_mismatch_is_detected() -> None:
    result = make_valid_result()
    result.days[0].travel_minutes = 10
    violations = validate_result(result)
    assert any("逐段累加" in item for item in violations)


def test_wrong_duration_is_detected() -> None:
    result = make_valid_result()
    result.days[0].stops[0].duration_minutes = 75
    violations = validate_result(result)
    assert any("档位" in item for item in violations)


def test_missing_weekly_count_is_detected() -> None:
    """完整周内每人必须排够 weekly_freq 节；少排也算违规。"""
    result = make_valid_result()
    result.days[0].stops = [RouteStop(1, "甲", 20, 60)]
    result.days[0].travel_minutes = 40  # 去 20 + 回 20
    result.total_travel_minutes = 40
    result.objective_value = 40
    violations = validate_result(result)
    assert any("乙" in item and "0 节" in item for item in violations)


def test_outside_allowed_weekday_is_detected() -> None:
    specs = [StudentSpec(id=1, name="只周一", duration=60, availability={"allowed_days": [1]})]
    days = [DayPlan(date=day) for day in WEEK]
    days[1].stops = [RouteStop(1, "只周一", 20, 60)]  # 排到周二
    days[1].travel_minutes = 40
    result = SolveResult(
        status="optimal",
        objective_value=40,
        total_travel_minutes=40,
        preference_penalty=0,
        days=days,
    )

    violations = validate(
        REQUEST,
        specs,
        WEEK,
        [[0, 20], [20, 0]],
        result,
        work_start_minute=480,
        work_end_minute=1200,
        weekly_freq=1,
        daily_max_minutes=480,
        return_to_depot=True,
    )
    assert any("不是" in item and "允许上课日" in item for item in violations)
