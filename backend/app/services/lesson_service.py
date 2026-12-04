"""课程业务规则：时长档位、通勤冲突、状态机、课时累计。

这是 Day 2 最核心也最容易写错的模块，三条硬规矩：
1. 时长只能是 60/90/120，且必须等于 end_at - start_at（三个字段不许互相矛盾）；
2. 冲突校验按「同教练 + 同一天」取相邻课，个人事务(type=event)不产生通勤缓冲；
3. 改已确认课程的时间或地点，状态必须回退成待确认并重发通知。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import Coach, Lesson, Notification, Student
from app.models.enums import (
    DURATIONS,
    LessonSource,
    LessonStatus,
    LessonType,
    NotificationStatus,
    StudentStatus,
)
from app.providers.map import GeoPoint, MapProvider, get_map_provider
from app.providers.sms.mock import MockSmsProvider
from app.repositories.lesson_repo import LessonRepository
from app.repositories.student_repo import StudentRepository
from app.scheduling.timeutil import availability_window, merged_allowed_days
from app.services.errors import ConflictError, NotFoundError, ValidationError

# 项目统一用北京时间存 TIMESTAMPTZ；调用方传 naive 时间时按北京时间补时区，
# 而不是静默当 UTC —— 后者会让"晚上 8 点的课"跑到第二天早上。
CST = timezone(timedelta(hours=8))

logger = logging.getLogger(__name__)

_WEEKDAY_NAMES = "一二三四五六日"

EDITABLE_FIELDS = {
    "start_at",
    "end_at",
    "duration_minutes",
    "address",
    "lng",
    "lat",
    "student_id",
    "type",
}


@dataclass
class _Draft:
    """冲突校验用的临时对象：先在草稿上算，校验通过再写回实体。

    这样校验失败时 ORM 对象没有被改脏，调用方可以继续用同一个 session，
    不会出现"报错了但内存里的课已经变了"的诡异状态。
    """

    coach_id: int
    date: date_type
    start_at: datetime
    end_at: datetime
    type: str
    lng: float | None
    lat: float | None


def ensure_aware(value: datetime) -> datetime:
    """统一换算成北京时间。

    只补 tzinfo 不换算是不够的：客户端传 `...T23:00:00Z`（= 北京次日 07:00）时，
    `.date()` 会取到 UTC 的日期，课程被分到前一天，日历查不到、冲突校验也漏掉。
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=CST)
    return value.astimezone(CST)


def minutes_between(start: datetime, end: datetime) -> int:
    return int((end - start).total_seconds() // 60)


def _fmt(value: datetime) -> str:
    return value.astimezone(CST).strftime("%m-%d %H:%M")


class LessonService:
    def __init__(self, db: Session, map_provider: MapProvider | None = None) -> None:
        self.db = db
        self.repo = LessonRepository(db)
        self.students = StudentRepository(db)
        self.map = map_provider or get_map_provider()

    # ------------------------------------------------------------------ 查询
    def get(self, coach_id: int, lesson_id: int) -> Lesson:
        lesson = self.repo.get(lesson_id, coach_id)
        if lesson is None:
            raise NotFoundError(f"课程 {lesson_id} 不存在", lesson_id=lesson_id)
        return lesson

    def list_on_day(self, coach_id: int, day: date_type) -> list[Lesson]:
        return self.repo.list_on_day(coach_id, day)

    def search(self, coach_id: int, **filters: object) -> list[Lesson]:
        return self.repo.search(coach_id, **filters)  # type: ignore[arg-type]

    # ------------------------------------------------------------------ 创建
    def create(
        self,
        coach_id: int,
        *,
        start_at: datetime,
        end_at: datetime,
        duration_minutes: int,
        student_id: int | None = None,
        lesson_type: str = LessonType.LESSON,
        address: str | None = None,
        lng: float | None = None,
        lat: float | None = None,
        source: str = LessonSource.MANUAL,
        status: str | None = None,
        schedule_id: int | None = None,
    ) -> Lesson:
        start_at = ensure_aware(start_at)
        end_at = ensure_aware(end_at)
        self._validate_duration(start_at, end_at, duration_minutes)

        if lesson_type not in set(LessonType):
            raise ValidationError(f"未知课型：{lesson_type}", field="type")

        student: Student | None = None
        if lesson_type == LessonType.LESSON:
            if student_id is None:
                raise ValidationError("授课课程必须指定学员", field="student_id")
            student = self._get_student(coach_id, student_id)
            self._assert_active(student)
            address = address or student.address
            # 地址与学员默认地址不同时，必须重新解析坐标：
            # 否则换了个接送点，通勤校验和地图仍按学员家的坐标算。
            if address and address != student.address and (lng is None or lat is None):
                point = self._geocode(address, student.city)
                if point is not None:
                    lng, lat = point.lng, point.lat
            lng = student.lng if lng is None else lng
            lat = student.lat if lat is None else lat
        elif student_id is not None:
            student = self._get_student(coach_id, student_id)

        lesson = Lesson(
            coach_id=coach_id,
            student_id=student.id if student else None,
            type=lesson_type,
            date=start_at.date(),
            start_at=start_at,
            end_at=end_at,
            duration_minutes=duration_minutes,
            address=address,
            lng=lng,
            lat=lat,
            status=status or LessonStatus.PENDING,
            source=source,
            schedule_id=schedule_id,
        )
        draft = _Draft(
            coach_id=coach_id,
            date=lesson.date,
            start_at=start_at,
            end_at=end_at,
            type=lesson_type,
            lng=lng,
            lat=lat,
        )
        self._assert_calendar_rules(coach_id, draft, duration_minutes, student)
        self._assert_no_conflict(draft)
        return self.repo.add(lesson)

    # ------------------------------------------------------------------ 修改
    def update(self, coach_id: int, lesson_id: int, **patch: object) -> Lesson:
        unknown = set(patch) - EDITABLE_FIELDS
        if unknown:
            raise ValidationError(
                f"这些字段不允许直接修改：{sorted(unknown)}（状态请用 confirm/complete/delete）"
            )

        lesson = self.get(coach_id, lesson_id)
        if lesson.status in {LessonStatus.COMPLETED, LessonStatus.CANCELLED}:
            raise ConflictError(
                f"课程当前是 {lesson.status}，不能再修改",
                lesson_status=lesson.status,
            )

        new_start = ensure_aware(patch.get("start_at") or lesson.start_at)  # type: ignore[arg-type]
        new_end = ensure_aware(patch.get("end_at") or lesson.end_at)  # type: ignore[arg-type]
        new_duration = int(patch.get("duration_minutes") or lesson.duration_minutes)  # type: ignore[arg-type]
        self._validate_duration(new_start, new_end, new_duration)

        new_type = str(patch.get("type") or lesson.type)
        new_student_id = patch.get("student_id", lesson.student_id)
        if new_student_id is not None:
            new_student_id = int(new_student_id)  # type: ignore[arg-type]

        new_address = patch.get("address", lesson.address)
        new_lng = patch.get("lng", lesson.lng)
        new_lat = patch.get("lat", lesson.lat)

        student: Student | None = None
        if new_type == LessonType.LESSON:
            if new_student_id is None:
                raise ValidationError("授课课程必须指定学员", field="student_id")
            student = self._get_student(coach_id, new_student_id)
            self._assert_active(student)

            student_changed = new_student_id != lesson.student_id
            if student_changed and "address" not in patch:
                # 只换学员、没显式给地址：接送点必须跟着新学员走，
                # 否则通知里的地址和通勤校验都还是上一个学员的。
                new_address = student.address
                new_lng = student.lng
                new_lat = student.lat
            elif new_address is None:
                new_address = student.address
                new_lng = student.lng if new_lng is None else new_lng
                new_lat = student.lat if new_lat is None else new_lat

            address_changed = new_address is not None and new_address != lesson.address
            if address_changed and ("lng" not in patch or "lat" not in patch):
                point = self._geocode(new_address, student.city)
                if point is not None:
                    new_lng, new_lat = point.lng, point.lat

        draft = _Draft(
            coach_id=coach_id,
            date=new_start.date(),
            start_at=new_start,
            end_at=new_end,
            type=new_type,
            lng=new_lng,  # type: ignore[arg-type]
            lat=new_lat,  # type: ignore[arg-type]
        )
        # 只改地址/备注不必重跑时间规则：否则历史遗留的"非偏好日"课程
        # 连改个接送点都会被挡住。时间、学员、课型变了才按新规则校验。
        schedule_changed = (
            new_start != lesson.start_at
            or new_end != lesson.end_at
            or new_duration != lesson.duration_minutes
            or new_student_id != lesson.student_id
            or new_type != lesson.type
        )
        if schedule_changed:
            self._assert_calendar_rules(
                coach_id, draft, new_duration, student, exclude_id=lesson.id
            )
        self._assert_no_conflict(draft, exclude_id=lesson.id)

        # 判定"是否动了时间或地点"：决定已确认课程要不要回退 + 重发通知
        time_or_place_changed = (
            new_start != lesson.start_at
            or new_end != lesson.end_at
            or new_address != lesson.address
            or new_student_id != lesson.student_id
        )

        lesson.start_at = new_start
        lesson.end_at = new_end
        lesson.duration_minutes = new_duration
        lesson.date = new_start.date()
        lesson.type = new_type
        lesson.student_id = new_student_id
        lesson.address = new_address
        lesson.lng = new_lng  # type: ignore[assignment]
        lesson.lat = new_lat  # type: ignore[assignment]

        if time_or_place_changed and lesson.status == LessonStatus.CONFIRMED:
            lesson.status = LessonStatus.PENDING
            self._queue_notification(lesson, template="reschedule")

        self.db.flush()
        return lesson

    # ------------------------------------------------------------------ 状态
    def confirm(self, coach_id: int, lesson_id: int) -> Lesson:
        """学员回执 / 教练代确认。

        顺手把该课还没确认的通知一起置为已确认：否则课程显示"已确认"、
        通知仍是"待确认"，教练会在排课页重复点发送。
        """
        lesson = self.get(coach_id, lesson_id)
        if lesson.status == LessonStatus.CONFIRMED:
            return lesson  # 幂等
        if lesson.status in {LessonStatus.COMPLETED, LessonStatus.CANCELLED}:
            raise ConflictError(
                f"课程当前是 {lesson.status}，不能确认", lesson_status=lesson.status
            )
        lesson.status = LessonStatus.CONFIRMED
        self.db.execute(
            update(Notification)
            .where(
                Notification.lesson_id == lesson.id,
                Notification.confirmed_at.is_(None),
                Notification.status != NotificationStatus.FAILED,
            )
            .values(
                status=NotificationStatus.CONFIRMED,
                confirmed_at=datetime.now(CST),
            )
        )
        self.db.flush()
        return lesson

    def complete(self, coach_id: int, lesson_id: int) -> Lesson:
        """课后标记完成并累计课时。completed_at 是幂等闸门。"""
        lesson = self.get(coach_id, lesson_id)
        if lesson.completed_at is not None:
            return lesson  # 重复标记不重复累计
        if lesson.status == LessonStatus.CANCELLED:
            raise ConflictError("已取消的课程不能标记完成", lesson_status=lesson.status)

        lesson.status = LessonStatus.COMPLETED
        lesson.completed_at = datetime.now(CST)

        # 手册 P0：工作与驾驶两类课时分开累计
        if lesson.type == LessonType.LESSON and lesson.student is not None:
            lesson.student.driving_minutes += lesson.duration_minutes
        elif lesson.student is not None:
            lesson.student.work_minutes += lesson.duration_minutes
        else:
            coach = self.db.get(Coach, coach_id)
            if coach is None:
                raise NotFoundError(f"教练 {coach_id} 不存在")
            coach.work_minutes += lesson.duration_minutes

        self.db.flush()
        return lesson

    def delete(self, coach_id: int, lesson_id: int, *, force: bool = False) -> Lesson:
        """删除课程：一律软删为 cancelled，已确认的必须二次确认 + 通知学员。"""
        lesson = self.get(coach_id, lesson_id)
        if lesson.status == LessonStatus.COMPLETED:
            raise ConflictError("已完成的课程不能删除（历史与课时账目要保留）")
        if lesson.status == LessonStatus.CANCELLED:
            return lesson  # 幂等

        was_confirmed = lesson.status == LessonStatus.CONFIRMED
        if was_confirmed and not force:
            raise ConflictError(
                "这是学员已确认的课程，删除会通知学员取消。请二次确认后带 force=true 重试",
                requires_confirmation=True,
            )

        lesson.status = LessonStatus.CANCELLED
        if was_confirmed:
            self._queue_notification(lesson, template="cancel")
        self.db.flush()
        return lesson

    def restore(self, coach_id: int, lesson_id: int) -> Lesson:
        """撤销删除：把 cancelled 的课程恢复成待确认。

        只恢复状态，不主动重发通知——教练刚点了撤销，还没决定要不要惊动学员。
        """
        lesson = self.get(coach_id, lesson_id)
        if lesson.status != LessonStatus.CANCELLED:
            return lesson
        lesson.status = LessonStatus.PENDING
        self.db.flush()
        return lesson

    # -------------------------------------------------------------- 内部实现
    def _validate_duration(
        self, start_at: datetime, end_at: datetime, duration_minutes: int
    ) -> None:
        if duration_minutes not in DURATIONS:
            raise ValidationError(
                f"课程时长只能是 {DURATIONS} 分钟之一，收到 {duration_minutes}",
                field="duration_minutes",
            )
        if end_at <= start_at:
            raise ValidationError("结束时间必须晚于开始时间", field="end_at")
        actual = minutes_between(start_at, end_at)
        if actual != duration_minutes:
            raise ValidationError(
                f"时长与起止时间不一致：{start_at:%H:%M}-{end_at:%H:%M} 是 {actual} 分钟，"
                f"但填的是 {duration_minutes} 分钟",
                field="duration_minutes",
            )

    def _get_student(self, coach_id: int, student_id: int) -> Student:
        student = self.students.get(student_id, coach_id)
        if student is None:
            raise NotFoundError(f"学员 {student_id} 不存在", student_id=student_id)
        return student

    def _assert_active(self, student: Student) -> None:
        if student.status != StudentStatus.ACTIVE:
            raise ConflictError(
                f"学员「{student.name}」当前状态是 {student.status}，只有活跃学员能排课",
                student_status=student.status,
            )

    def _assert_calendar_rules(
        self,
        coach_id: int,
        draft: _Draft,
        duration_minutes: int,
        student: Student | None,
        *,
        exclude_id: int | None = None,
    ) -> None:
        """手动 / Agent 建课也要遵守教练与学员的排课规则。

        智能排课有 H4（工作窗）/ H7（每日上限）/ H8（学员可上课日），
        但写入口之前只查冲突，于是日历里能排出"21:00 的课""学员不偏好的
        星期""一天排 9 小时"。这里把同一套硬规则补到写入口；
        个人事务（event）不受工作时间限制。
        """
        if draft.type != LessonType.LESSON:
            return

        coach = self.db.get(Coach, coach_id)
        if coach is None:
            raise NotFoundError(f"教练 {coach_id} 不存在")

        start = draft.start_at.astimezone(CST)
        end = draft.end_at.astimezone(CST)
        if start.date() != end.date():
            raise ConflictError(
                f"课程 {_fmt(start)}-{end:%H:%M} 跨天，请拆成两节",
                rule="work_hours",
            )

        start_minute = start.hour * 60 + start.minute
        end_minute = end.hour * 60 + end.minute
        work_start = coach.work_start.hour * 60 + coach.work_start.minute
        work_end = coach.work_end.hour * 60 + coach.work_end.minute
        if start_minute < work_start or end_minute > work_end:
            raise ConflictError(
                f"课程 {start:%H:%M}-{end:%H:%M} 超出教练工作时间 "
                f"{coach.work_start:%H:%M}-{coach.work_end:%H:%M}",
                rule="work_hours",
            )

        if student is not None:
            allowed = merged_allowed_days(student.availability, student.preferred_weekdays)
            if allowed is not None and start.isoweekday() not in allowed:
                names = "、".join(f"周{_WEEKDAY_NAMES[day - 1]}" for day in sorted(allowed))
                raise ConflictError(
                    f"学员「{student.name}」只在{names}上课，"
                    f"{start:%Y-%m-%d} 是周{_WEEKDAY_NAMES[start.isoweekday() - 1]}",
                    rule="student_weekday",
                )

            window = availability_window(student.availability)
            if window is not None and (start_minute < window[0] or end_minute > window[1]):
                raise ConflictError(
                    f"学员「{student.name}」可上课时段为 "
                    f"{window[0] // 60:02d}:{window[0] % 60:02d}-"
                    f"{window[1] // 60:02d}:{window[1] % 60:02d}，"
                    f"课程 {start:%H:%M}-{end:%H:%M} 超出",
                    rule="student_window",
                )

        others = [
            item
            for item in self.repo.list_on_day(coach_id, draft.date)
            if item.id != exclude_id and item.type == LessonType.LESSON
        ]
        total = sum(item.duration_minutes for item in others) + duration_minutes
        if total > coach.daily_max_minutes:
            raise ConflictError(
                f"当天教学共 {total} 分钟，超过教练每日上限 {coach.daily_max_minutes} 分钟",
                rule="daily_max",
            )

    def _geocode(self, address: str, city: str | None = None):  # noqa: ANN202 - GeoPoint
        """把接送地址解析成坐标；失败只记日志，不让整节课建不出来。"""
        try:
            return self.map.geocode(address, city or "北京")
        except Exception as exc:  # noqa: BLE001 - 地图服务失败降级成"无坐标"
            logger.warning("接送地址解析失败，课程将按无坐标处理：%s (%s)", address, exc)
            return None

    def _travel_minutes(self, a: _Draft, b: _Draft) -> int:
        """两点之间的通勤需求（已含缓冲）。个人事务不产生通勤约束。"""
        if a.type != LessonType.LESSON or b.type != LessonType.LESSON:
            return 0
        if None in (a.lng, a.lat, b.lng, b.lat):
            return 0  # 没有坐标就算不出通勤，交给 Day 3 的 geocode 补齐
        return self.map.travel_minutes(
            GeoPoint(a.lng, a.lat),  # type: ignore[arg-type]
            GeoPoint(b.lng, b.lat),  # type: ignore[arg-type]
        )

    def _assert_no_conflict(self, draft: _Draft, exclude_id: int | None = None) -> None:
        for other in self.repo.list_on_day(draft.coach_id, draft.date):
            if exclude_id is not None and other.id == exclude_id:
                continue

            other_draft = _Draft(
                coach_id=other.coach_id,
                date=other.date,
                start_at=other.start_at,
                end_at=other.end_at,
                type=other.type,
                lng=other.lng,
                lat=other.lat,
            )
            label = (
                f"{_fmt(other.start_at)}-{other.end_at.astimezone(CST):%H:%M}"
                f"（{other.student.name if other.student else '个人事务'}）"
            )

            # 1) 时间重叠：同一时段教练只能上一节课（H2）
            if draft.start_at < other.end_at and other.start_at < draft.end_at:
                raise ConflictError(
                    f"时间冲突：与 {label} 重叠了",
                    conflict_type="overlap",
                    conflict_lesson_id=other.id,
                )

            # 2) 相邻课之间要留足地图驾车时间（H5）
            if other.end_at <= draft.start_at:
                gap = minutes_between(other.end_at, draft.start_at)
                need = self._travel_minutes(other_draft, draft)
            else:
                gap = minutes_between(draft.end_at, other.start_at)
                need = self._travel_minutes(draft, other_draft)

            if gap < need:
                raise ConflictError(
                    f"通勤时间不足：与 {label} 之间需要 {need} 分钟（含缓冲），实际只有 {gap} 分钟",
                    conflict_type="travel_buffer",
                    conflict_lesson_id=other.id,
                    required_minutes=need,
                    actual_minutes=gap,
                )

    def _queue_notification(self, lesson: Lesson, *, template: str) -> Notification:
        """生成一条待发通知（Day 6 接短信 Mock 后由发送器消费）。

        Day 2 只保证"改已确认课程会留下一条待发记录"，正文模板在 Day 6 定稿。
        """
        student = lesson.student
        coach = self.db.get(Coach, lesson.coach_id)
        who = student.name if student else "学员"
        coach_name = coach.name if coach and coach.name else "教练"
        start_text = lesson.start_at.astimezone(CST).strftime("%m月%d日 %H:%M")
        end_text = lesson.end_at.astimezone(CST).strftime("%H:%M")
        when = f"{start_text}-{end_text}"

        if template == "cancel":
            content = f"【陪练助手】{who}学员，{when} 的课程已取消，如有疑问请联系{coach_name}。"
        else:
            content = (
                f"【陪练助手】{who}学员，你的教练{coach_name}把课程调整为：{when}，"
                f"接送地点：{lesson.address or '待定'}。请回复确认。"
            )

        notification = Notification(
            lesson_id=lesson.id,
            channel="mock",
            template=template,
            content=content,
            status=NotificationStatus.PENDING,
        )
        self.db.add(notification)
        self.db.flush()
        # 改课/取消这类"自由文本通知"走 Mock 通道：真实短信服务需要报备签名，
        # 号码认证又只能发验证码，所以这里用 Mock 打印 + 落库，状态照样流转。
        from app.services.notification_service import send_notification

        send_notification(self.db, notification, provider=MockSmsProvider())
        return notification
