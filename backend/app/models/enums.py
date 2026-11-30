"""全系统枚举的唯一来源。

为什么要有一个集中文件：状态字符串既出现在 ORM 的 CHECK 约束里，又出现在
service 的判断里，还出现在 API 的响应里。三处各写一遍字符串，迟早漂移。
这里定义一次，CHECK 约束和业务代码都从它生成。
"""

from enum import StrEnum

# 课时档位：手册规定每节课只能是这三档，不允许其他值
DURATIONS: tuple[int, ...] = (60, 90, 120)


class StudentStatus(StrEnum):
    """学员状态。只有 ACTIVE 能进排课候选集。"""

    ACTIVE = "active"
    PAUSED = "paused"
    GRADUATED = "graduated"
    DELETED = "deleted"  # 软删除：保留历史课程，不物理删


class LessonType(StrEnum):
    """课型。lesson = 授课（产生驾驶课时）；event = 个人事务（产生工作课时）。"""

    LESSON = "lesson"
    EVENT = "event"


class LessonStatus(StrEnum):
    """课程状态。

    手册只定义了「待确认 / 学生已确认」，另外两个是本项目的补充：
    - COMPLETED：没有它，累计课时就没有触发点；
    - CANCELLED：删除与取消需要留痕，不能物理删。
    """

    PENDING = "pending"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class ScheduleStatus(StrEnum):
    """排课任务状态（Day 4 起使用）。"""

    DRAFT = "draft"
    SOLVED = "solved"
    CONFIRMED = "confirmed"
    APPLIED = "applied"
    FAILED = "failed"


class LessonSource(StrEnum):
    """课程来源，用于区分手工录入、Agent 创建、排课器生成。"""

    MANUAL = "manual"
    AGENT = "agent"
    SCHEDULE = "schedule"


class NotificationStatus(StrEnum):
    """通知状态。P0 用 mock，状态流转与真实短信保持一致。"""

    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    DELIVERED = "delivered"
    CONFIRMED = "confirmed"


def in_clause(values: type[StrEnum] | tuple[str, ...]) -> str:
    """把枚举/元组渲染成 SQL 的 IN 列表，供 CheckConstraint 使用。"""
    items = list(values)
    return ", ".join(f"'{item}'" for item in items)
