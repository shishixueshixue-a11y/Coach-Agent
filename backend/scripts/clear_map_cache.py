"""清空地图缓存。

什么时候该清：
- 换了地图 provider（mock ↔ amap）或 bump 了缓存版本号；
- 回填/修正了经纬度（旧坐标算出的时间全部作废）；
- 高德报告某条路况异常，想强制重算；
- 发现通勤分钟数明显不对，排查前先排除缓存因素。

用法：
    python -m scripts.clear_map_cache --all
    python -m scripts.clear_map_cache --kind travel
    python -m scripts.clear_map_cache --older-than 30
"""

from __future__ import annotations

import argparse

from sqlalchemy import text

from app.db.session import SessionLocal

KINDS = ("geocode", "travel", "matrix")


def main() -> int:
    parser = argparse.ArgumentParser(description="清理地图缓存")
    parser.add_argument("--all", action="store_true", help="清空全部缓存")
    parser.add_argument("--kind", choices=KINDS, help="只清某一类")
    parser.add_argument("--older-than", type=int, metavar="DAYS", help="只清 N 天前写入的")
    args = parser.parse_args()

    if not (args.all or args.kind or args.older_than):
        parser.print_help()
        print("\n必须指定 --all / --kind / --older-than 之一（防止手滑清库）")
        return 1

    where: list[str] = []
    params: dict[str, object] = {}
    if args.kind:
        where.append("kind = :kind")
        params["kind"] = args.kind
    if args.older_than:
        where.append("created_at < now() - make_interval(days => :days)")
        params["days"] = args.older_than

    clause = f" where {' and '.join(where)}" if where else ""
    with SessionLocal() as db:
        removed = db.execute(text(f"delete from map_cache{clause}"), params).rowcount
        db.commit()
        remaining = db.execute(text("select count(*) from map_cache")).scalar()

    print(f"[clear] 删除 {removed} 行；剩余 {remaining} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
