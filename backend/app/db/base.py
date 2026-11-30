"""SQLAlchemy 声明式基类。所有 ORM 模型都继承 Base，Alembic 靠它发现表。"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
