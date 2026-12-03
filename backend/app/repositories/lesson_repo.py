"""课程数据访问。冲突校验需要「同日相邻课」，这个查询单独放这里。"""

from __future__ import annotations

from datetime import date as date_type

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Lesson
from app.models.enums import LessonStatus


class LessonRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, lesson_id: int, coach_id: int) -> Lesson | None:
        stmt = select(Lesson).where(Lesson.id == lesson_id, Lesson.coach_id == coach_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def list_on_day(self, coach_id: int, day: date_type) -> list[Lesson]:
        """某教练某天的全部有效课程（已取消的不算），按开始时间排序。

        冲突校验只关心同一天的相邻课：跨天的课在物理上不可能重叠，
        按天取数还能让这条 SQL 正好走 ix_lessons_coach_date_start 索引。
        """
        stmt = (
            select(Lesson)
            .where(
                Lesson.coach_id == coach_id,
                Lesson.date == day,
                Lesson.status != LessonStatus.CANCELLED,
            )
            .order_by(Lesson.start_at)
        )
        return list(self.db.execute(stmt).scalars())

    def search(
        self,
        coach_id: int,
        *,
        day: date_type | None = None,
        date_from: date_type | None = None,
        date_to: date_type | None = None,
        student_id: int | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[Lesson]:
        stmt = select(Lesson).where(Lesson.coach_id == coach_id)
        if day is not None:
            stmt = stmt.where(Lesson.date == day)
        if date_from is not None:
            stmt = stmt.where(Lesson.date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Lesson.date <= date_to)
        if student_id is not None:
            stmt = stmt.where(Lesson.student_id == student_id)
        if status is not None:
            stmt = stmt.where(Lesson.status == status)
        stmt = stmt.order_by(Lesson.start_at).limit(limit).offset(offset)
        return list(self.db.execute(stmt).scalars())

    def add(self, lesson: Lesson) -> Lesson:
        self.db.add(lesson)
        self.db.flush()
        return lesson
