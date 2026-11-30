"""学员数据访问。只放查询与写入的 SQL 细节，不含业务规则。"""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Student


class StudentRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, student_id: int, coach_id: int) -> Student | None:
        stmt = select(Student).where(Student.id == student_id, Student.coach_id == coach_id)
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_phone(self, coach_id: int, phone: str) -> Student | None:
        stmt = select(Student).where(Student.coach_id == coach_id, Student.phone == phone)
        return self.db.execute(stmt).scalar_one_or_none()

    def search(
        self,
        coach_id: int,
        *,
        keyword: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Student]:
        stmt = select(Student).where(Student.coach_id == coach_id)
        if keyword:
            # 姓名模糊 + 手机号精确，两条一起 OR：教练通常记得住其中一样。
            # 用 or_() 而不是 `|`：在 Python 里 `|` 的优先级高于 `==`，
            # 写成 A | B == C 会被解析成 (A | B) == C，SQL 直接跑偏。
            like = f"%{keyword.strip()}%"
            stmt = stmt.where(or_(Student.name.ilike(like), Student.phone == keyword.strip()))
        if status:
            stmt = stmt.where(Student.status == status)
        stmt = stmt.order_by(Student.id).limit(limit).offset(offset)
        return list(self.db.execute(stmt).scalars())

    def count_by_status(self, coach_id: int, status: str) -> int:
        stmt = select(func.count(Student.id)).where(
            Student.coach_id == coach_id, Student.status == status
        )
        return int(self.db.execute(stmt).scalar_one())

    def add(self, student: Student) -> Student:
        self.db.add(student)
        self.db.flush()
        return student
