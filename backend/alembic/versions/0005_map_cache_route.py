"""map_cache 支持 route（驾车折线）

Revision ID: 0005_map_cache_route
Revises: 0004_conversations
Create Date: 2026-12-03

为什么单独一个迁移：`ck_map_cache_kind` 是 CHECK 约束，加取值必须改约束，
否则 `MapCacheStore.put(kind="route", ...)` 会撞 CheckViolation ——
表现是"缓存写成功但读不到"，之前踩过一次，这里保持同样的小步迁移节奏。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_map_cache_route"
down_revision: str | None = "0004_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KINDS = "('geocode','travel','matrix','route')"


def upgrade() -> None:
    op.drop_constraint("ck_map_cache_kind", "map_cache", type_="check")
    op.create_check_constraint("ck_map_cache_kind", "map_cache", f"kind IN {_KINDS}")


def downgrade() -> None:
    op.drop_constraint("ck_map_cache_kind", "map_cache", type_="check")
    op.create_check_constraint(
        "ck_map_cache_kind", "map_cache", "kind IN ('geocode','travel','matrix')"
    )
