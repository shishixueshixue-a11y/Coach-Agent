"""Day 2 验收脚本：不经过 LLM，纯脚本跑通学员与课程的增删改查。

手册的自检问题就是"脚本能否独立完成学员和课程的增删改查"——
这个脚本就是那个答案。它跑在事务里，最后统一回滚，所以可以反复执行，
不会在库里留垃圾数据。

    uv run python -m scripts.demo_crud
"""

from __future__ import annotations

from datetime import datetime, timedelta

from app.db.session import SessionLocal
from app.models import Coach
from app.services.errors import ConflictError, ValidationError
from app.services.lesson_service import CST, LessonService
from app.services.student_service import StudentService

CHECKS = 0


def ok(message: str) -> None:
    global CHECKS
    CHECKS += 1
    print(f"[OK] {message}")


def expect(code: str, label: str) -> None:
    global CHECKS
    CHECKS += 1
    print(f"[EXPECTED-{code}] {label}")


def main() -> int:
    with SessionLocal() as db:
        coach = db.query(Coach).order_by(Coach.id).first()
        if coach is None:
            print("!! 库里还没有教练，先跑 python -m scripts.seed")
            return 1

        students = StudentService(db)
        lessons = LessonService(db)
        # 固定日期，避免和种子数据/其他运行的演示撞车
        base = datetime(2027, 1, 4, 9, 0, tzinfo=CST)

        try:
            # 1) 建档
            demo = students.create(
                coach.id,
                name="演示学员",
                phone="13900009999",
                address="北京市朝阳区国贸三期",
                city="北京",
                purchased_minutes=360,
                preferred_duration=90,
                time_preference_hard="仅工作日可上课",
                note="demo_crud 创建，脚本结束会回滚",
            )
            ok(f"建档：{demo.name} (id={demo.id})，手机号 {demo.phone}")

            # 2) 查档（姓名模糊 + 手机号精确）
            by_name = students.search(coach.id, keyword="演示学员")
            by_phone = students.search(coach.id, keyword="13900009999")
            assert len(by_name) == 1 and len(by_phone) == 1, "查询没命中"
            ok("查询：按姓名、按手机号都能命中 1 人")

            # 3) 无效手机号必须被拒（422）
            try:
                students.create(coach.id, name="错号", phone="12800138001", address="某地")
                raise AssertionError("无效手机号居然建档成功了")
            except ValidationError:
                expect("422", "无效手机号被拒绝")

            # 4) 建课
            lesson = lessons.create(
                coach.id,
                student_id=demo.id,
                start_at=base,
                end_at=base + timedelta(minutes=90),
                duration_minutes=90,
            )
            ok(
                f"建课：id={lesson.id}，"
                f"{lesson.start_at:%H:%M}-{lesson.end_at:%H:%M}，状态 {lesson.status}"
            )

            # 5) 时长档位校验（75 分钟必须被拒）
            try:
                lessons.create(
                    coach.id,
                    student_id=demo.id,
                    start_at=base + timedelta(hours=5),
                    end_at=base + timedelta(hours=5, minutes=75),
                    duration_minutes=75,
                )
                raise AssertionError("75 分钟的课居然建成功了")
            except ValidationError:
                expect("422", "非标准时长 75 分钟被拒绝")

            # 6) 时间重叠
            try:
                lessons.create(
                    coach.id,
                    student_id=demo.id,
                    start_at=base + timedelta(minutes=30),
                    end_at=base + timedelta(minutes=120),
                    duration_minutes=90,
                )
                raise AssertionError("重叠课程居然建成功了")
            except ConflictError as exc:
                expect("409", f"时间重叠被拒绝：{exc.details.get('conflict_type')}")

            # 7) 通勤缓冲不足：紧接着在国贸上完课，马上去通州（相距很远）
            tongzhou = students.create(
                coach.id,
                name="通州学员",
                phone="13900008888",
                address="北京市通州区万达广场",
                city="北京",
            )
            try:
                lessons.create(
                    coach.id,
                    student_id=tongzhou.id,
                    start_at=base + timedelta(minutes=95),  # 前课 10:30 结束，只留 5 分钟
                    end_at=base + timedelta(minutes=185),
                    duration_minutes=90,
                )
                raise AssertionError("通勤不足居然建成功了")
            except ConflictError as exc:
                expect(
                    "409",
                    f"通勤不足被拒绝：需要 {exc.details.get('required_minutes')} 分钟，"
                    f"实际 {exc.details.get('actual_minutes')} 分钟",
                )

            # 8) 改课：挪到下午（冲突校验通过）
            new_start = base + timedelta(hours=5)
            lesson = lessons.update(
                coach.id,
                lesson.id,
                start_at=new_start,
                end_at=new_start + timedelta(minutes=90),
            )
            ok(f"改课：挪到 {lesson.start_at:%H:%M}-{lesson.end_at:%H:%M}")

            # 9) 标记完成 → 累计驾驶课时
            lessons.complete(coach.id, lesson.id)
            assert demo.driving_minutes == 90, f"应累计 90 分钟，实际 {demo.driving_minutes}"
            ok(f"完成：累计驾驶课时 {demo.driving_minutes} 分钟")

            # 10) 幂等：再完成一次，课时不翻倍
            lessons.complete(coach.id, lesson.id)
            assert demo.driving_minutes == 90, "重复完成导致重复累计"
            ok("幂等：重复标记完成不重复累计")

            # 11) 查当天的课
            day_lessons = lessons.list_on_day(coach.id, base.date())
            assert any(item.id == lesson.id for item in day_lessons)
            ok(f"按天查询：{base.date()} 共 {len(day_lessons)} 节课")

            # 12) 已完成课程不允许删除（课时账目必须可追溯）
            try:
                lessons.delete(coach.id, lesson.id, force=True)
                raise AssertionError("已完成的课程居然能删")
            except ConflictError:
                expect("409", "已完成课程不允许删除")

            # 13) 删除未确认课程（软删，保留历史）
            later_start = base + timedelta(hours=7)
            later = lessons.create(
                coach.id,
                student_id=demo.id,
                start_at=later_start,
                end_at=later_start + timedelta(minutes=60),
                duration_minutes=60,
            )
            lessons.delete(coach.id, later.id)
            assert later.status == "cancelled"
            ok("删除：未确认课程软删为 cancelled，历史保留")

            print()
            print(f"ALL CHECKS PASSED ({CHECKS} 项)")
            return 0
        finally:
            db.rollback()
            print("[cleanup] 事务已回滚，库内数据未被修改")


if __name__ == "__main__":
    raise SystemExit(main())
