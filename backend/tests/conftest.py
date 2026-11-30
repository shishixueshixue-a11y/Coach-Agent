"""测试夹具。

关键设计：**每个测试跑在一个外层事务里，结束回滚**。
这样测试可以随便 commit（service 内部也会 flush），但库里的种子数据一行都不会变，
下次跑测试还是干净的 —— 不需要 truncate，也不需要独立的测试库。
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.db.session import engine
from app.models import Coach, Student
from app.providers.map.mock import MockMapProvider


@pytest.fixture
def db() -> Session:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def coach(db: Session) -> Coach:
    coach = Coach(
        name="测试教练",
        phone="13911112222",
        depot_address="北京市朝阳区望京SOHO",
        depot_city="北京",
        depot_lng=116.4815,
        depot_lat=39.9964,
    )
    db.add(coach)
    db.commit()
    return coach


@pytest.fixture
def map_provider() -> MockMapProvider:
    return MockMapProvider()


@pytest.fixture
def student_wangjing(db: Session, coach: Coach) -> Student:
    """望京的学员（教练出发地附近）。"""
    student = Student(
        coach_id=coach.id,
        name="李明",
        phone="13800138001",
        address="北京市朝阳区望京西园三区",
        city="北京",
        lng=116.4815,
        lat=39.9964,
        purchased_minutes=360,
        preferred_duration=60,
    )
    db.add(student)
    db.commit()
    return student


@pytest.fixture
def student_zhongguancun(db: Session, coach: Coach) -> Student:
    """中关村的学员（西北方向，离望京直线 14km，用于制造通勤冲突）。"""
    student = Student(
        coach_id=coach.id,
        name="王芳",
        phone="13800138002",
        address="北京市海淀区中关村大街",
        city="北京",
        lng=116.3168,
        lat=39.9836,
        purchased_minutes=720,
        preferred_duration=90,
    )
    db.add(student)
    db.commit()
    return student
