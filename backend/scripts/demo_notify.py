"""Day 6 端到端演示：排课 → 教练确认 → 发通知 → 学员回执 → 状态确认。

用法：
    python -m scripts.demo_notify                 # 3 名学员，下周
    python -m scripts.demo_notify --reset         # 先清掉上次演示产生的数据
    python -m scripts.demo_notify --students 2 --receipt 2
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.models import Coach, Lesson, Notification, Schedule, Student
from app.models.enums import LessonSource, StudentStatus
from app.scheduling.service import confirm_schedule, solve_and_persist
from app.scheduling.solver import next_week_range
from app.scheduling.types import SolveRequest
from app.services.notification_service import confirm_by_lesson


def reset_demo_data(db) -> None:  # noqa: ANN001
    """只清"排课产生"的数据，不动手工建的课程与学员。"""
    db.execute(delete(Notification))
    db.execute(delete(Lesson).where(Lesson.source == LessonSource.SCHEDULE))
    db.execute(delete(Schedule))
    db.commit()
    print("[reset] 已清理：notifications 全部、排课生成的 lessons、schedules")


def main() -> int:
    parser = argparse.ArgumentParser(description="通知与确认闭环演示")
    parser.add_argument("--students", type=int, default=3)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--receipt", type=int, default=1, help="模拟回执几节课")
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()

    with SessionLocal() as db:
        coach = db.query(Coach).order_by(Coach.id).first()
        if coach is None:
            print("!! 库里没有教练，先跑 python -m scripts.seed")
            return 1

        if args.reset:
            reset_demo_data(db)

        students = (
            db.query(Student)
            .filter(Student.coach_id == coach.id, Student.status == StudentStatus.ACTIVE)
            .order_by(Student.id)
            .limit(args.students)
            .all()
        )
        if not students:
            print("!! 没有活跃学员")
            return 1

        start, end = next_week_range(date.today())
        request = SolveRequest(
            coach_id=coach.id,
            start_date=start,
            end_date=start + timedelta(days=args.days - 1),
            student_ids=[s.id for s in students],
            weekly_freq=1,
        )

        print(f"\n[1/4] 排课：{len(students)} 名学员，{request.start_date} ~ {request.end_date}")
        schedule, result, violations = solve_and_persist(db, request)
        print(
            f"      status={result.status} 目标值={result.objective_value} "
            f"总通勤={result.total_travel_minutes} 分钟 耗时={result.solve_seconds:.2f}s"
        )
        if violations:
            print(f"      !! 校验违规：{violations}")
        if result.status not in {"optimal", "feasible"}:
            for item in result.infeasible:
                print(f"      !! {item.student_name or '整体'}：{item.reason}")
            return 1

        print("\n[2/4] 教练确认排课方案（此时才生成课程、才发通知）")
        schedule, lessons, notifications = confirm_schedule(db, coach.id, schedule.id)
        print(f"      schedule={schedule.id} 状态={schedule.status}")
        print(f"      生成课程 {len(lessons)} 节，生成通知 {len(notifications)} 条")
        for item in notifications:
            print(f"      - 通知#{item.id} lesson={item.lesson_id} 状态={item.status}")

        print("\n[3/4] 模拟学员回执")
        confirmed = 0
        for lesson in lessons[: args.receipt]:
            notification = confirm_by_lesson(db, lesson.id)
            db.commit()
            confirmed += 1
            print(
                f"      lesson#{lesson.id}（{lesson.student.name if lesson.student else '-'}）"
                f" → {lesson.status}，回执时间 {notification.confirmed_at:%H:%M:%S}"
            )

        print("\n[4/4] 结果核对")
        rows = db.execute(
            select(Lesson.id, Lesson.status, Lesson.source).where(Lesson.schedule_id == schedule.id)
        ).fetchall()
        print(f"      本方案课程状态：{[(r[0], r[1]) for r in rows]}")
        sent = db.execute(
            select(Notification.id, Notification.status).where(
                Notification.lesson_id.in_([r[0] for r in rows])
            )
        ).fetchall()
        print(f"      通知状态：{[(r[0], r[1]) for r in sent]}")
        print(f"\n[完成] 已确认 {confirmed} 节；剩余待确认 {len(rows) - confirmed} 节")

        print("\n提示：短信内容已打印在上面的控制台，可复制 /confirm/<token> 链接在浏览器打开。")
        tokens = [(n.id, n.confirm_token) for n in notifications if n.confirm_token]
        if tokens:
            print(f"      示例链接：http://127.0.0.1:8000/confirm/{tokens[0][1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
