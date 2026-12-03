"""学员偏好：星期偏好

Revision ID: 0008_student_weekdays
Revises: 0007_coach_auth
Create Date: 2026-12-03

`preferred_weekdays` 存 [1..7] 的数组（1=周一），空表示不限。
时长偏好已经有 `preferred_duration`，这次只补星期维度。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_student_weekdays"
down_revision: str | None = "0007_coach_auth"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "students",
        sa.Column("preferred_weekdays", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("students", "preferred_weekdays")
