# Day 1 – Day 2 执行清单（需求设计 + 数据层与基础业务）

> **For agentic workers:** 本清单按任务执行，每完成一项勾掉 `- [ ]`。任务粒度 = 一个可独立验收的提交。配合 [实施计划](2026-11-30-coach-agent-project-plan.md) 使用：本文件＝手册 Day 1/Day 2 的裁剪视图，实施计划＝完整决策依据。

**Goal:** 交付可评审的设计说明（ER / 状态机 / 对话图 / CP-SAT 定义 / 接口契约），并把数据库、种子数据、学员与课程 CRUD、冲突校验、状态机跑通到"脚本能独立完成增删改查"。

**Architecture:** `api → services → repositories → models`，`services → providers（地图/短信/LLM）`。Day 2 只落数据层与业务层，不碰 Agent 与求解器；通勤时间由 `MapProvider` 抽象提供，Day 2 先用 Mock，Day 3 换高德而不改业务代码。

**Tech Stack:** Python 3.12 · uv · FastAPI · SQLAlchemy 2.0（同步 Session）· Alembic · PostgreSQL 17（Docker）· pytest。

**Spec:** `F:\Agent 项目实战｜陪练教练智能助手.md`（手册，唯一口径）+ [docs/design.md](../../design.md)

## 下次开机：三分钟接上

```powershell
cd C:\Users\ASUS\Desktop\Coach-Agent
docker compose -f deploy/docker-compose.dev.yml up -d db   # 容器不会开机自启，必须手动起
docker compose -f deploy/docker-compose.dev.yml ps         # 等到 (healthy)

cd backend
.\.venv\Scripts\python.exe -m pytest -q                    # 期望 47 passed
.\.venv\Scripts\python.exe -m scripts.demo_crud            # 期望 ALL CHECKS PASSED (13 项)
```

- 数据不会丢：库在命名卷 `deploy_pgdata` 里，`docker compose down`（不加 `-v`）也保留；换电脑才需要 `pg_dump`。
- 当前库状态：1 教练 / 6 学员 / 5 课程（4 节课 + 1 条个人事务），`notifications`、`audit_logs` 为空属正常（Day 6 才有数据）。
- **下一个任务 = Day 3（M4 高德接入）**，开工前只差一件事：把「Web 服务」类型的 `AMAP_KEY` 写进 `.env`，再把 `MAP_PROVIDER=mock` 改成 `amap`。
- 若 Key 还没申请，可先做 Day 3 的代码骨架（`AmapProvider` + `map_cache` 两级缓存 + `warm_matrix` 预热脚本），Key 到手直接验证。

## 进度（2026-12-01 更新）

| 阶段 | 状态 | 提交 |
|---|---|---|
| D2-1 起库（含 5432→5433 端口冲突处理） | ✅ | `fdbd547` |
| D2-2 模型 7 张表 | ✅ | `fdbd547` |
| D2-3 Alembic 迁移（可升可降） | ✅ | `fdbd547` |
| D2-4 种子数据（幂等） | ✅ | `fdbd547` |
| D2-5 学员 CRUD | ✅ | `fbbf6fe` |
| D2-6 课程 CRUD | ✅ | `fbbf6fe` |
| D2-7 冲突校验（Mock 地图） | ✅ | `fbbf6fe` |
| D2-8 状态机接线 | ✅ | `fbbf6fe` |
| D2-9 脚本化验收（13 项） | ✅ | `fbbf6fe` |
| D2-10 提交 | ✅ | `fbbf6fe` |
| D1-1 口径裁定（D-1/D-2/D-3） | ✅ | 见 design.md §1.1 |
| D1-2 ER 图 + 索引清单 | ✅ | design.md §4（Mermaid） |
| D1-3 状态机 + 迁移表 | ✅ | design.md §5 |
| D1-4 对话状态图 + interrupt 契约 | ✅ | design.md §6 |
| D1-5 排课模型 H1–H8 映射 | ✅ | design.md §7 |
| D1-6 接口契约 | ✅ | [api.md](../../api.md) |
| D1-7 20 条对话验收用例 | ✅ | [dialogue-cases.md](../../dialogue-cases.md) |
| D1-8 自检与提交 | ✅ | `docs: design spec, er diagram, dialog state machine, cpsat model` |

> Day 2 实际验收命令（干净库可全跑）：
> ```powershell
> cd backend
> .venv\Scripts\python.exe -m alembic upgrade head
> .venv\Scripts\python.exe -m scripts.seed
> .venv\Scripts\python.exe -m pytest -q          # 47 passed
> .venv\Scripts\python.exe -m scripts.demo_crud  # ALL CHECKS PASSED (13 项)
> ```


## Global Constraints

- 环境变量只从仓库根 `.env` 读（[backend/app/config.py](../../../backend/app/config.py) 已实现）；`No` 提交密钥。
- 课程时长只能是 `60 / 90 / 120` 分钟，且必须等于 `end_at - start_at`。
- 手机号校验：`^1[3-9]\d{9}$`。
- 枚举值全系统固定：lesson.status = `pending|confirmed|completed|cancelled`；student.status = `active|paused|graduated|deleted`；lesson.type = `lesson|event`。
- 只有 `active` 学员可排课；每名学员每天最多 1 节课。
- 单教练建模，但每张业务表都带 `coach_id`（P1 多教练留路）。
- 时间统一用 `Asia/Shanghai`；落库 `TIMESTAMPTZ`（UTC 存储），显示层转本地。
- 教练确认排课方案前，系统不得产生任何通知记录。

---

## 0. 先对齐三处口径（否则 Day 2 建表返工）

手册与实施计划存在 3 处不一致，**必须在 Day 1 写进 design.md 并保持全系统一致**：

| 编号 | 手册要求 | 当前计划 | 本清单裁定 |
|---|---|---|---|
| D-1 | 学员表含「累计工作时长」与「累计驾驶时长」两列；P0 验收要求"工作与驾驶两类课时按 60/90/120 档位正确累计" | `students.accumulated_minutes` 单列 | `students` 拆成 `driving_minutes` + `work_minutes`；`coaches` 也加 `work_minutes`（承接无学员的个人事务）。`type=lesson` 完成 → 累加 `driving_minutes`；`type=event` 且有 `student_id` → 累加 `students.work_minutes`；`type=event` 且无 `student_id` → 累加 `coaches.work_minutes` |
| D-2 | 教练「出发地点必填，包括城市」 | `depot_address/depot_lng/depot_lat`，无城市 | 增加 `coaches.depot_city`，非空；高德 geocode 与 `city` 参数都要用它 |
| D-3 | 手册只定义「待确认 / 学生已确认」 | 计划补充 `completed` / `cancelled` | 保留 4 态；理由写进 design.md §5：没有"已完成"就没有累计课时的触发点 |

---

## 1. 文件结构（Day 1 / Day 2 只动这些）

```text
docs/
├─ design.md                                  # 修改：补 7 处【填写】+ 三处口径裁定
├─ dialogue-cases.md                          # 新建：20 条对话验收用例
└─ api.md                                     # 新建：接口契约草案（OpenAPI 风格表格）

backend/
├─ alembic.ini                                # 新建
├─ alembic/env.py                             # 新建：接 settings.database_url
├─ alembic/versions/0001_init.py              # 新建：7 张表
├─ app/models/base.py                         # 修改：Base + 公共列（id/created_at/updated_at）
├─ app/models/coach.py                        # 新建
├─ app/models/student.py                      # 新建
├─ app/models/lesson.py                       # 新建
├─ app/models/schedule.py                     # 新建
├─ app/models/notification.py                 # 新建
├─ app/models/map_cache.py                    # 新建
├─ app/models/audit_log.py                    # 新建
├─ app/schemas/student.py                     # 新建
├─ app/schemas/lesson.py                      # 新建
├─ app/repositories/student_repo.py           # 新建
├─ app/repositories/lesson_repo.py            # 新建
├─ app/services/student_service.py            # 新建
├─ app/services/lesson_service.py             # 新建
├─ app/providers/map/base.py                  # 新建：MapProvider Protocol + GeoPoint
├─ app/providers/map/mock.py                  # 新建：MockMapProvider（Day 3 换高德）
├─ app/services/errors.py                     # 新建：ConflictError / ValidationError / NotFoundError
├─ app/api/routes/students.py                 # 新建
├─ app/api/routes/lessons.py                  # 新建
├─ scripts/seed.py                            # 新建
├─ scripts/demo_crud.py                       # 新建：Day 2 验收脚本
├─ tests/conftest.py                          # 新建：临时库 fixture
├─ tests/unit/test_student_service.py         # 新建
├─ tests/unit/test_lesson_conflicts.py        # 新建
├─ tests/unit/test_status_machine.py          # 新建
└─ tests/unit/test_duration_rules.py          # 新建
```

---

# Day 1 · 需求分析与方案设计（≈6h）

> 手册自检问题：**"能否讲清每个功能的输入、输出与异常分支？"**
> 硬门槛：随便挑"改课"，2 分钟内讲完输入 → 校验 → 状态变化 → 通知副作用 → 失败回滚。

### Task D1-1：口径裁定与领域词汇表（30min）

**Files:** Modify `docs/design.md:6-12`

- [ ] 把 §0 的 D-1/D-2/D-3 三行写进 design.md §1「范围」下方，标注"与手册的差异 + 理由"
- [ ] 加一张词汇表，固定 5 个词：教练 / 学员 / 课程（`lesson`）/ 个人事务（`event`）/ 课表；明确 `event` 占时间但**不参与通勤缓冲**
- [ ] 明确课时口径：`driving_minutes` 只由 `lesson` 完成累加；`work_minutes` 由 `event` 完成累加；两者都可被"手工调整"（写 `audit_logs`）

**验收：** 读 design.md §1 能回答"个人事务算不算课时？算哪一种？进不进通勤约束？"

### Task D1-2：ER 图（1h）

**Files:** Modify `docs/design.md:38-46` 的【填写】

- [ ] 用 Mermaid `erDiagram` 画 8 张表：`coaches`、`students`、`lessons`、`schedules`、`notifications`、`map_cache`、`audit_logs`（+ 可选 `idempotency_keys`）
- [ ] 每个字段标类型；标出 FK 与 `ON DELETE` 行为（`students` 用软删除 `status=deleted`，不物理删，避免历史课程断链）
- [ ] 写索引清单与理由：

```text
lessons(coach_id, date)          支撑日历按天查询 + 冲突校验取相邻课
lessons(schedule_id)             排课结果回滚/重排
students(coach_id, phone) UNIQUE 手册要求同号唯一，但允许多教练各有一个
map_cache(cache_key) UNIQUE      幂等写入缓存
notifications(lesson_id)         一节课查到全部通知历史
```

- [ ] 标出为什么 `lessons.student_id` 可空（`type=event`），并说明空值时通勤缓冲跳过

**验收：** GitHub 渲染正常；`lessons` 与 `students` 的基数（1:N）与 `schedules` 的关系一眼能看懂。

### Task D1-3：课程状态机 + 迁移表（1h）

**Files:** Modify `docs/design.md:48-58`

- [ ] 画 `stateDiagram-v2`，4 态 + `[*]` 起止
- [ ] 写迁移表，4 列：**当前状态 × 操作 → 结果状态 → 副作用**，至少覆盖 8 行：

| 当前 | 操作 | 结果 | 副作用 |
|---|---|---|---|
| pending | 学员回执 / 链接确认 | confirmed | 写 `notifications.confirmed_at` |
| confirmed | 改时间 | **pending** | 新增一条待发通知 |
| confirmed | 改地点 | **pending** | 新增一条待发通知 |
| pending | 改时间/地点 | pending | 不发通知（还没通知过） |
| confirmed | 取消 | cancelled | 发取消通知 |
| pending | 删除 | cancelled（软记录） | 不发 |
| confirmed | 标记完成 | completed | 累加 `driving_minutes`，只加一次 |
| completed | 再标记完成 | completed | 幂等，不累加 |

- [ ] 声明幂等实现：`lessons.completed_at` 非空即跳过累加（不靠前端不重复点击）

**验收：** 能回答"改已确认课程的地点，状态为什么回退？通知发几条？"

### Task D1-4：对话状态图（1h）

**Files:** Modify `docs/design.md:60-66`

- [ ] 画 `stateDiagram-v2`：`意图识别 → 槽位填充（循环）→ 方案预览 → 待确认 → 执行 → 结果播报 → 可撤销`
- [ ] 每条边标触发条件与失败分支（LLM 超时 / 工具报错 / 无权限 / 无解）
- [ ] 写 `interrupt()` 前后端契约（Day 6 直接照抄）：

```jsonc
// 后端 → 前端
{"type": "confirm_required", "summary": {"action": "create_lesson", "student": "张三", "when": "2026-12-02 08:00-09:00", "risk": "write"}}
// 前端 → 后端
{"resume": "yes"}   // 或 {"resume": "no"} / {"resume": "modify", "patch": {...}}
```

- [ ] 明确"歧义不猜"：同名学员返回 `{"type":"disambiguate","options":[...]}`
- [ ] 明确撤销窗口 5 分钟，撤销靠 `audit_logs` 的 before/after 反做

**验收：** 能指出"教练说'李四的课往后推半小时'时，图里经过哪几个节点"。

### Task D1-5：排课模型数学定义（2h，本项目含金量核心）

**Files:** Modify `docs/design.md:68-76`；正文可引用计划 §4.4

- [ ] 集合与参数：`S`（仅 active）、`D`、`K_s`、`dur_s ∈ {60,90,120}`、`H = work_end - work_start`、`travel[i][j]`、`0` 号节点 = 教练 `depot`
- [ ] 决策变量表：`y[s,d]`、`x[d,i,j]`、`st[s,d]`、`dly[s,d]`（含义 + 取值范围）
- [ ] H1–H8 映射表：每条给"变量/约束写法 + 将落在哪个文件"
- [ ] 目标函数：`min Σ travel·x + λ1·Σdly`，`λ1=1` 并解释"1 分钟偏好偏差 ≈ 1 分钟通勤"
- [ ] **明确 `travel[i][j]` 含不含 10 分钟缓冲**（建议：含，且写死在 provider 层，业务层不再加，避免双加）
- [ ] 无解诊断：`assume[s]` + `sufficient_assumptions_for_infeasibility`，输出"谁 + 为什么"
- [ ] `validator.py` 契约：只吃"输入参数 + 结果 JSON"，独立重算 H1–H8，不复用建模代码

**验收：** 能回答"为什么不用遗传算法/贪心""H5 用 CP-SAT 怎么写才不线性化失败"。

### Task D1-6：接口契约草案（1h）

**Files:** Create `docs/api.md`

- [ ] 8 个端点，写清 method / path / 请求体 / 响应体 / 错误码：

```text
POST   /api/students                         建档（手机号校验 422）
GET    /api/students?q=&status=              查询（姓名/手机/状态）
PATCH  /api/students/{id}                    改档案/状态
POST   /api/lessons                          建课（时长档位 422 / 冲突 409）
PATCH  /api/lessons/{id}                     改课（冲突 409；已确认→pending）
DELETE /api/lessons/{id}                     删课（已确认需先确认取消）
GET    /api/lessons?date=&student_id=&status= 查课/日历
POST   /api/schedules/solve                  排课（Day 5 实现，先定契约）
GET    /confirm/{token}                      学员确认页（公开、签名、一次性）
```

- [ ] 统一错误体：`{"code":"LESSON_CONFLICT","message":"与 09:00 的课间隔不足（需 34 分钟，实有 20 分钟）","details":{...}}`
- [ ] 写操作统一要求 `Idempotency-Key` 头（Day 2 先留字段，Day 6 真校验）

**验收：** 前端能只看 api.md 就把表单字段名写对。

### Task D1-7：20 条对话验收用例（1h）

**Files:** Create `docs/dialogue-cases.md`

- [ ] 表格 6 列：编号 / 输入原话 / 期望意图 / 期望工具+参数 / 期望结果或状态 / 覆盖点
- [ ] 覆盖度硬要求（缺一不可）：建档（含字段缺失追问）、查学员、查课、排课、确认、改课、取消、图片地址识别、歧义（同名）、越权（改别人课）、无效输入（手机号错/时长 75 分钟）、无解排课
- [ ] 至少 3 条是**多轮**（第 2 轮用"他""那节课""改成下午"指代）
- [ ] 每条给出"判分标准"（工具调用是否命中、参数是否齐全、是否走确认）

**验收：** 数得出 20 条，且能用它跑 Day 6 的 Agent 回归。

### Task D1-8：Day 1 自检与提交（30min）

- [ ] 自检 4 问：

```text
1) 挑"改课"，2 分钟内讲完：输入 → 校验 → 状态变化 → 通知副作用 → 失败回滚
2) H1–H8 每条都能指出：对应哪个变量、代码准备放哪个文件
3) 20 条用例覆盖：建档/查/排/确认/改/取消/图片/歧义/槽位缺失/越权
4) 能回答：为什么 CP-SAT、为什么缓存矩阵、为什么 LangGraph、为什么 PostgreSQL
```

- [ ] `git add docs && git commit -m "docs: design spec, er diagram, dialog state machine, cpsat model"`

**Day 1 Done 判定：** design.md 里 7 处【填写】全清空，三张 Mermaid 图能在 GitHub 渲染，api.md 与 dialogue-cases.md 存在且自检 4 问都能答。

---

# Day 2 · 数据层与基础业务（≈10h，手册这一天 ≈ 计划的 M2+M3）

> 手册自检问题：**"脚本能否独立完成学员和课程的增删改查？"**
> 注意：实施计划把这件事拆成 M2（数据层，1d）+ M3（CRUD/冲突/状态机，1d）。**手册的 Day 2 等于计划的两天**，所以本清单按"当天必须闭环"的顺序排：先建表跑通，再做 CRUD，冲突校验放最后（它是唯一依赖地图抽象的环节）。

### Task D2-1：起数据库（15min）

**Files:** 复用 `deploy/docker-compose.dev.yml`

- [ ] `docker compose -f deploy/docker-compose.dev.yml up -d db`
- [ ] `docker compose -f deploy/docker-compose.dev.yml ps` → `healthy`
- [ ] 验证连通：`docker compose -f deploy/docker-compose.dev.yml exec db psql -U app -d coach -c "select version();"`

**失败分支：** 5432 被占用 → 改 compose 端口映射并在 `.env` 同步改 `DATABASE_URL`（两处必须一起改）。

### Task D2-2：SQLAlchemy 模型（2h）

**Files:** Create `app/models/{base,coach,student,lesson,schedule,notification,map_cache,audit_log}.py`；Modify `app/models/__init__.py`

- [ ] `base.py`：`DeclarativeBase` + 公共列 `id: BigInteger PK`、`created_at`、`updated_at`（`server_default=func.now()`）
- [ ] 7 张表字段（按 D-1/D-2 裁定）：

```text
coaches        id, name, phone, depot_address, depot_city, depot_lng, depot_lat,
               daily_max_minutes=480, work_start=time(8,0), work_end=time(20,0),
               work_minutes=0, time_preference, created_at
students       id, coach_id FK, name, phone, address, city, lng, lat,
               status='active', purchased_minutes=0,
               driving_minutes=0, work_minutes=0,          # D-1：两类课时分开
               preferred_duration NULL, time_preference_hard, time_preference_soft,
               note, created_at, updated_at
lessons        id, coach_id FK, student_id FK NULL, type='lesson',
               date, start_at, end_at, duration_minutes,
               address, lng, lat, status='pending',
               schedule_id FK NULL, source='manual', completed_at, created_at, updated_at
schedules      id, coach_id FK, start_date, end_date, student_ids JSONB, config JSONB,
               status='draft', objective_value, total_travel_minutes, result JSONB, created_at
notifications  id, lesson_id FK, channel='mock', template, content,
               status='pending', retry_count=0, provider_msg_id,
               confirm_token, sent_at, confirmed_at, created_at
map_cache      id, kind, cache_key UNIQUE, payload JSONB, expires_at, created_at
audit_logs     id, coach_id FK, action, entity, entity_id, before JSONB, after JSONB, created_at
```

- [ ] 约束：`CHECK (duration_minutes IN (60,90,120))`、`CHECK (status IN (...))`、`CHECK (end_at > start_at)`、`students(coach_id, phone)` UNIQUE
- [ ] 索引：见 D1-2 清单（4 条），外加 `lessons(coach_id, date, start_at)`
- [ ] 关系：`Lesson.student` 用 `lazy="joined"`（几乎总要带学员名）；`Student.lessons` 用 `lazy="selectin"`
- [ ] `python -c "import app.models"` 不报错，`Base.metadata.tables.keys()` 输出 7 张表

**坑位：** `phone` 唯一约束按 `(coach_id, phone)` 而不是全局唯一——手册允许同名同号在不同教练下存在（P1 多教练）。

### Task D2-3：Alembic 迁移（1h）

**Files:** Create `backend/alembic.ini`、`backend/alembic/env.py`、`backend/alembic/versions/0001_init.py`

- [ ] `uv add alembic`（或已在 pyproject，直接 `uv sync`）
- [ ] `uv run alembic init alembic`，`env.py` 里 `config.set_main_option("sqlalchemy.url", get_settings().database_url)`
- [ ] `target_metadata = Base.metadata`，并 `import app.models`（否则 autogenerate 生成空迁移）
- [ ] `uv run alembic revision --autogenerate -m "init schema"` → 人工检查：7 张表、4 个 CHECK、5 个索引齐全
- [ ] 往返验证：

```powershell
uv run alembic upgrade head
uv run alembic downgrade -1
uv run alembic upgrade head     # 必须能回到 head，不留残表
```

**坑位：** 别把 `env.py` 里的 URL 写死——`.env` 是唯一来源。

### Task D2-4：种子数据（1.5h）

**Files:** Create `scripts/seed.py`

- [ ] 1 名教练：望京出发（`depot_address="北京市朝阳区望京SOHO"`, `depot_city="北京"`, `lng=116.4815, lat=39.9964`）
- [ ] 6 名学员，分布在北京 **≥4 个方位**（望京东北、中关村西北、亦庄东南、通州东、石景山西、天通苑北），每人都带真实经纬度
- [ ] 每人 `purchased_minutes` 差异化（360/720/1080），`preferred_duration` 覆盖 60/90/120 三档
- [ ] 一周课程 4 节（`pending` 2 节 + `confirmed` 2 节），用于验证状态着色与冲突校验
- [ ] 幂等：开头 `TRUNCATE ... RESTART IDENTITY CASCADE`（仅 dev），重复执行不报错

```powershell
uv run python -m scripts.seed
docker compose -f deploy/docker-compose.dev.yml exec db psql -U app -d coach `
  -c "select count(*) from students;"        # 6
docker compose -f deploy/docker-compose.dev.yml exec db psql -U app -d coach `
  -c "select name, lng, lat from students;"  # 经纬度非空、方位分散
```

**验收：** 连跑两次 seed，学员数仍是 6（不是 12）。

### Task D2-5：学员 CRUD 服务（1.5h）

**Files:** Create `app/repositories/student_repo.py`、`app/services/student_service.py`、`app/schemas/student.py`、`app/api/routes/students.py`

- [ ] `create`：姓名/手机号/地址必填；手机号 `^1[3-9]\d{9}$` 不过 → `ValidationError(422)`；重复手机号（同教练）→ `ConflictError(409)`
- [ ] `list/search`：按姓名模糊、手机号精确、状态过滤；分页（`limit/offset`）
- [ ] `update`：只允许改白名单字段（**禁止**改 `driving_minutes`，课时只能走课程或 `adjust_minutes`）
- [ ] `change_status`：`active↔paused`、`active→graduated`；`graduated` 只能由教练显式操作
- [ ] `adjust_minutes(student_id, delta, reason)`：写 `audit_logs`（before/after），与课程累计分开统计
- [ ] 路由：`POST/GET/PATCH /api/students`，返回 422/409 用 D1-6 的错误体
- [ ] 测试 `tests/unit/test_student_service.py`：手机号 10 位 / 12 位 / 含字母 / `1[3-9]` 之外号段 各 1 例；重名不同人；重复手机号；`adjust_minutes` 留审计

**验收：** `uv run pytest tests/unit/test_student_service.py -v` 全绿。

### Task D2-6：课程 CRUD 服务（1.5h）

**Files:** Create `app/repositories/lesson_repo.py`、`app/services/lesson_service.py`、`app/schemas/lesson.py`、`app/api/routes/lessons.py`

- [ ] `create`：`duration_minutes ∈ {60,90,120}` 且 `== (end_at-start_at)`，否则 422；`date` 必须与 `start_at.date()` 一致
- [ ] 个人事务：`type=event` 允许 `student_id=None`，`address/lng/lat` 可空
- [ ] `update`：改时间/地点/时长/学员都重新跑冲突校验
- [ ] `delete`：`pending` 直接软删为 `cancelled`；`confirmed` 需 `force=True`（对应"删除已确认课程要通知学员"，Day 7 接短信）
- [ ] `complete`：置 `completed_at`，按 D-1 口径累加（`lesson`→`driving_minutes`；`event`+`student_id`→该学员 `work_minutes`；`event` 无学员→`coaches.work_minutes`），第二次调用不重复加
- [ ] 测试 `tests/unit/test_duration_rules.py`：75 分钟、`end-start` 不等于 `duration`、跨天（23:00–00:30）各 1 例

**验收：** 能建一节课、把它改到另一个日期、再标记完成，`driving_minutes` 只增加一次。

### Task D2-7：冲突校验（2h，Day 2 最容易做错的一步）

**Files:** Create `app/providers/map/base.py`、`app/providers/map/mock.py`、`app/services/errors.py`；Modify `app/services/lesson_service.py`

- [ ] `MapProvider` Protocol：

```python
class GeoPoint(NamedTuple):
    lng: float
    lat: float

class MapProvider(Protocol):
    async def geocode(self, address: str, city: str) -> GeoPoint: ...
    async def travel_minutes(self, a: GeoPoint, b: GeoPoint) -> int: ...   # 已含 10 分钟缓冲
```

- [ ] `MockMapProvider`：直线距离 `×1.4` 折路网，`30km/h` 折算分钟，`+10` 缓冲，`max(…, 1)`
- [ ] 冲突规则（**同一天内**取前后相邻课，按时间排序，跳过 `cancelled`）：

```python
def find_conflict(new: Lesson, others: list[Lesson], travel) -> None:
    for other in others:
        if other.type == "event" or new.type == "event":
            need = 0                       # 个人事务不产生通勤约束，但占用时间
        else:
            need = travel(other.point, new.point)   # 已含 10 分钟缓冲
        if new.start_at < other.end_at and other.start_at < new.end_at:
            raise ConflictError("TIME_OVERLAP", ...) # 完全/部分重叠
        if other.end_at <= new.start_at:             # other 在前
            gap = minutes(other.end_at, new.start_at)
            if gap < need: raise ConflictError("TRAVEL_BUFFER", ...)
        else:                                        # new 在前
            gap = minutes(new.end_at, other.start_at)
            if gap < need: raise ConflictError("TRAVEL_BUFFER", ...)
```

- [ ] 冲突信息必须带数字：`"与 09:00–10:00 的课之间需 34 分钟（含 10 分钟缓冲），实际 20 分钟"`
- [ ] 取相邻课用一条 SQL：`WHERE coach_id=? AND date=? AND status != 'cancelled'`，不要 N+1
- [ ] 测试 `tests/unit/test_lesson_conflicts.py` 6 个边界：完全重叠 / 部分重叠 / 间隔 < 驾车 / 间隔 = 驾车（通过）/ 相邻个人事务（通过）/ 跨天不冲突
- [ ] 用 **Mock** 提供服务，Day 3 换高德时这些测试必须仍然全绿（证明抽象没漏）

**验收：** `uv run pytest tests/unit/test_lesson_conflicts.py -v` 6 passed；把 `MAP_PROVIDER` 换成别的实现，测试不用改。

### Task D2-8：状态机接线（1h）

**Files:** Modify `app/services/lesson_service.py`；Create `tests/unit/test_status_machine.py`

- [ ] 新建 = `pending`
- [ ] `confirm(lesson_id)`：`pending → confirmed`，写 `confirmed_at`（Day 7 由回执/链接调用）
- [ ] 改**已确认**课程的时间或地点 → 强制置回 `pending`，并创建一条 `notifications(status='pending')`（Day 7 真正发送）
- [ ] 改 `pending` 课程 → 保持 `pending`，**不**产生通知
- [ ] 测试：改已确认课地点后 `status == "pending"` 且通知表多 1 条；改时间后同样；完成两次只累加一次

**验收：** 4 条测试全绿；错误路径（对 `completed` 课再改时间）返回 409 而不是静默成功。

### Task D2-9：脚本化验收（1.5h）

**Files:** Create `scripts/demo_crud.py`

- [ ] 纯脚本（不经过 LLM）跑通：建档 → 查档 → 建课 → 改课（时间冲突一次失败、改到空档成功）→ 标记完成 → 查累计课时 → 删除
- [ ] 每步打印 `[OK] / [EXPECTED-409]`，最后打印一行汇总：`students=6 lessons=5 conflicts_caught=1 total_driving_minutes=...`
- [ ] 断言：冲突被拒绝、完成只加一次、里程/课时两类都有数

```powershell
uv run python -m scripts.demo_crud
# 末尾必须出现：ALL CHECKS PASSED
```

**验收：** 干净库上 `alembic upgrade head → seed → demo_crud` 一条链跑通，输出 `ALL CHECKS PASSED`。

### Task D2-10：Day 2 自检与提交（30min）

- [ ] `uv run pytest -q` 全绿（含 M0 原有的 2 条 health 测试）
- [ ] `uv run ruff check . && uv run ruff format --check .`
- [ ] `git status` 里没有 `.env` / `.venv` / `__pycache__`
- [ ] 提交（两个提交点，方便回退）：

```powershell
git add backend/app/models backend/alembic backend/alembic.ini backend/scripts/seed.py
git commit -m "feat(db): models, migrations and seed data"

git add backend/app/services backend/app/repositories backend/app/schemas backend/app/api backend/tests backend/scripts/demo_crud.py
git commit -m "feat(lesson): crud, conflict validation, status machine"
```

**Day 2 Done 判定：** 干净库执行 `alembic upgrade head` + `seed` + `demo_crud` 三步全通；`pytest` 全绿；冲突用例 6 条边界全过；改已确认课状态确实回退并生成待发通知。

---

## 2. 手册验收项 → 本清单任务（可追溯）

| 手册 P0 验收项 | 落点 |
|---|---|
| 学员档案增查改 + 手机号校验 | D2-5 |
| 工作与驾驶两类课时按档位累计 | D2-6（口径见 D1-1 / D-1） |
| 课程增删改查 + 时间冲突、通勤冲突 | D2-6 / D2-7 |
| 课程状态机（待确认 ↔ 学生已确认） | D1-3 / D2-8 |
| 设计说明（选型/模块/状态图/排课变量） | D1-1 ~ D1-5 |
| 依赖声明、密钥走环境变量、单测覆盖排课与冲突 | D2-3 / D2-7 / D2-10 |

**尚未覆盖（按手册排在后面，别在 Day 2 分心）**：地图真实接入与缓存（Day 3 / M4）、CP-SAT 求解（Day 4 / M5）、LangGraph 编排（Day 5 / M6）、短信与多模态（Day 6 / M7-M8）、前端完善与部署（Day 7 / M9-M11）。

## 3. 风险与对策（两天内会撞上的）

| 风险 | 症状 | 对策 |
|---|---|---|
| Day 2 工作量是计划的 2 天 | 晚上还在写冲突校验 | 砍 scope 顺序：D2-5/D2-6/D2-8 必须完成；D2-7 的跨城/多日场景先只测同日 |
| autogenerate 生成空迁移 | `upgrade head` 无表 | `env.py` 里 `import app.models`；`Base.metadata` 必须是同一个对象 |
| Mock 与高德时间差 3 倍 | Day 3 测试全红 | Day 2 所有断言只依赖"间隔 < 需要时间"的**比较关系**，不硬编码分钟数 |
| `event` 混进通勤约束 | 个人行程把课挤掉 | 冲突函数入口就分流：`type == "event"` 时 `need = 0` |
| 完成课重复累加 | 课时越标越多 | `completed_at` 非空即 return，测试覆盖"两次 complete" |
