# Day 4 · 排课求解器 开发文档（M5）

> **For agentic workers:** 按任务顺序执行，每项勾掉 `- [ ]`。任务粒度 = 一个可独立验收的提交。
> 上游依据：实施计划 [§4.4 建模](2026-11-30-coach-agent-project-plan.md) · [§M5](2026-11-30-coach-agent-project-plan.md) · [design.md §7](../../design.md)

**Goal:** 给定「学员集合 + 日期范围 + 每人节数」，用 OR-Tools CP-SAT 排出满足全部硬约束、且**总驾车通勤最短**的课表；无解时能说清是谁、为什么。

**手册 Day 4 目标：** 排课求解器（OR-Tools 模型、离线数据跑通、结果解析）
**手册 Day 4 自检问题：**「给定学员和日期能否输出可行课表并解释目标值？」——所有验收围绕这一句。

**Architecture:** `scheduling/model.py`（CP-SAT 变量与约束）→ `scheduling/solver.py`（入参校验、求解、解析）→ `scheduling/validator.py`（**独立**重算 H1–H8，不复用建模代码）→ `scripts/demo_solve.py` / `POST /api/schedules/solve`。

**Tech Stack:** OR-Tools 9.x CP-SAT · 已有 `map_cache` 通勤矩阵（Day 3 预热结果）· pytest。

**Spec:** 手册 §智能排课 · design.md §7（H1–H8 映射表 + 目标函数）

## 进度（2026-12-03）

| 任务 | 状态 | 说明 |
|---|---|---|
| D4-1 安装 ortools | ✅ | 9.15.6755（+ numpy/pandas/protobuf），uv.lock 已更新 |
| D4-2 通勤矩阵 | ✅ | 复用 `map_cache`，缺失弧由 provider 补算 |
| D4-3 CP-SAT 模型 | ✅ | AddCircuit 每日回路；H1–H8 全部落地 |
| D4-4 求解与解析 | ✅ | 6 人 7 天 0.10–0.13 秒出解 |
| D4-5 独立校验器 | ✅ | 重算 H1–H8；随机 20 组全部一致 |
| D4-6 无解诊断 | ✅ | 逐个移除学员定位冲突源（实测精准指认了通州学员） |
| D4-7 CLI 与 API | ✅ | `scripts.demo_solve` + `POST /api/schedules/solve` |
| D4-8 验收与性能 | ✅ | 385 分钟目标值；fuzz 20 组：14 有解全过 / 6 无解有原因 |
| D4-9 文档与提交 | ✅ | design §7.7 实测、notes §4 踩坑、README |

**决策记录**：`students.availability`（JSONB，迁移 0003）存结构化时间偏好；回程计入成本但不约束收工时间；求解结果只落 `schedules`，**不生成 lessons**（等教练确认）。

**当前测试：77 passed**（Day 3 的 63 + 排课/校验 14）。

## Global Constraints

- 硬约束 H1–H8 一条都不能少；软偏好只在目标函数里加权，不能变成"可以违反"的借口。
- `travel[i][j]` 来自 Day 3 的缓存（已含 10 分钟缓冲），求解器**不许再加缓冲**。
- 每名学员每天最多 1 节；每名学员每周节数 `K_s` 由入参给定（默认 1）。
- 时长 ∈ {60,90,120}，由学员 `preferred_duration` 决定，未填时默认 90。
- 求解超时 30 秒；超时返回 `timeout` 而不是假装成功。
- 结果必须能被 `validator` 独立复核通过；**求解器自证清白不算数**。

---

## 1. 前置检查（开工前必须确认）

| 项 | 现状 | 处理 |
|---|---|---|
| `ortools` | ❌ 未安装 | `cd backend && uv add ortools`（会写 pyproject + uv.lock） |
| 通勤矩阵 | ✅ 21 条 `travel` 缓存（Day 3） | 求解前若缺弧，先跑 `warm_matrix` |
| 教练/学员数据 | ✅ 1 教练 + 6 学员（真实坐标） | — |
| `scheduling/` 目录 | 空（只有 `__init__.py`） | 本次填充 |
| 前端排课页 | 未做 | 不在 Day 4 范围（Day 7） |

## 2. 输入 / 输出契约

### 2.1 请求（CLI 与 API 共用同一个 dataclass）

```python
@dataclass(frozen=True)
class SolveRequest:
    coach_id: int
    start_date: date
    end_date: date
    student_ids: list[int]
    weekly_freq: int = 1            # 每人每周节数上限（H6）
    daily_max_minutes: int | None = None   # 空则取 coaches.daily_max_minutes（H7）
    daily_lesson_limit: int = 1     # 每人每天最多几节（手册：默认 1）
    default_duration: int = 90      # 学员未设置 preferred_duration 时用
    seed: int = 42                  # 固定随机种子，便于复现
    max_seconds: float = 30.0
```

### 2.2 输出

```python
@dataclass
class SolveResult:
    status: Literal["optimal", "feasible", "infeasible", "timeout"]
    objective_value: int | None          # 总通勤分钟 + λ1·偏好偏差
    total_travel_minutes: int | None     # 纯通勤，供验收对照
    days: list[DayPlan]                  # 按天展开
    infeasible: list[InfeasibleReason]   # status=infeasible 时给出

@dataclass
class DayPlan:
    date: date
    route: list[RouteStop]               # 按时间先后
    travel_minutes: int                  # 当天总通勤（含回程，见 §4 决策）

@dataclass
class RouteStop:
    student_id: int
    student_name: str
    start: str      # HH:MM
    end: str        # HH:MM
    duration_minutes: int
```

`objective_value` 与 `total_travel_minutes` 的关系必须写清：目标值 = 通勤 + λ1·软偏好偏差，验收时两者分别断言。

## 3. 模型（落到 `scheduling/model.py`）

### 3.1 集合与索引

- `S`：请求里的学员，**建模前过滤**，只保留 `status=active`；非活跃的记进 `skipped` 并说明原因（H1）。
- `D`：`start_date..end_date` 的每一天。
- `W`：按 ISO 周把 `D` 分组（H6 需要按周求和）。
- `0` 号节点 = 教练出发地；`1..n` = 学员。

### 3.2 变量

| 变量 | 类型 | 说明 |
|---|---|---|
| `y[s,d]` | Bool | 学员 s 在第 d 天有课 |
| `x[d,i,j]` | Bool | 第 d 天从 i 直接到 j（`AddCircuit`） |
| `st[s,d]` | Int[0, H-dur] | 开始分钟（相对 `work_start`） |
| `dur[s,d]` | Int | 时长，取 `AllowedAssignments` 限制在 {60,90,120} 且等于学员偏好 |
| `early[s,d]` / `late[s,d]` | Int | 软偏好偏差（早到/晚到），`dly = early + late` |

### 3.3 硬约束映射（H1–H8）

| 编号 | 写法 |
|---|---|
| H1 | `S` 先过滤；`y[s,d] = 0` for 非活跃 |
| H2 | 每天一个 `AddCircuit(x[d])`：一条路径串起当天所有有课的学员，天然不重叠 |
| H3 | `dur[s,d] ∈ {60,90,120}`；填了 `preferred_duration` 就锁死 |
| H4 | `0 ≤ st[s,d]` 且 `st[s,d] + dur[s,d] ≤ H`（H = work_end − work_start） |
| H5 | `st[j] ≥ st[i] + dur[i] + travel[i][j] − M(1 − x[i,j])`，`M = H + max_travel` |
| H6 | 每周 `w`：`Σ_{d∈w} y[s,d] ≤ weekly_freq` |
| H7 | 每天：`Σ_s y[s,d]·dur[s,d] ≤ daily_max_minutes` |
| H8-硬 | 允许的星期：`y[s,d] = 0`；允许时段：把 `st[s,d]` 的 domain 裁到窗口内 |
| H8-软 | `early ≥ pref_start − st`、`late ≥ st + dur − pref_end`（只在 `y=1` 时生效） |

### 3.4 目标

```text
minimize  Σ_{d,i,j} travel[i][j] · x[d,i,j] + λ1 · Σ early+late
```

`λ1 = 1`（1 分钟偏好偏差 ≈ 1 分钟通勤）。求解参数：`max_time_in_seconds=30`、`num_search_workers=4`、`random_seed` 可配。

## 4. 待确认的建模决策（见文末"待你拍板"）

1. 硬性时间偏好用结构化入参还是先不做；
2. 目标里是否计入"回程"（最后一节课 → 出发地）；
3. 是否同时交付 `POST /api/schedules/solve`；
4. 求解结果是否直接落 `lessons`。

## 5. 任务清单

### Task D4-1：装依赖并确认 CP-SAT 可用（10min）

```powershell
cd backend
uv add ortools
uv run python -c "from ortools.sat.python import cp_model; print(cp_model.__name__)"
```

验收：能 import，且 `uv.lock` 有变化（要提交）。

### Task D4-2：把通勤矩阵读成 `travel[i][j]`（30min）

**Files:** `scheduling/matrix.py`

- [ ] 从 `map_cache` 读 `travel` 类缓存，构造 `list[list[int]]`
- [ ] 缺失弧时调用 provider 补算（会写缓存），并统计"补算了几条"
- [ ] 节点顺序 = `[出发地] + 学员(按 id)`，与 `warm_matrix` 保持一致

验收：`python -m scripts.demo_solve --dry-run-matrix` 打印矩阵摘要，缺弧数 = 0。

### Task D4-3：CP-SAT 模型（2h）

**Files:** `scheduling/model.py`

- [ ] 按 §3 建变量与约束；每个约束单独一个 `_add_hN(...)` 方法，便于对照验收
- [ ] H8 硬偏好的星期过滤在"建变量前"做（早剪枝，比建完再约束快）

验收：单测 `test_model_feasible.py`：3 学员 3 天，能解出 `y[s,d]` 组合。

### Task D4-4：求解与解析（1.5h）

**Files:** `scheduling/solver.py`

- [ ] 入参校验：日期范围、学员 ≤ 20、active、时长档位
- [ ] `solver.Solve(model)` + 超时处理，返回 §2.2 的 `SolveResult`
- [ ] 解析：从 `st[s,d]`/`y[s,d]` 还原按天课表与路线，计算每天通勤

验收：`pytest tests/unit/test_scheduler.py -v` 全绿。

### Task D4-5：独立校验器（1h）

**Files:** `scheduling/validator.py`

- [ ] 只吃"输入 + 结果"，重算 H1–H8 与目标值，**不复用模型代码**
- [ ] 返回 `list[Violation]`，空列表 = 通过
- [ ] 随机 20 组参数跑"求解 → 校验"，必须全通过

验收：`python -m scripts.demo_solve --fuzz 20` 输出 `validator: 20/20 passed`。

### Task D4-6：无解诊断（1.5h）

**Files:** `scheduling/diagnose.py`

- [ ] 对每个学员加 `assume[s]`，求解后取最小冲突集
- [ ] 输出"张伟：硬性可上课日与周期无交集"这种可读原因
- [ ] 兜底：最小冲突集解不出时，退化成"逐个剔除学员重试"，仍要给出至少一个原因

验收：构造无解用例（学员只在周日可上课，而周期只有周一到周六）→ 返回该学员 + 原因，不 500。

### Task D4-7：CLI 与 API（1h）

**Files:** `scripts/demo_solve.py`、`app/api/routes/schedules.py`、`scheduling/service.py`

- [ ] CLI：`--students 6 --days 7 --weekly-freq 1`，打印课表 + 目标值 + 耗时 + validator 结果
- [ ] API：`POST /api/schedules/solve`，把结果写 `schedules` 表（`status=solved`），返回 schedule_id
- [ ] 无解时 API 仍返回 200，`status=infeasible` + 原因列表（业务无解不是 HTTP 错误）

验收：curl 一次能拿到 `{"schedule_id":1,"status":"solved","objective_value":...,"total_travel_minutes":...}`。

### Task D4-8：验收与性能（30min）

```powershell
python -m scripts.demo_solve --students 6 --days 7 --weekly-freq 1
python -m pytest tests/unit/test_scheduler.py tests/unit/test_validator.py -v
```

- [ ] 6 学员 / 7 天 / 每人 1 次：**≤30 秒**出解，`validator` 全绿
- [ ] 目标值可打印，且与"按结果逐段累加"一致（±1 分钟）
- [ ] 固定 `seed` 跑 10 次，目标值差异 < 5%（CP-SAT 多线程不保证完全确定，需在文档说明）
- [ ] 无解用例返回学员 + 原因

### Task D4-9：文档与提交

- [ ] design.md §7 补"实际求解耗时/目标值"的真实数字
- [ ] notes.md 增加"CP-SAT 建模踩坑"（至少一条：`AddCircuit` 与自环）
- [ ] 两个提交：`feat(schedule): cpsat model, validator, infeasibility diagnosis` + `docs: ...`

## 6. 风险与坑

| 风险 | 症状 | 对策 |
|---|---|---|
| `AddCircuit` 要求每个节点度数守恒 | 模型无解但约束看着都对 | 每天把"没课的学员"排除在节点外；出发地自环允许 |
| 大 M 太小 | 求解出"瞬移"方案，validator 抓到 | `M = H + max_travel`，且用 validator 兜底 |
| 软偏好线性化写错 | 目标值偏大或恒等于 0 | 单测断言"偏好窗口内 dly=0、窗口外 dly>0" |
| 缺弧 | 求解器用 0 分钟，方案不可行 | 建模前断言矩阵无缺失（D4-2） |
| CP-SAT 结果非确定 | 两次跑目标值不同 | 固定 seed + 容忍 5% + 文档声明 |
| 旅行时间含缓冲重复计算 | 6 人排不下 | 矩阵来自缓存，求解器不再加 10 分钟 |

## 7. 完成定义（DoD）

1. 6 学员 / 7 天 / 每周 1 次，≤30s 出解，`validator` 20/20；
2. 目标值 = 通勤 + 偏好偏差，可复现（±5%）；
3. 无解场景给出可读原因；
4. API 能落 `schedules` 表并返回 schedule_id；
5. 测试新增 ≥10 条；文档与 notes 更新；两个提交。
