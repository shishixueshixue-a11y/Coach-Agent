"""map_cache.kind 增加 travel

Revision ID: 0002_map_cache_travel
Revises: af536d26650f
Create Date: 2026-12-03

背景：Day 3 接高德时，缓存键分成三类 —— geocode / travel / matrix。
初版 CHECK 写的是 'route'（预留的是整条路线 polyline），但排课只需要
两点驾车分钟数，语义上 'travel' 更准确。这条迁移把约束改过来。

注意：autogenerate 检测不到 CheckConstraint 的变化，这个文件是手写的。
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_map_cache_travel"
down_revision: str | None = "af536d26650f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_map_cache_kind", "map_cache", type_="check")
    op.create_check_constraint(
        "ck_map_cache_kind", "map_cache", "kind IN ('geocode','travel','matrix')"
    )


def downgrade() -> None:
    # 回滚前先把 travel 行删掉，否则恢复旧约束会失败
    op.execute("delete from map_cache where kind = 'travel'")
    op.drop_constraint("ck_map_cache_kind", "map_cache", type_="check")
    op.create_check_constraint(
        "ck_map_cache_kind", "map_cache", "kind IN ('geocode','route','matrix')"
    )
