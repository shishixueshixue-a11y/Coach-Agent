"""用真实地图服务回填教练与学员的经纬度。

为什么必须做：种子数据里的坐标最初来自 Mock 的内置地标表，偏差可达 1 公里。
参数一旦换成高德真实驾车时间，却还用旧坐标，算出来的"通勤分钟"就是伪数据 ——
而且看不出问题，因为流程完全正常。

用法：
    python -m scripts.backfill_coords --dry-run   # 只对比，不写库（先跑这个）
    python -m scripts.backfill_coords             # 真正回填
    python -m scripts.backfill_coords --clear-cache  # 回填后清空 map_cache（推荐）
"""

from __future__ import annotations

import argparse

from app.db.session import SessionLocal
from app.models import Coach, Student
from app.providers.map import GeoPoint, get_map_provider
from app.providers.map.errors import MapServiceError
from app.providers.map.mock import haversine_km


def delta_meters(a: GeoPoint | None, b_lng: float | None, b_lat: float | None) -> float | None:
    if a is None or b_lng is None or b_lat is None:
        return None
    return haversine_km(a, GeoPoint(b_lng, b_lat)) * 1000


def main() -> int:
    parser = argparse.ArgumentParser(description="回填真实经纬度")
    parser.add_argument("--dry-run", action="store_true", help="只打印对比，不写库")
    parser.add_argument("--clear-cache", action="store_true", help="回填后清空 map_cache")
    args = parser.parse_args()

    provider = get_map_provider()
    print(f"[backfill] provider = {provider.name}，dry_run = {args.dry_run}")

    failures = 0
    changed = 0

    with SessionLocal() as db:
        coach = db.query(Coach).order_by(Coach.id).first()
        if coach is None:
            print("!! 库里没有教练，先跑 python -m scripts.seed")
            return 1

        print(f"\n[backfill] 教练出发地：{coach.depot_address}")
        try:
            point = provider.geocode(coach.depot_address, coach.depot_city)
            old = GeoPoint(coach.depot_lng, coach.depot_lat)
            d = delta_meters(point, coach.depot_lng, coach.depot_lat)
            print(f"  旧：{old.lng:.6f},{old.lat:.6f}")
            print(f"  新：{point.lng:.6f},{point.lat:.6f}  (位移 {d:.0f} 米)")
            if not args.dry_run:
                coach.depot_lng, coach.depot_lat = point.lng, point.lat
            changed += 1
        except MapServiceError as exc:
            print(f"  !! 解析失败：{exc.message}")
            failures += 1

        students = db.query(Student).order_by(Student.id).all()
        print(f"\n[backfill] 学员共 {len(students)} 人")
        for student in students:
            try:
                point = provider.geocode(student.address, student.city or coach.depot_city)
            except MapServiceError as exc:
                print(f"  !! {student.name} 解析失败：{exc.message}")
                failures += 1
                continue

            d = delta_meters(point, student.lng, student.lat)
            note = "" if d is None else f"  位移 {d:.0f} 米"
            print(
                f"  {student.name:<4} {student.address[:22]:<22} "
                f"→ {point.lng:.6f},{point.lat:.6f}{note}"
            )
            if not args.dry_run:
                student.lng, student.lat = point.lng, point.lat
            changed += 1

        if args.dry_run:
            db.rollback()
            print(f"\n[backfill] dry-run：未写库，共对比 {changed} 个点，失败 {failures} 个")
            return 0 if failures == 0 else 2

        db.commit()
        print(f"\n[backfill] 已回填 {changed} 个点，失败 {failures} 个")

    if args.clear_cache:
        from sqlalchemy import text

        with SessionLocal() as db:
            removed = db.execute(text("delete from map_cache")).rowcount
            db.commit()
        print(f"[backfill] 已清空 map_cache（删除 {removed} 行）——旧坐标算出的时间不能再用")

    if failures:
        print("[backfill] 有失败项，请人工核对地址后重跑")
        return 2
    print("[backfill] 完成。建议接着跑：python -m scripts.warm_matrix")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
