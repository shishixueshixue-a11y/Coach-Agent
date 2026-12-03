# 设计说明（提交物）

> 手册要求"一份简短的设计说明：技术选型、模块划分、对话状态图、排课模型的变量与约束定义"。
> 本文每个选择都写"为什么不选另一个"，因为面试官只对取舍感兴趣。
> 与实现不一致的地方，以代码为准并回来改这份文档——文档漂移比没有文档更糟。

## 1. 目标与范围

**目标**：教练用自然语言（文字 / 语音 / 图片）完成「建档 → 排课 → 通知 → 确认 → 改课」闭环；排课在满足全部硬约束的前提下，使周期内**总驾车通勤时间最短**。

**P0 范围**：单教练、Web 端、短信 Mock、地图真实接入 + 缓存、图片场景一（地址截图识别）、语音入口（先 Mock）。

**不做**：多租户、真实短信、小程序、支付、多教练资源调度（只在表结构里预留 `coach_id`）。

### 1.1 与手册的三处口径差异（已在全系统统一）

手册没有规定死的地方，这里给出裁定，理由一并写明。三处都在代码里落地了，不是纸面约定。

| 编号 | 手册原文 / 现状 | 本项目的裁定 | 理由 |
|---|---|---|---|
| D-1 | 学员表要求「累计工作时长」与「累计驾驶时长」两列，P0 验收要求"工作与驾驶两类课时按 60/90/120 档位正确累计"；而最初的数据模型只有 `accumulated_minutes` 一列 | `students.driving_minutes` + `students.work_minutes` 两列；`coaches.work_minutes` 承接无边学员的个人事务。`type=lesson` 完成 → 学员 `driving_minutes`；`type=event` 且有学员 → 该学员 `work_minutes`；`type=event` 无学员 → 教练 `work_minutes` | 两类课时混在一个字段里，就无法回答"这个学员练了多少小时车"这个业务问题；拆开后还顺带解决了"教练个人事务算谁的工时" |
| D-2 | 手册要求教练「出发地点，用于排课规划行程，必填。**包括城市**」 | 增加 `coaches.depot_city`（非空），geocode 与高德 `city` 参数都用它 | 高德 geocode 不带 city 时，同名地址会被解析到外省；这是"排课排到隔壁城市"的根因 |
| D-3 | 手册只定义了「待确认 / 学生已确认」两个课程状态 | 补充 `completed` 与 `cancelled`，共四态 | 没有"已完成"，累计课时就永远没有触发点；没有"已取消"，删除课程只能物理删，历史与账目一起丢 |

### 1.2 领域词汇表（全系统唯一口径）

| 概念 | 定义 |
|---|---|
| 教练 | 系统使用者；一天内在多个授课点之间驱车通勤 |
| 学员 | 接受陪练服务的客户；有唯一地址、手机号、状态 |
| 课程 `lesson` | 在学员地址进行的上路训练；参与通勤约束；完成后累加**驾驶课时** |
| 个人事务 `event` | 教练自己的安排（吃饭、检车）；占时间，但**不参与通勤缓冲**；完成后累加**工作课时** |
| 课表 | 按天展开的课程列表，含学员、地点、时间、状态；待确认课程以「[待确认]」前缀展示 |
| 学生已确认 | 学员通过短信回执或短信内确认链接，在 Web 页面上确认过的课程 |

---

## 2. 技术选型与理由

| 决策 | 选择 | 理由 | 放弃了什么 |
|---|---|---|---|
| 后端 | Python 3.12 + FastAPI | 类型校验 + 自动 OpenAPI；OR-Tools / LangGraph 生态都在 Python | Django 太重（自带 ORM/模板都用不上）；Node 没有 CP-SAT 等价物 |
| 数据库 | PostgreSQL 17 | JSONB 存排课配置与结果；事务与并发可靠 | SQLite 无 JSONB，且"开发 SQLite / 生产 PG"必然踩行为差异 |
| ORM | SQLAlchemy 2.0（同步 Session） | 代码直白、报错可读；本项目并发极低 | async 会引入 greenlet 与会话管理复杂度，收益为零 |
| 迁移 | Alembic（autogenerate + 人工检查） | 建表与回滚都可执行、可评审 | 手写 SQL 脚本无法回滚，改字段时容易漏 |
| Agent | LangGraph | `interrupt()` + checkpointer 直接满足"二次确认"和"断点恢复" | 手写状态机要自己实现持久化与恢复，且无法解释"为什么卡在确认" |
| 排课 | OR-Tools CP-SAT | 硬约束可证明可行 / 不可行，能输出目标值 | 贪心 / 遗传算法无法保证 H2 与 H5，面试一问就露馅 |
| 前端 | Vue 3 + Vite + JS + Element Plus | 表单 / 表格 / 日期组件齐全，中文资料多 | React 要额外学 JSX/Hooks；TS 在第一周是负担 |
| 地图 | 高德 Web 服务（GCJ-02） | 中文地址与国内路网最准；与百度不同的是坐标系，换供应商要重做坐标 | 百度 BD-09，混用会整体偏移几百米 |
| 部署 | Docker Compose + Caddy | 一条命令复现；Caddy 自动 HTTPS，配置十来行 | K8s 对单机项目是纯负担 |

---

## 3. 模块划分

```text
api（HTTP，协议转换） → services（业务规则） → repositories（SQL） → models（表）
                              ↘ providers（地图 / 短信 / LLM / 视觉）
                              ↘ scheduling（CP-SAT 建模与校验，Day 4）
```

依赖严格单向，禁止反向 import。已落地的约束：

- `services` 不 import `fastapi`；业务异常用 [errors.py](../../../backend/app/services/errors.py) 的 `AppError`，由 [main.py](../../../backend/app/main.py) 统一翻译成 HTTP 状态码 —— 这样同一套规则可以被 Agent 工具调用、CLI 脚本复用。
- `providers` 只被 `services` 调用；Agent 不得直接发 HTTP。
- 地图能力先定 `MapProvider` Protocol（[base.py](../../../backend/app/providers/map/base.py)），Day 3 换高德实现时业务层零改动。

当前目录（Day 2 结束时的真实状态）：

```text
backend/app/
├─ api/          deps.py, routes/{health,students,lessons}.py
├─ services/     student_service.py, lesson_service.py, errors.py
├─ repositories/ student_repo.py, lesson_repo.py
├─ models/       base, enums, coach, student, lesson, schedule, notification, map_cache, audit_log
├─ schemas/      student.py, lesson.py
├─ providers/    map/{base,mock}.py（Day 3 加 amap.py）
├─ scheduling/   空（Day 4）
└─ agent/        空（Day 5-6）
```

---

## 4. 数据模型

### 4.1 ER 图

```mermaid
erDiagram
    coaches ||--o{ students : "名下学员"
    coaches ||--o{ lessons : "自己的课"
    coaches ||--o{ schedules : "发起的排课"
    coaches ||--o{ audit_logs : "操作留痕"
    students ||--o{ lessons : "上课"
    schedules ||--o{ lessons : "排课产出"
    lessons ||--o{ notifications : "通知历史"

    coaches {
        bigint id PK
        varchar name
        varchar phone
        varchar depot_address "出发地，必填"
        varchar depot_city "城市，必填(D-2)"
        float depot_lng
        float depot_lat
        int daily_max_minutes "H7，默认480"
        time work_start "H4，默认08:00"
        time work_end "H4，默认20:00"
        int work_minutes "个人事务累计(D-1)"
    }
    students {
        bigint id PK
        bigint coach_id FK
        varchar name
        varchar phone
        varchar address
        varchar status "active/paused/graduated/deleted"
        int purchased_minutes
        smallint preferred_duration "60/90/120"
        int driving_minutes "驾驶课时(D-1)"
        int work_minutes "工作课时(D-1)"
        text time_preference_hard "硬性偏好"
        text time_preference_soft "软性偏好"
    }
    lessons {
        bigint id PK
        bigint coach_id FK
        bigint student_id FK "event 可空"
        varchar type "lesson/event"
        date date
        timestamptz start_at
        timestamptz end_at
        smallint duration_minutes "60/90/120"
        varchar status "pending/confirmed/completed/cancelled"
        bigint schedule_id FK "排课产出"
        varchar source "manual/agent/schedule"
        timestamptz completed_at "幂等闸门"
    }
    schedules {
        bigint id PK
        bigint coach_id FK
        date start_date
        date end_date
        jsonb student_ids
        jsonb config
        varchar status "draft/solved/confirmed/applied/failed"
        int objective_value
        int total_travel_minutes
        jsonb result
    }
    notifications {
        bigint id PK
        bigint lesson_id FK
        varchar channel "mock/sms"
        text content
        varchar status "pending/sent/failed/delivered/confirmed"
        int retry_count
        varchar confirm_token UK
        timestamptz sent_at
        timestamptz confirmed_at
    }
    map_cache {
        bigint id PK
        varchar kind "geocode/route/matrix"
        varchar cache_key UK
        jsonb payload
        timestamptz expires_at
    }
    audit_logs {
        bigint id PK
        bigint coach_id FK
        varchar action
        varchar entity
        bigint entity_id
        jsonb before
        jsonb after
    }
```

### 4.2 索引与理由

```text
lessons(coach_id, date, start_at)   冲突校验按「同教练+同一天」取相邻课；日历按天查
lessons(student_id)                 查某学员的全部课程（累计课时、档案页）
lessons(schedule_id)                排课结果回滚 / 直接重排
students(coach_id, phone) UNIQUE    手册要求手机号唯一，但作用域是"同一教练"
students(coach_id, status)          排课候选集 = 该教练的 active 学员
notifications(lesson_id)            一节课的通知历史（改课会重发）
notifications(status)               扫描待发送 / 发送失败的记录
map_cache(cache_key) UNIQUE         缓存幂等写入
map_cache(kind)                     按类型批量清理过期缓存
audit_logs(entity, entity_id)       撤销时按对象查历史
audit_logs(coach_id, created_at)    按人按时间回放操作
```

### 4.3 为什么 `lessons.student_id` 允许为空

个人事务（吃饭、检车、保养）不属于任何学员，但**必须占用时间**：教练 12:00-13:00 吃饭，就不能在 12:30 排课。这类记录 `student_id IS NULL`、`type='event'`，进冲突校验的"占用时间"一侧，但不产生通勤缓冲（不需要从一个学员处开去吃饭再开去下一个学员处——实际上需要的，但手册只要求授课点之间的通勤最优，这里按手册口径处理，并在此声明）。

`ON DELETE SET NULL`：学员被物理删除时课程保留（本系统用软删除，理论不触发），避免历史课表出现空洞。

---

## 5. 课程状态机

```mermaid
stateDiagram-v2
    [*] --> 待确认: 新建课程 / 排课产出
    待确认 --> 学生已确认: 学员回执 / 确认链接
    学生已确认 --> 待确认: 改时间或地点（自动重发通知）
    待确认 --> 已取消: 删除
    学生已确认 --> 已取消: 删除（需二次确认 + 通知学员）
    待确认 --> 已完成: 课后标记完成
    学生已确认 --> 已完成: 课后标记完成
    已完成 --> [*]
    已取消 --> [*]
```

### 5.1 状态迁移表（当前状态 × 操作 → 结果 × 副作用）

| 当前状态 | 操作 | 结果状态 | 副作用 | 代码位置 |
|---|---|---|---|---|
| — | 新建 / 排课产出 | 待确认 | 不发通知（教练还没确认方案） | `LessonService.create` |
| 待确认 | 学员回执 / 链接确认 | 学生已确认 | 记录 `notifications.confirmed_at` | `LessonService.confirm` |
| 待确认 | 改时间 / 地点 | 待确认 | 不重发（还没通知过） | `LessonService.update` |
| 学生已确认 | 改时间 / 地点 / 学员 | **待确认** | 新增一条 `pending` 通知 | `LessonService.update` |
| 学生已确认 | 只改无关字段（无） | 学生已确认 | 无 | — |
| 待确认 | 删除 | 已取消 | 软删 | `LessonService.delete` |
| 学生已确认 | 删除 | 已取消 | 需 `force=true`，否则 409；成功后发取消通知 | `LessonService.delete` |
| 待确认 / 学生已确认 | 标记完成 | 已完成 | 按 D-1 累加课时；`completed_at` 非空即幂等 | `LessonService.complete` |
| 已完成 | 再标记完成 | 已完成 | **不重复累加** | `completed_at` 判空 |
| 已完成 | 删除 / 修改 | 拒绝 | 409（历史与账目要保留） | 同文件 |

### 5.2 幂等靠数据库而不是前端

「完成」用 `lessons.completed_at IS NOT NULL` 做闸门，不依赖前端禁止重复点击。理由：Agent 会重试、网络会超时重放、教练会连点两次——客户端约束在服务端没有约束力。

---

## 6. 对话状态图

```mermaid
stateDiagram-v2
    [*] --> 意图识别
    意图识别 --> 槽位填充: 信息不全（缺日期/学员/时长）
    槽位填充 --> 意图识别: 补齐后重新判定
    意图识别 --> 歧义澄清: 命中多个同名学员
    歧义澄清 --> 意图识别: 教练选定
    意图识别 --> 方案预览: 排课 / 批量改课
    意图识别 --> 待确认: 其他写操作（建档、删课、发短信）
    方案预览 --> 待确认: 教练采纳
    待确认 --> 执行: 教练确认
    待确认 --> 意图识别: 驳回 / 改口径
    执行 --> 结果播报
    执行 --> 失败播报: 工具报错 / 冲突 409
    结果播报 --> 可撤销: 5 分钟内
    可撤销 --> [*]
    结果播报 --> [*]
```

### 6.1 人机确认的接口契约（前后端 + LangGraph 三方一致）

LangGraph 用 `interrupt()` 挂起，checkpointer 存 Postgres，`thread_id = f"{coach_id}:{conversation_id}"`。前端收到的载荷：

```jsonc
// 后端 → 前端（流式事件）
{"type": "confirm_required",
 "summary": {"action": "create_lesson", "student": "张三",
             "when": "2026-12-02 08:00-09:00", "address": "望京SOHO",
             "risk": "write", "reversible": true},
 "token": "confirm:7f3a..."}

// 前端 → 后端（恢复执行）
{"resume": "yes"}                              // 确认
{"resume": "no"}                               // 驳回，回到意图识别
{"resume": "modify", "patch": {"start_at": "2026-12-02T14:00:00+08:00"}}  // 改口径
```

规则：
- **所有写操作**（建档、增删改课、排课、发短信）都必须过一次 `confirm_required`；
- 只读操作（查询、看课表）不打断；
- 歧义不猜：同名学员返回 `{"type":"disambiguate","options":[{"student_id":1,"summary":"李明 138****8001 望京"}]}`；
- 撤销窗口 5 分钟，撤销按 `audit_logs` 的 `before` 反做。

### 6.2 为什么"确认"要放在服务端而不是前端弹窗

前端弹窗只能保证"这一次页面"的确认，而 Agent 的写操作可能是异步的（排课求解 30 秒、短信批量发送）。把确认状态放进 LangGraph 的 checkpoint，刷新页面、换设备、服务重启都能续上——这是选 LangGraph 而不是自己写状态机的直接原因。

### 6.3 落地结构（Day 5 实现）

```text
supervisor ──student──→ student_agent ─┐
           ──lesson───→ lesson_agent  ─┼→ approval ──yes──→ tools ──→ 回到同一个专家
           ──schedule─→ schedule_agent┘        └──no───→ END（补一条"已取消"的 ToolMessage）
           ──chitchat─→ END
```

- **分工**：三个专家各自只绑定本域工具（学员 3 个、课程 5 个、排课 3 个），减少误调用；supervisor 只做路由，不碰数据。
- **安全边界**：`approval` 是**唯一**连到 `tools` 的节点。"写操作必须确认"由图的拓扑保证，而不是靠提示词求模型自觉。
- **只读不打断**：查询类工具直接执行，教练体验最快。
- **检查点**：`thread_id = coach_id:会话id`；默认内存检查点，`AGENT_CHECKPOINTER=postgres` 可跨重启恢复未完成的确认。
- **日期上下文**：提示词注入"今天是 YYYY-MM-DD（周X）"。不注入时模型会反问"今天是几号"（实测），因为"明天/下周一"必须相对某一天解析。

实测（DeepSeek `deepseek-flash`）：

| 输入 | 结果 |
|---|---|
| "我明天有几节课？" | 正确解析明天日期，按时间列出 2 节课（含地点与状态），未触发确认 |
| "给王芳建一节课，2026-12-10 上午9点到10点" | 弹出确认卡片（工具 + 参数），回 `no` 后数据库零变化 |
| "你好" | 走 chitchat，不绑定任何工具 |

---

## 7. 排课模型（核心）

### 7.1 集合与参数

| 符号 | 含义 | 来源 |
|---|---|---|
| `S` | 参与排课的学员集合，只含 `status=active` | H1 |
| `D` | 排课周期内的日期 | 表单输入 |
| `K_s` | 学员 s 在周期内的上课节数 | 表单（默认按周频次折算） |
| `dur_s` | 学员 s 每节课时长，∈ {60,90,120} | 学员 `preferred_duration` |
| `H` | 每日可用分钟数 = `work_end - work_start` | `coaches`（默认 720） |
| `travel[i][j]` | i→j 驾车分钟，**已含 10 分钟缓冲** | 地图缓存矩阵；`0` 号节点 = 教练出发地 |
| `freq` | 每人每周上课频次上限（默认 1） | 表单 |
| `daily_max` | 教练每日教学上限（默认 480，不含通勤） | `coaches.daily_max_minutes` |

> **缓冲约定（必须与代码一致）**：`travel[i][j]` 在 provider 层就已经加过 10 分钟冗余，`scheduling` 与冲突校验都**不再重复加**。双加会让 6 人 7 天的方案无解，且很难查。

### 7.2 决策变量

| 变量 | 类型 | 含义 |
|---|---|---|
| `y[s,d]` | Bool | 学员 s 在第 d 天有课 |
| `x[d,i,j]` | Bool | 第 d 天从 i 直接到 j（i,j ∈ {0} ∪ S） |
| `st[s,d]` | Int(0..H-dur_s) | 当天开始分钟（相对 work_start） |
| `dly[s,d]` | Int(0..H) | 软偏好偏差（分钟），早到/晚到两个非负变量之差 |

### 7.3 硬约束映射（H1–H8 → CP-SAT 写法 → 落点）

| 编号 | 手册约束 | CP-SAT 写法 | 落在哪个文件 |
|---|---|---|---|
| H1 | 仅活跃学员可排课 | 建模前过滤 `S`，`y[s,d]=0` for 非 active | `scheduling/model.py` |
| H2 | 课程不可重叠 | 每天一个 `AddCircuit(x[d])`，同一时刻只有一条路径 | `scheduling/model.py` |
| H3 | 时长档位受限 | `dur_s ∈ {60,90,120}`，布尔选择 + `OnlyEnforceIf` | `scheduling/model.py` |
| H4 | 教练工作时间窗 | `0 ≤ st[s,d]` 且 `st[s,d] + dur_s ≤ H` | `scheduling/model.py` |
| H5 | 通勤缓冲 | `st[j,d] ≥ st[i,d] + dur_i + travel[i][j] - M·(1-x[d,i,j])` | `scheduling/model.py` |
| H6 | 每人每周频次 | 对每周 w：`Σ_{d∈w} y[s,d] ≤ freq` | `scheduling/model.py` |
| H7 | 每日课时上限 | `Σ_s y[s,d]·dur_s ≤ daily_max` | `scheduling/model.py` |
| H8-硬 | 学员硬性时间偏好 | 允许星期：`y[s,d]=0`；允许时段：`st[s,d]` 的 domain 取交集 | `scheduling/model.py` |
| H8-软 | 学员软性偏好 | `dly[s,d] ≥ |st[s,d] - 偏好窗口中心|` 线性化 | `scheduling/model.py` |

同一条 H5 在**手工排课**时由 `LessonService._assert_no_conflict` 执行（已实现并有 6 条测试），在**自动排课**时由求解器执行，最后由 `validator.py` 独立复核——三处口一，但实现不复用，因为校验器一旦复用建模代码就变成"自己证明自己"。

### 7.4 目标函数

```text
minimize  Σ_{d,i,j} travel[i][j] · x[d,i,j]      # 主目标：总通勤最短
        + λ1 · Σ_{s,d} dly[s,d]                   # 次要：软偏好偏差
```

- `λ1 = 1`：1 分钟偏好偏差 ≈ 1 分钟通勤，量纲可直接比较，也能对教练解释"为什么这周给王芳排了下午"。
- 求解参数：`max_time_in_seconds=30`、`num_search_workers=4`。CP-SAT 多线程不保证完全确定性，同一输入多次求解目标值可能有 <5% 波动，这一点要写进 README，不能声称"结果唯一"。

### 7.5 无解时给谁看什么

不返回 500，而是返回"谁 + 为什么"：

1. 对每个学员加假设变量 `assume[s]`（`y[s,d] ≤ assume[s]`）；
2. 不可行时用 `sufficient_assumptions_for_infeasibility` 取最小冲突集；
3. 输出形如：`{"infeasible_students": [{"student": "张伟", "reason": "硬性要求仅周二周四 09:00-17:00，与教练工作窗及已有课程无交集"}]}`。

### 7.6 输出

按天展开的课程列表（学员、起止时间、地点、每天授课顺序与行驶路线）+ 周期内预计总通勤分钟。目标值必须等于"按结果逐段累加"的值（±1 分钟），这一条是验收硬指标。

### 7.7 实测（Day 4 落地后）

| 场景 | 结果 |
|---|---|
| 6 学员 / 7 天 / 每人每周 1 节 | **0.10–0.13 秒**出解，目标值 385 分钟（= 总通勤，偏好偏差 0） |
| 独立校验器 | 全部通过（H1–H8 重算与求解结果一致） |
| 随机 20 组参数（1–6 人 / 3–7 天 / 每周 1–2 节） | 14 组有解且校验全过；6 组判无解且都给出了原因 |
| 无解诊断 | 逐个移除学员重解：能解 → 该学员是冲突源，输出"去掉某人后可解" |

**一个值得写进面试叙事的现象**：目标函数只优化通勤时，求解器会把多节课堆在同一天（一天跑完 4 个学员 266 分钟通勤，其余 6 天零通勤）。数学上确实最省，但真实教练未必想这样排。这说明"业务目标"和"数学目标"不是一回事——下一步可以加"每日课时上限"或把"工作日均摊"作为软约束。

**回程的处理**：`return_to_depot=True` 时回程计入成本，但**不要求在工作窗内回到出发地**（`work_end` 的语义是最后一节课结束）。早期把回程也约束进工作窗，导致远郊学员（通州，单程 50 分钟）永远排不进去——这个坑值得记住。

---

## 8. 外部服务与 Mock

| 服务 | 接口 | Mock 行为 | 真实实现 | 切换方式 |
|---|---|---|---|---|
| 地图 | `MapProvider.geocode / travel_minutes` | 内置北京地标 + 直线 ×1.4 ÷ 30km/h + 10 分钟缓冲 | **高德 Web 服务 v3**：`/geocode/geo` + `/distance?type=1`，外面包两级缓存 | `.env` 的 `MAP_PROVIDER` |
| 短信 | `SmsProvider.send` | 打印 + 写 `notifications` 表 | 阿里云 SMS（P1） | `SMS_PROVIDER` |
| 文本模型 | OpenAI 兼容协议 | 固定回复 | DeepSeek | `LLM_*` |
| 视觉 | `VisionProvider.extract` | 返回样例 JSON | qwen-vl-max（P1） | `VISION_*` |
| 语音 | `AsrProvider / TtsProvider` | 输入文本原样返回 | 火山 / 讯飞（P1） | `ASR_PROVIDER` |

**地图缓存的生命周期**（Day 3 落地）：

| 层级 | 位置 | 作用 | 失效 |
|---|---|---|---|
| 一级 | 进程内 dict（上限 4096 条） | 求解时 N×N 反复调用不至于每次都走数据库 | 进程重启 / 超出上限整体清空 |
| 二级 | `map_cache` 表（JSONB） | 跨进程、跨重启共享；4 个 worker 也不会算 4 份账单 | geocode 永久；travel 30 天；改坐标或换 provider 时手工清 |

缓存键 = `{provider}:v1:{kind}:{参数}`。**改估算公式或换供应商必须 bump `v1`**，否则会命中语义不同的旧数据——这类 bug 表现为"数值对不上，但代码看着没问题"。运维脚本：`python -m scripts.clear_map_cache --all|--kind travel|--older-than 30`。

**本地实测数据**（6 学员 + 1 出发地）：首次预热 21 对弧 = 21 次 distance 调用、42.4 秒；二次预热 0.17 秒、21 条全部命中二级缓存。这个对比就是"为什么必须缓存"的直接证据。

**不做静默降级**：`MAP_PROVIDER=amap` 但没有 Key、或高德实现尚未接入时，工厂直接抛带操作指引的 `RuntimeError`，而不是悄悄用 Mock 估算值。理由：错误的通勤分钟数会产生"看起来排得很好"的垃圾方案，比直接报错危险得多。地图不可用时 API 返回 **503 `MAP_SERVICE_UNAVAILABLE`**（带 `infocode`），不是 500。

### 8.1 通知与确认闭环（Day 6 落地）

```text
求解只写 schedules（不发通知）
   → 教练 POST /api/schedules/{id}/confirm
   → 生成 lessons（source=schedule, status=pending）
   → 逐节创建 notification + 用 SmsProvider 发送
   → 学员点短信链接 GET /confirm/{token} → POST 确认
   → lesson.status = confirmed，notification.confirmed_at 落库
```

- **token**：`itsdangerous.URLSafeTimedSerializer`，salt=`lesson-confirm`，7 天有效；载荷只放 `notification_id`，不放手机号。
- **一次性**：`confirmed_at` 非空即视为已确认，重复点击只提示、不重复改状态。
- **重试**：`RETRY_DELAYS=(1,5,30)`，`retry_count` 记"重试次数"（= 尝试次数 − 1），最终 `failed` 要能在页面看到。
- **一节课多条通知**：改课重发新增记录，不覆盖历史。
- **切换真实短信**：`SMS_PROVIDER=aliyun` 会明确报"P1 未实现"，不静默退回 Mock。

---

## 9. 异常、幂等与安全

- **统一错误体**：`{"code": "CONFLICT", "message": "通勤时间不足：与 09:00-10:00（李明）之间需要 58 分钟，实际 5 分钟", "details": {...}}`。前端按 `code` 分支，不解析中文。
- **HTTP 语义**：422 输入不合法、409 冲突 / 状态不允许、404 不存在（含"不属于当前教练"，不区分，避免泄露数据是否存在）。
- **外部调用**：5s 超时、2 次重试、指数退避，最终转成业务异常，不裸抛 500。
- **幂等**：已完成课程靠 `completed_at` 幂等；通知靠 `confirm_token` 唯一约束幂等。`Idempotency-Key` 请求头与去重表 **尚未实现**，排在 Day 6 与短信重试一起做——在那之前，Agent 层的重试要由 LangGraph 的 checkpoint 保证"同一节点不执行两次"。
- **确认链接**：`itsdangerous` 签名的 token（含 `lesson_id` + 过期时间 7 天），一次性消费后置 `used_at`。
- **日志脱敏**：手机号中间四位打码；`Authorization`、`api_key` 永不进日志；`.env` 不进仓库。
- **数据删除**：学员与课程一律软删（`status=deleted / cancelled`），保留历史与课时账目。

---

## 10. 页面与交互

| 页面 | 关键交互 | 失败态 |
|---|---|---|
| 对话 | 文字 / 语音 / 图片输入；写操作弹确认卡片；可撤销 5 分钟 | 模型超时 → 提示重试且不丢上下文；工具报错 → 播报具体原因（如"与 09:00 的课冲突"） |
| 排课 | 选学员、日期范围、每人节数、频次、时长 → 求解；结果按天展开 + 每日路线 + 总通勤 | 无解 → 列出冲突学员与原因；超时 → 提示缩小范围 |
| 日历 | 周视图，课程状态着色（待确认带前缀），点开看详情 | 空数据 → 空态引导"先去对话页建个学员" |
| 确认页 | 学员打开短信链接查看课程并确认 | token 过期 / 已使用 → 提示联系教练 |

---

## 11. 测试策略

- **单元**：冲突校验（6 类边界）、时长档位、状态机流转、课时累计幂等、手机号校验。
- **集成**：API 主链路（建档 → 建课 → 确认 → 改课 → 完成 → 删除）+ 错误码映射。
- **不测**：LLM 生成的自由文本；改为用 20 条对话用例（[dialogue-cases.md](../dialogue-cases.md)）统计工具调用命中率。
- **现状**：47 条测试（Day 2 结束），依赖真实 PostgreSQL，每个用例跑在事务里并回滚，不污染种子数据。
- **目标**：求解器、校验器、通知重试三者补到核心模块 ≥70%。

---

## 12. 已知限制

- 单教练；多教练只预留了 `coach_id`，数据隔离尚未实现（P1）。
- 排课按天建模，未考虑实时路况、停车时间、加油等现实开销。
- 短信 / 语音为 Mock，真实发送需要企业资质与模板报备。
- 个人事务目前不参与通勤缓冲（按手册口径），现实中教练也需要从学员处开去吃饭地点。
- CP-SAT 多线程结果不保证完全确定，同一输入多次求解目标值有小幅波动。
