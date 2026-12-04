"""模拟数据种子脚本：让任何人 clone 后一条命令就有可演示的数据。

设计要点：
1. **幂等**：开头 TRUNCATE ... RESTART IDENTITY CASCADE，重复执行不会翻倍，
   也不会因为外键顺序报错。只允许在 dev 环境跑（这里加了 APP_ENV 断言）。
2. **地址真实**：经纬度用 MapProvider 的 geocode 拿，不手写坐标 —— 手写坐标
   一旦写错，排课求解出来的通勤时间就是垃圾，而且很难发现。
3. **方位分散**：6 名学员分布在望京(东北)、中关村(西北)、亦庄(东南)、
   通州(东)、石景山(西)、天通苑(北)，排课 Demo 才有"绕路 vs 顺路"的对比。
4. **状态有梯度**：pending / confirmed 各两节，日历页才能看出状态着色。
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import text

from app.config import get_settings
from app.db.session import SessionLocal
from app.models import Coach, Lesson, Student
from app.models.enums import LessonSource, LessonStatus, LessonType, StudentStatus
from app.providers.map import get_map_provider
from app.services.auth_service import hash_password

# 北京时区。项目统一用 +08:00 存储 TIMESTAMPTZ，避免"服务器在 UTC"时算错日期
CST = timezone(timedelta(hours=8))

COACH = {
    "name": "王教练",
    "phone": "13900000001",
    "depot_address": "北京市朝阳区望京SOHO",
    "depot_city": "北京",
}

STUDENTS = [
    {
        "name": "李明",
        "phone": "13800138001",
        "address": "北京市朝阳区望京西园三区",
        "purchased_minutes": 360,
        "preferred_duration": 60,
        "time_preference_hard": "仅周一、周三、周五可上课，08:00-18:00",
        "time_preference_soft": "最好下午 14:00 以后",
        "note": "刚拿驾照，怕上高速",
    },
    {
        "name": "王芳",
        "phone": "13800138002",
        "address": "北京市海淀区中关村大街",
        "purchased_minutes": 720,
        "preferred_duration": 90,
        "time_preference_hard": "周末全天可上课",
        "time_preference_soft": "最好上午",
        "note": "有基础，重点练侧方停车",
    },
    {
        "name": "张伟",
        "phone": "13800138003",
        "address": "北京市大兴区亦庄经济技术开发区",
        "purchased_minutes": 1080,
        "preferred_duration": 120,
        "time_preference_hard": "仅周二、周四可上课，09:00-17:00",
        "time_preference_soft": "无",
        "note": "公司就在亦庄，时间卡得死",
    },
    {
        "name": "刘洋",
        "phone": "13800138004",
        # 必须写全「新华西街58号」：只写「通州区万达广场」会被高德匹配到朝阳区
        # 那个万达（偏 14 公里），排课的通勤时间会整体失真。
        "address": "北京市通州区新华西街58号万达广场",
        "purchased_minutes": 360,
        "preferred_duration": 90,
        "time_preference_hard": "工作日 18:00 以后或周末",
        "time_preference_soft": "最好傍晚",
        "note": "上班族，只能傍晚练",
    },
    {
        "name": "陈静",
        "phone": "13800138005",
        "address": "北京市石景山区万达广场",
        "purchased_minutes": 720,
        "preferred_duration": 60,
        "time_preference_hard": "周末可上课",
        "time_preference_soft": "最好 12:00-18:00",
        "note": "怕生，需要多一点耐心",
    },
    {
        "name": "赵强",
        "phone": "13800138006",
        "address": "北京市昌平区天通苑北",
        "purchased_minutes": 1080,
        "preferred_duration": 90,
        "time_preference_hard": "仅周三、周六可上课，08:00-20:00",
        "time_preference_soft": "无",
        "note": "住得远，希望少跑几趟",
    },
]


# 结构化时间偏好（给求解器用）。上面 STUDENTS 里的 hard/soft 是"给人看的原文"，
# 这一份是"给 CP-SAT 用的条件"。Day 6 由 LLM 从原文生成，现在还靠手工维护。
# 字段：allowed_days（ISO 周几）、allowed_window（允许时段）、preferred_window（偏好时段）
AVAILABILITY = {
    "李明": {
        "allowed_days": [1, 3, 5],
        "allowed_window": ["08:00", "18:00"],
        "preferred_window": ["14:00", "18:00"],
    },
    "王芳": {"preferred_window": ["09:00", "12:00"]},
    "张伟": {
        "allowed_days": [2, 4],
        "allowed_window": ["09:00", "17:00"],
    },
    "刘洋": {
        "allowed_days": [1, 2, 3, 4, 5],
        "allowed_window": ["18:00", "20:00"],
        "preferred_window": ["18:00", "20:00"],
    },
    "陈静": {"preferred_window": ["12:00", "18:00"]},
    "赵强": {
        "allowed_days": [3, 6],
        "allowed_window": ["08:00", "20:00"],
    },
}


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=CST)


def seed() -> None:
    settings = get_settings()
    if settings.app_env != "dev":
        raise SystemExit(f"拒绝在 APP_ENV={settings.app_env} 下清库；只允许 dev")

    provider = get_map_provider()

    with SessionLocal() as db:
        # 幂等：一条 TRUNCATE 清空全部业务表，RESTART IDENTITY 让 id 从 1 开始
        db.execute(
            text(
                "TRUNCATE coaches, students, lessons, schedules, notifications, "
                "map_cache, audit_logs RESTART IDENTITY CASCADE"
            )
        )
        db.commit()

        depot = provider.geocode(COACH["depot_address"], COACH["depot_city"])
        coach = Coach(
            name=COACH["name"],
            phone=COACH["phone"],
            # 演示账号也写入密码哈希：APP_ENV=prod 时不再走 .env 的演示登录后门，
            # 但 13900000001 / coach123 仍然可以登录。
            password_hash=hash_password("coach123"),
            depot_address=COACH["depot_address"],
            depot_city=COACH["depot_city"],
            depot_lng=depot.lng,
            depot_lat=depot.lat,
        )
        db.add(coach)
        db.flush()  # 拿到 coach.id

        students: list[Student] = []
        for item in STUDENTS:
            point = provider.geocode(item["address"], COACH["depot_city"])
            student = Student(
                coach_id=coach.id,
                name=item["name"],
                phone=item["phone"],
                address=item["address"],
                city=COACH["depot_city"],
                lng=point.lng,
                lat=point.lat,
                status=StudentStatus.ACTIVE,
                purchased_minutes=item["purchased_minutes"],
                preferred_duration=item["preferred_duration"],
                time_preference_hard=item["time_preference_hard"],
                time_preference_soft=item["time_preference_soft"],
                availability=AVAILABILITY.get(item["name"]),
                note=item["note"],
            )
            db.add(student)
            students.append(student)
        db.flush()

        today = date.today()
        lessons = [
            # (学员下标, 天偏移, 开始小时, 时长, 状态)
            (0, 1, 8, 60, LessonStatus.PENDING),
            (1, 1, 15, 90, LessonStatus.PENDING),
            (2, 2, 10, 120, LessonStatus.CONFIRMED),
            (3, 3, 14, 60, LessonStatus.CONFIRMED),
        ]
        for idx, day_offset, hour, duration, status in lessons:
            student = students[idx]
            start = _at(today + timedelta(days=day_offset), hour)
            db.add(
                Lesson(
                    coach_id=coach.id,
                    student_id=student.id,
                    type=LessonType.LESSON,
                    date=start.date(),
                    start_at=start,
                    end_at=start + timedelta(minutes=duration),
                    duration_minutes=duration,
                    address=student.address,
                    lng=student.lng,
                    lat=student.lat,
                    status=status,
                    source=LessonSource.MANUAL,
                )
            )

        # 一条个人事务：不绑定学员，占时间但不产生通勤缓冲
        event_start = _at(today + timedelta(days=2), 12)
        db.add(
            Lesson(
                coach_id=coach.id,
                student_id=None,
                type=LessonType.EVENT,
                date=event_start.date(),
                start_at=event_start,
                end_at=event_start + timedelta(minutes=60),
                duration_minutes=60,
                address="北京市朝阳区望京SOHO",
                lng=depot.lng,
                lat=depot.lat,
                status=LessonStatus.PENDING,
                source=LessonSource.MANUAL,
            )
        )

        db.commit()

        counts = {
            "coaches": db.query(Coach).count(),
            "students": db.query(Student).count(),
            "lessons": db.query(Lesson).count(),
        }

    print("[seed] 完成：", counts)
    print(f"[seed] 教练出发地：{COACH['depot_address']} ({depot.lng:.4f}, {depot.lat:.4f})")
    for s in STUDENTS:
        print(f"[seed] 学员：{s['name']} | {s['address']}")


if __name__ == "__main__":
    seed()
