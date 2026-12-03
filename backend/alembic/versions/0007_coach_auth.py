"""教练注册：coaches 增加密码哈希

Revision ID: 0007_coach_auth
Revises: 0006_notification_delivery
Create Date: 2026-12-03

注册的教练要能登录，密码必须落库。演示账号仍然走 `.env`
（`AUTH_PHONE` / `AUTH_PASSWORD`），该账号的 password_hash 保持空。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_coach_auth"
down_revision: str | None = "0006_notification_delivery"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("coaches", sa.Column("password_hash", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("coaches", "password_hash")
