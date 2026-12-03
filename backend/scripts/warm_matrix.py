"""预热通勤矩阵：把「教练出发地 + 全部活跃学员」两两之间的驾车时间算好并落缓存。

为什么需要它：排课求解时如果现算 N×N，6 个学员就要 42 次 API 调用，
加上求解器的 30 秒超时，基本必然超时。提前预热之后，求解阶段全是缓存命中。

用法：
    python -m scripts.warm_matrix            # 用 .env 里的 MAP_PROVIDER
    python -m scripts.warm_matrix --coach 1  # 指定教练
    python -m scripts.warm_matrix --refetch  # 强制重算（换 provider 或修了坐标后）
"""

from __future__ import annotations

import argparse
import time

from app.db.session import SessionLocal
from app.models import Coach, Student
from app.models.enums import StudentStatus
from app.providers.map import GeoPoint, get_map_provider


def main() -> int:
    parser = argparse.ArgumentParser(description="预热地图通勤矩阵")
    parser.add_argument("--coach", type=int, default=None, help="教练 id，默认取第一个")
    parser.add_argument(
        "--refetch",
        action="store_true",
        help="清掉进程内缓存后重算（数据库缓存仍会命中，除非手工清 map_cache 表）",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        query = db.query(Coach).order_by(Coach.id)
        coach = query.filter(Coach.id == args.coach).first() if args.coach else query.first()
        if coach is None:
            print("!! 找不到教练，先跑 python -m scripts.seed")
            return 1

        students = (
            db.query(Student)
            .filter(Student.coach_id == coach.id, Student.status == StudentStatus.ACTIVE)
            .order_by(Student.id)
            .all()
        )
        if not students:
            print("!! 该教练名下没有活跃学员")
            return 1

        points: list[tuple[str, GeoPoint]] = [
            (f"出发地({coach.depot_address})", GeoPoint(coach.depot_lng, coach.depot_lat))
        ]
        for s in students:
            if s.lng is None or s.lat is None:
                print(f"!! 学员 {s.name} 没有坐标，跳过（重新保存一次地址即可触发 geocode）")
                continue
            points.append((s.name, GeoPoint(s.lng, s.lat)))

        provider = get_map_provider()
        print(f"[warm] provider = {provider.name}，节点数 = {len(points)}")

        start = time.perf_counter()
        matrix: list[list[int | None]] = [[None] * len(points) for _ in points]

        for i in range(len(points)):
            for j in range(i + 1, len(points)):
                minutes = provider.travel_minutes(points[i][1], points[j][1])
                matrix[i][j] = matrix[j][i] = minutes

        elapsed = time.perf_counter() - start

    # 表头：每个节点一个字母，避免中文列名把表格撑爆
    labels = [chr(ord("A") + i) for i in range(len(points))]
    print("\n[warm] 通勤矩阵（分钟，已含 10 分钟缓冲）")
    print("      " + "".join(f"{label:>6}" for label in labels))
    for i, (name, _) in enumerate(points):
        row = "".join(f"{('-' if v is None else v):>6}" for v in matrix[i])
        print(f"  {labels[i]} {row}   {name}")

    pairs = len(points) * (len(points) - 1) // 2
    stats = getattr(provider, "stats", None)
    print(f"\n[warm] 共 {pairs} 对节点，耗时 {elapsed:.2f}s")
    if stats:
        print(
            f"[warm] 缓存命中：内存 {stats['hit_memory']} / "
            f"数据库 {stats['hit_store']} / 未命中 {stats['miss']}"
        )
    print("[warm] 完成。排课求解时这些值会直接命中缓存。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
