"""ORM 模型：coach / student / lesson / schedule / notification / map_cache / audit_log。

这里必须把 7 个模型全部 import 一次：Alembic 的 autogenerate 依赖
`Base.metadata` 已被填充，少 import 一个模块就会生成"少一张表"的迁移，
而且升级时不报错 —— 直到某个接口 500 才发现。
"""

from app.models.audit_log import AuditLog
from app.models.base import Base, TimestampMixin
from app.models.coach import Coach
from app.models.conversation import ChatMessage, Conversation
from app.models.enums import (
    DURATIONS,
    LessonSource,
    LessonStatus,
    LessonType,
    NotificationStatus,
    ScheduleStatus,
    StudentStatus,
)
from app.models.lesson import Lesson
from app.models.map_cache import MapCache
from app.models.notification import Notification
from app.models.schedule import Schedule
from app.models.student import Student

__all__ = [
    "DURATIONS",
    "AuditLog",
    "Base",
    "ChatMessage",
    "Coach",
    "Conversation",
    "Lesson",
    "LessonSource",
    "LessonStatus",
    "LessonType",
    "MapCache",
    "Notification",
    "NotificationStatus",
    "Schedule",
    "ScheduleStatus",
    "Student",
    "StudentStatus",
    "TimestampMixin",
]
