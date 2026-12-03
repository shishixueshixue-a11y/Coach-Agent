"""students 增加 availability（结构化硬性/软性时间偏好）

Revision ID: 0003_student_availability
Revises: 0002_map_cache_travel
Create Date: 2026-12-03

背景：求解器需要的是"允许的星期 + 允许时段 + 偏好时段"这类结构化条件，
而 students.time_preference_hard 是自由文本（"仅周一三五 8:00-18:00"），
只有 LLM 能读懂。所以加一列 JSONB 存结构化结果，Day 6 由 LLM 从自由文本生成。

结构示例：
    {"allowed_days": [1, 3, 5],
     "allowed_window": ["08:00", "18:00"],
     "preferred_window": ["14:00", "18:00"]}
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_student_availability"
down_revision: str | None = "0002_map_cache_travel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "students",
        sa.Column("availability", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("students", "availability")
