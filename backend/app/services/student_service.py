"""学员业务规则：校验、状态流转、课时累计与手工调整。

规则来源（手册）：姓名/手机号/地址必填、手机号 11 位、状态四态、
仅活跃学员可排课、课时只能由课程驱动自动累加（但允许教练手工调整）。
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.models import AuditLog, Coach, Student
from app.models.enums import DURATIONS, StudentStatus
from app.providers.map import MapProvider, get_map_provider
from app.repositories.student_repo import StudentRepository
from app.services.errors import ConflictError, NotFoundError, ValidationError

# 手册要求 11 位手机号；13x-19x 是当前有效号段，12x 之类一律拒绝
PHONE_PATTERN = re.compile(r"^1[3-9]\d{9}$")

# 学员状态的合法迁移。手册写"活跃、暂停、已毕业之间可切换"，
# 软删除后允许恢复（误删是真实场景），已毕业允许回到活跃（学员复训）。
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    StudentStatus.ACTIVE: {
        StudentStatus.PAUSED,
        StudentStatus.GRADUATED,
        StudentStatus.DELETED,
    },
    StudentStatus.PAUSED: {
        StudentStatus.ACTIVE,
        StudentStatus.GRADUATED,
        StudentStatus.DELETED,
    },
    StudentStatus.GRADUATED: {StudentStatus.ACTIVE, StudentStatus.DELETED},
    StudentStatus.DELETED: {StudentStatus.ACTIVE},
}

# 允许通过 update 修改的字段。driving_minutes / work_minutes 刻意不在里面：
# 课时必须走课程完成或 adjust_minutes（带审计），否则账目不可追溯。
NULLABLE_PREFERENCES = {"preferred_duration", "preferred_weekdays"}


def _normalize_weekdays(value: object) -> list[int] | None:
    """星期偏好统一成 1..7 的升序去重数组；null 表示不限。"""
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValidationError("星期偏好必须是数组", field="preferred_weekdays")
    days: set[int] = set()
    for item in value:
        if not isinstance(item, int) or not (1 <= item <= 7):
            raise ValidationError("星期只能是 1-7（1=周一）", field="preferred_weekdays")
        days.add(item)
    return sorted(days) or None


EDITABLE_FIELDS = {
    "name",
    "phone",
    "address",
    "city",
    "preferred_duration",
    "preferred_weekdays",
    "time_preference_hard",
    "time_preference_soft",
    "note",
}


def normalize_phone(raw: str) -> str:
    """去掉空格、短横线、+86 前缀，再校验。"""
    cleaned = re.sub(r"[\s-]", "", str(raw or "").strip())
    if cleaned.startswith("+86"):
        cleaned = cleaned[3:]
    elif cleaned.startswith("86") and len(cleaned) == 13:
        cleaned = cleaned[2:]
    return cleaned


def validate_phone(raw: str) -> str:
    phone = normalize_phone(raw)
    if not PHONE_PATTERN.match(phone):
        raise ValidationError(
            f"手机号格式不正确：{raw!r}，需要 11 位大陆手机号（1 开头，第二位 3-9）",
            field="phone",
        )
    return phone


class StudentService:
    def __init__(self, db: Session, map_provider: MapProvider | None = None) -> None:
        self.db = db
        self.repo = StudentRepository(db)
        self.map = map_provider or get_map_provider()

    def create(
        self,
        coach_id: int,
        *,
        name: str,
        phone: str,
        address: str,
        city: str | None = None,
        purchased_minutes: int = 0,
        preferred_duration: int | None = None,
        preferred_weekdays: list[int] | None = None,
        time_preference_hard: str | None = None,
        time_preference_soft: str | None = None,
        note: str | None = None,
        lng: float | None = None,
        lat: float | None = None,
    ) -> Student:
        name = (name or "").strip()
        address = (address or "").strip()
        if not name:
            raise ValidationError("学员姓名必填", field="name")
        if not address:
            raise ValidationError("上课地址必填（排课要靠它算通勤）", field="address")
        phone = validate_phone(phone)

        if purchased_minutes < 0:
            raise ValidationError("购买课时不能为负数", field="purchased_minutes")
        if preferred_duration is not None and preferred_duration not in DURATIONS:
            raise ValidationError(
                f"每节课时长只能是 {DURATIONS} 分钟之一", field="preferred_duration"
            )

        if self.repo.get_by_phone(coach_id, phone) is not None:
            raise ConflictError(
                f"手机号 {phone} 已经建过档了（同一教练下不允许重复）", field="phone"
            )

        city = city or self._coach_city(coach_id)
        if lng is None or lat is None:
            # 建档时就把坐标落库。冲突校验依赖坐标，缺坐标会让通勤约束
            # "静默失效"——课表看上去排得下，实际上一整天都在路上。
            point = self.map.geocode(address, city or "")
            lng, lat = point.lng, point.lat

        student = Student(
            coach_id=coach_id,
            name=name,
            phone=phone,
            address=address,
            city=city,
            lng=lng,
            lat=lat,
            status=StudentStatus.ACTIVE,
            purchased_minutes=purchased_minutes,
            preferred_duration=preferred_duration,
            preferred_weekdays=_normalize_weekdays(preferred_weekdays),
            time_preference_hard=time_preference_hard,
            time_preference_soft=time_preference_soft,
            note=note,
        )
        return self.repo.add(student)

    def get(self, coach_id: int, student_id: int) -> Student:
        student = self.repo.get(student_id, coach_id)
        if student is None:
            raise NotFoundError(f"学员 {student_id} 不存在", student_id=student_id)
        return student

    def search(
        self,
        coach_id: int,
        *,
        keyword: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Student]:
        if status is not None and status not in set(StudentStatus):
            raise ValidationError(f"未知的学员状态：{status}", field="status")
        return self.repo.search(
            coach_id, keyword=keyword, status=status, limit=limit, offset=offset
        )

    def count_active(self, coach_id: int) -> int:
        return self.repo.count_by_status(coach_id, StudentStatus.ACTIVE)

    def update(self, coach_id: int, student_id: int, **patch: object) -> Student:
        unknown = set(patch) - EDITABLE_FIELDS
        if unknown:
            raise ValidationError(
                f"这些字段不允许直接修改：{sorted(unknown)}"
                "（课时请用 adjust_minutes，状态请用 change_status）"
            )

        student = self.get(coach_id, student_id)

        if "phone" in patch and patch["phone"] is not None:
            new_phone = validate_phone(str(patch["phone"]))
            existing = self.repo.get_by_phone(coach_id, new_phone)
            if existing is not None and existing.id != student.id:
                raise ConflictError(f"手机号 {new_phone} 已被其他学员占用", field="phone")
            patch["phone"] = new_phone

        if "preferred_duration" in patch and patch["preferred_duration"] is not None:
            if patch["preferred_duration"] not in DURATIONS:
                raise ValidationError(
                    f"每节课时长只能是 {DURATIONS} 分钟之一", field="preferred_duration"
                )

        if "preferred_weekdays" in patch:
            patch["preferred_weekdays"] = _normalize_weekdays(patch["preferred_weekdays"])

        for field, value in patch.items():
            # 偏好类字段允许显式清空（传 null）；其余字段 null 表示"不改"
            if value is not None or field in NULLABLE_PREFERENCES:
                setattr(student, field, value)

        # 地址变了但没给新坐标：必须重新 geocode，否则旧坐标会跟着新地址跑
        if patch.get("address"):
            city = student.city or self._coach_city(coach_id)
            point = self.map.geocode(str(patch["address"]), city or "")
            student.lng, student.lat = point.lng, point.lat

        self.db.flush()
        return student

    def _coach_city(self, coach_id: int) -> str | None:
        coach = self.db.get(Coach, coach_id)
        return coach.depot_city if coach is not None else None

    def change_status(self, coach_id: int, student_id: int, new_status: str) -> Student:
        if new_status not in set(StudentStatus):
            raise ValidationError(f"未知的学员状态：{new_status}", field="status")

        student = self.get(coach_id, student_id)
        if student.status == new_status:
            return student  # 幂等：重复点同一个按钮不该报错

        allowed = ALLOWED_TRANSITIONS.get(student.status, set())
        if new_status not in allowed:
            raise ConflictError(
                f"不允许把学员从「{student.status}」改成「{new_status}」",
                current=student.status,
                allowed=sorted(allowed),
            )

        student.status = new_status
        self.db.flush()
        return student

    def adjust_minutes(
        self,
        coach_id: int,
        student_id: int,
        *,
        driving_delta: int = 0,
        work_delta: int = 0,
        reason: str,
    ) -> Student:
        """教练手工修正课时。

        手册允许手工改，但要求可追溯：两个累计值都记 before/after，
        reason 写进 after，将来对账能解释"为什么这个学员多了 30 分钟"。
        """
        if driving_delta == 0 and work_delta == 0:
            raise ValidationError("调整量不能都为 0")
        if not (reason or "").strip():
            raise ValidationError("手工调整课时必须写原因（审计用）", field="reason")

        student = self.get(coach_id, student_id)
        before = {
            "driving_minutes": student.driving_minutes,
            "work_minutes": student.work_minutes,
        }
        new_driving = student.driving_minutes + driving_delta
        new_work = student.work_minutes + work_delta
        if new_driving < 0 or new_work < 0:
            raise ValidationError(
                "调整后课时不能为负数",
                driving_minutes=new_driving,
                work_minutes=new_work,
            )

        student.driving_minutes = new_driving
        student.work_minutes = new_work
        self.db.add(
            AuditLog(
                coach_id=coach_id,
                action="adjust_minutes",
                entity="student",
                entity_id=student.id,
                before=before,
                after={
                    "driving_minutes": new_driving,
                    "work_minutes": new_work,
                    "reason": reason.strip(),
                },
            )
        )
        self.db.flush()
        return student
