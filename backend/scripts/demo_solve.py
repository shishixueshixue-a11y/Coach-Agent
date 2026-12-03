"""排课 Demo：给指定学员排一周课，打印课表 + 目标值 + 独立校验结果。

用法：
    python -m scripts.demo_solve                      # 6 名学员 / 下周一~周日
    python -m scripts.demo_solve --students 3 --days 5
    python -m scripts.demo_solve --fuzz 20            # 随机 20 组，跑校验器
"""

from __future__ import annotations

import argparse
import random
from datetime import date, timedelta

from app.db.session import SessionLocal
from app.models import Coach, Student
from app.models.enums import StudentStatus
from app.scheduling.service import solve_and_persist
from app.scheduling.solver import next_week_range
from app.scheduling.timeutil import minutes_to_hhmm
from app.scheduling.types import SolveRequest


def render(result, coach) -> None:  # noqa: ANN001
    print(
        f"\n[结果] status={result.status} 目标值={result.objective_value} "
        f"总通勤={result.total_travel_minutes} 分钟 偏好偏差={result.preference_penalty} "
        f"耗时={result.solve_seconds:.2f}s"
    )

    if result.status == "infeasible" or result.status == "timeout":
        for item in result.infeasible:
            who = item.student_name or "整体"
            print(f"  !! {who}：{item.reason}")
        return

    for plan in result.days:
        if not plan.stops:
            continue
        weekday = "一二三四五六日"[plan.date.weekday()]
        print(f"\n  {plan.date} 周{weekday}  当天通勤 {plan.travel_minutes} 分钟")
        for stop in plan.stops:
            start = minutes_to_hhmm(stop.start_minute, coach.work_start)
            end = minutes_to_hhmm(stop.end_minute, coach.work_start)
            print(f"    {start}-{end}  {stop.student_name}（{stop.duration_minutes} 分钟）")


def run_once(db, args) -> tuple[int, float]:  # noqa: ANN001
    coach = db.query(Coach).order_by(Coach.id).first()
    if coach is None:
        raise SystemExit("库里没有教练，先跑 python -m scripts.seed")

    students = (
        db.query(Student)
        .filter(Student.coach_id == coach.id, Student.status == StudentStatus.ACTIVE)
        .order_by(Student.id)
        .limit(args.students)
        .all()
    )
    if not students:
        raise SystemExit("没有活跃学员")

    start = date.fromisoformat(args.start) if args.start else next_week_range(date.today())[0]
    end = start + timedelta(days=args.days - 1)

    request = SolveRequest(
        coach_id=coach.id,
        start_date=start,
        end_date=end,
        student_ids=[s.id for s in students],
        weekly_freq=args.weekly_freq,
        seed=args.seed,
        max_seconds=args.max_seconds,
    )

    schedule, result, violations = solve_and_persist(db, request)

    print(
        f"\n[request] {len(students)} 名学员，{start} ~ {end}，每周 {args.weekly_freq} 节，"
        f"schedule_id={schedule.id}"
    )
    render(result, coach)
    if violations:
        print("\n[validator] 发现违规：")
        for item in violations:
            print(f"  - {item}")
    else:
        print("\n[validator] 全部通过（H1–H8 独立重算一致）")
    return schedule.id, result.solve_seconds


def main() -> int:
    parser = argparse.ArgumentParser(description="排课 Demo")
    parser.add_argument("--students", type=int, default=6)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--weekly-freq", type=int, default=1)
    parser.add_argument("--start", type=str, default=None, help="YYYY-MM-DD，默认下周一")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-seconds", type=float, default=30.0)
    parser.add_argument("--fuzz", type=int, default=0, help="随机跑 N 组并统计校验通过数")
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.fuzz:
            return run_fuzz(db, args)

        schedule_id, seconds = run_once(db, args)
        print(f"\n[db] 已写入 schedules 表，id={schedule_id}（未生成 lessons，等教练确认）")
        if seconds > 30:
            print("[warn] 求解超过 30 秒")
        return 0


def run_fuzz(db, args) -> int:  # noqa: ANN001
    """随机参数跑 N 组：只要求解成功就必须通过独立校验。"""
    coach = db.query(Coach).order_by(Coach.id).first()
    students = (
        db.query(Student)
        .filter(Student.coach_id == coach.id, Student.status == StudentStatus.ACTIVE)
        .all()
    )
    rng = random.Random(args.seed)
    passed = 0
    infeasible = 0
    total_seconds = 0.0

    for trial in range(args.fuzz):
        count = rng.randint(1, len(students))
        picked = rng.sample(students, count)
        start = date.today() + timedelta(days=rng.randint(0, 14))
        days = rng.choice([3, 5, 7])
        request = SolveRequest(
            coach_id=coach.id,
            start_date=start,
            end_date=start + timedelta(days=days - 1),
            student_ids=[s.id for s in picked],
            weekly_freq=rng.choice([1, 1, 2]),
            seed=args.seed + trial,
            max_seconds=10.0,
        )
        try:
            _schedule, result, violations = solve_and_persist(db, request)
        except ValueError as exc:
            print(f"[fuzz {trial}] 参数不可解（跳过）：{exc}")
            continue

        total_seconds += result.solve_seconds
        if result.status in {"optimal", "feasible"}:
            if violations:
                print(f"[fuzz {trial}] FAIL：{violations[:3]}")
            else:
                passed += 1
        else:
            # 合法无解也是正确行为（比如每周 2 节但只有 1 个可上课日），
            # 只要给出了原因就算通过，不能当失败。
            assert result.infeasible, "判无解却没给原因"
            infeasible += 1

    print(
        f"\n[validator] {passed} 组有解且全部通过校验；"
        f"{infeasible} 组判无解（均给了原因）；共 {args.fuzz} 组，"
        f"总求解 {total_seconds:.2f}s"
    )
    return 0 if passed + infeasible == args.fuzz else 1


if __name__ == "__main__":
    raise SystemExit(main())
