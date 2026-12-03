"""通知增加手机号快照与通道附加信息

Revision ID: 0006_notification_delivery
Revises: 0005_map_cache_route
Create Date: 2026-12-03

两列都是"发送时的事实"，补上之后才能做两件事：
1. 学员换号后仍能还原历史通知发给谁（phone）；
2. 验证码通道需要保存阿里云返回的 out_id 才能核验（payload）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_notification_delivery"
down_revision: str | None = "0005_map_cache_route"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("phone", sa.String(length=20), nullable=True))
    op.add_column(
        "notifications",
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("notifications", "payload")
    op.drop_column("notifications", "phone")
