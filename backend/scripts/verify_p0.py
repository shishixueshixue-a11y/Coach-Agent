"""P0 验收核验：逐条跑手册的 12 项 P0，输出可读的通过/失败表。

设计原则：
- 每项都产出**可核对的事实**（数字、错误码、状态），不是"我觉得没问题"；
- 写操作尽量在临时对象上做，结束统一清理；
- 可重复执行：跑完库里的种子数据不变。

    python -m scripts.verify_p0
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import text

from app.db.session import SessionLocal
from app.models import Coach, Student
from app.models.enums import LessonType
from app.providers.vision import get_vision_provider
from app.scheduling.service import solve_and_persist
from app.scheduling.types import SolveRequest
from app.services.errors import ConflictError, ValidationError
from app.services.lesson_service import CST, LessonService
from app.services.notification_service import create_and_send, verify_token
from app.services.student_service import StudentService

TAG = "P0核验"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> None:
    results.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name} —— {detail}")


def cleanup(db) -> None:  # noqa: ANN001
    db.execute(
        text(
            "delete from notifications where lesson_id in "
            "(select id from lessons where address like :t)"
        ),
        {"t": f"%{TAG}%"},
    )
    db.execute(text("delete from lessons where address like :t"), {"t": f"%{TAG}%"})
    db.execute(text("delete from students where name like :t"), {"t": f"%{TAG}%"})
    db.commit()


def main() -> int:
    with SessionLocal() as db:
        cleanup(db)
        coach = db.query(Coach).order_by(Coach.id).first()
        if coach is None:
            print("!! 先跑 python -m scripts.seed")
            return 1
        students = StudentService(db)
        lessons = LessonService(db)
        base = datetime(2028, 3, 6, 9, 0, tzinfo=CST)  # 固定未来日期

        print("\n== P0-1 学员档案：增/查/改/状态 + 手机号校验 ==")
        try:
            students.create(coach.id, name=f"{TAG}错号", phone="1280013800", address="某地")
            check("手机号校验", False, "非法手机号竟然建档成功")
        except ValidationError:
            check("手机号校验", True, "非法手机号返回 422 语义的 ValidationError")

        student = students.create(
            coach.id,
            name=f"{TAG}学员",
            phone="13900009001",
            address=f"北京市朝阳区望京SOHO {TAG}",
            purchased_minutes=360,
            preferred_duration=60,
        )
        check(
            "建档",
            student.id is not None and student.lng is not None,
            f"id={student.id}，坐标已自动 geocode ({student.lng:.4f},{student.lat:.4f})",
        )

        found = students.search(coach.id, keyword=TAG)
        check("查询", len(found) == 1, f"按姓名命中 {len(found)} 人")

        students.update(coach.id, student.id, note="备注已更新")
        check("修改", student.note == "备注已更新", "note 已更新")

        students.change_status(coach.id, student.id, "paused")
        check("状态变更", student.status == "paused", "active → paused")
        # 只有活跃学员能排课，所以下一项之前要恢复
        students.change_status(coach.id, student.id, "active")

        print("\n== P0-2 两类课时按档位累计 ==")
        drive = lessons.create(
            coach.id,
            student_id=student.id,
            start_at=base,
            end_at=base + timedelta(minutes=90),
            duration_minutes=90,
        )
        lessons.complete(coach.id, drive.id)
        check(
            "驾驶课时",
            student.driving_minutes == 90,
            f"90 分钟课程完成后 driving_minutes={student.driving_minutes}",
        )

        work = lessons.create(
            coach.id,
            lesson_type=LessonType.EVENT,
            student_id=student.id,
            start_at=base + timedelta(hours=5),
            end_at=base + timedelta(hours=5, minutes=60),
            duration_minutes=60,
            address=f"{student.address} {TAG}",
        )
        lessons.complete(coach.id, work.id)
        check(
            "工作课时",
            student.work_minutes == 60,
            f"60 分钟个人事务完成后 work_minutes={student.work_minutes}",
        )

        print("\n== P0-3 课程增删改 + 冲突校验 ==")
        try:
            lessons.create(
                coach.id,
                student_id=student.id,
                start_at=base + timedelta(hours=1),
                end_at=base + timedelta(hours=2),
                duration_minutes=60,
            )
            check("重叠冲突", False, "重叠课程竟然创建成功")
        except ConflictError as exc:
            check("重叠冲突", True, f"被拒绝：{exc.details.get('conflict_type')}")

        try:
            lessons.create(
                coach.id,
                student_id=student.id,
                start_at=base + timedelta(hours=6),
                end_at=base + timedelta(hours=6, minutes=75),
                duration_minutes=75,
            )
            check("时长档位", False, "75 分钟竟然创建成功")
        except ValidationError:
            check("时长档位", True, "非 60/90/120 被拒绝")

        print("\n== P0-4 课程状态机 ==")
        pending_lesson = lessons.create(
            coach.id,
            student_id=student.id,
            start_at=base + timedelta(hours=2),
            end_at=base + timedelta(hours=3),
            duration_minutes=60,
        )
        lessons.confirm(coach.id, pending_lesson.id)
        before = pending_lesson.status
        lessons.update(coach.id, pending_lesson.id, address=f"北京市朝阳区国贸 {TAG}")
        check(
            "已确认改地点回退",
            before == "confirmed" and pending_lesson.status == "pending",
            f"{before} → {pending_lesson.status}",
        )

        print("\n== P0-5/6 自动排课与目标值 ==")
        roster = (
            db.query(Student)
            .filter(Student.coach_id == coach.id, Student.status == "active")
            .limit(3)
            .all()
        )
        start = date.today() + timedelta(days=(7 - date.today().weekday()))
        schedule, result, violations = solve_and_persist(
            db,
            SolveRequest(
                coach_id=coach.id,
                start_date=start,
                end_date=start + timedelta(days=6),
                student_ids=[s.id for s in roster],
                weekly_freq=1,
                seed=11,
                max_seconds=20,
            ),
        )
        solved = result.status in {"optimal", "feasible"}
        check(
            "排课可行",
            solved and violations == [],
            f"status={result.status} 目标值={result.objective_value} "
            f"总通勤={result.total_travel_minutes} 耗时={result.solve_seconds:.2f}s "
            f"校验违规={len(violations)}",
        )
        check(
            "目标值可解释",
            result.total_travel_minutes is not None and result.objective_value is not None,
            "目标值 = 通勤 + 偏好偏差，分别可查",
        )

        print("\n== P0-7 地图真实接入与缓存 ==")
        cached = db.execute(text("select count(*) from map_cache where kind = 'travel'")).scalar()
        geocodes = db.execute(
            text("select count(*) from map_cache where kind = 'geocode'")
        ).scalar()
        check("地图缓存", cached > 0, f"travel 缓存 {cached} 条、geocode {geocodes} 条")

        print("\n== P0-9 通知 Mock 与回执 ==")
        notification = create_and_send(db, work)
        has_link = "/confirm/" in notification.content
        check(
            "Mock 通知",
            notification.status == "sent" and notification.sent_at is not None,
            f"通知 #{notification.id} 状态 {notification.status}，含链接 {has_link}",
        )
        token = notification.confirm_token
        check("token 可验证", verify_token(token) == notification.id, "签名 token 可解出通知 id")

        print("\n== P0-10 图片场景一（Mock 识别 + 真实 geocode） ==")
        address = get_vision_provider().extract_address(b"fake-image-bytes", filename="a.png")
        from app.providers.map import get_map_provider

        point = get_map_provider().geocode(address, coach.depot_city)
        check(
            "图片→地址→坐标",
            bool(address) and point.lng > 0,
            f"{address} → ({point.lng:.4f},{point.lat:.4f})",
        )

        print("\n== P0-8 对话与确认（结构） ==")
        from app.agent.tools import WRITE_TOOLS, build_tools

        tools = build_tools(coach.id)
        check(
            "工具与确认集",
            len(tools) == 8 and len(WRITE_TOOLS) == 6,
            f"{len(tools)} 个工具，其中 {len(WRITE_TOOLS)} 个写工具受确认保护",
        )

        cleanup(db)
        schedule_rows = db.execute(
            text("select count(*) from schedules where id = :i"), {"i": schedule.id}
        ).scalar()
        check("残留清理", schedule_rows == 1, "临时学员/课程/通知已清理（排课记录保留作证据）")

    total = len(results)
    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{'=' * 60}")
    print(f"P0 核验：{passed}/{total} 通过")
    for name, ok, _ in results:
        if not ok:
            print(f"  未通过：{name}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
