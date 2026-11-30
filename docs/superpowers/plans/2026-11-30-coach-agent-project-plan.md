# 陪练教练智能助手 · 项目实施计划（前置准备 / Git / GitHub / 部署 / 逐阶段验收）

> **给执行者：** 这是"立项 → 开发 → 上线"的总计划。每个里程碑都给出**可执行的验收动作**，不通过不进下一阶段。任务级 TDD 拆解（具体到文件、函数、测试代码）在技术选型拍板后另行生成——本文件先把范围、顺序、口径钉死。
>
> **Spec：** `F:\Agent 项目实战｜陪练教练智能助手.md`（手册原文；验收以手册 P0 清单为准，本文件是对它的工程化落地）

**Goal：** 交付一个可公网演示的对话式陪练教练 Agent——自然语言完成"建档 → 排课 → 通知 → 确认 → 改课"闭环，高德真实地图 + OR-Tools 最短通勤排课 + LangGraph 多轮编排，全程 Git 管理、GitHub 托管、Docker 部署上线。

**Architecture：** 前后端分离。Vue 3 SPA（对话 / 排课 / 日历 / 学员确认页）→ FastAPI（REST + SSE）→ LangGraph 多 Agent 编排（主管路由 + 学员 / 行程 / 排课 / 通知专职 Agent）→ 领域服务层（学员、课程、排课、通知）→ 基础设施（PostgreSQL、OR-Tools CP-SAT、高德 / 短信 / LLM Provider）。所有外部服务走接口 + Mock/真实双实现。

**Tech Stack：** Python 3.12 / uv / FastAPI / SQLAlchemy 2.0 / Alembic / PostgreSQL 17 / LangGraph / OR-Tools CP-SAT / 高德地图 Web 服务 / Vue 3 + Vite + JavaScript + Element Plus / Docker Compose + Caddy / GitHub Actions。

## Global Constraints

- 时区统一 `Asia/Shanghai`；数据库存 UTC，出入口转换，禁止裸 `datetime.now()`。
- 密钥只走环境变量，仓库内只允许出现 `.env.example`。
- 每节课时长只能取 60 / 90 / 120 分钟。
- 所有写操作必须先复述要点、人工确认后才执行；课表未经教练确认，禁止发任何通知。
- 地图 / 短信 / ASR / 视觉模型必须是"接口 + Mock/真实可切换"，业务代码不感知实现。
- P0 按**单教练**建模，但所有业务表预留 `coach_id`，为 P1 多教练留路。
- 课程"完成"才累计驾驶时长；状态机口径写进设计说明，全系统不得漂移。

---

## 0. 一页速览

| 阶段 | 名称 | 工时 | 核心产出 | 一句话验收 |
|---|---|---|---|---|
| M0 | 立项与工程基线 | 0.5d | 仓库、目录、CI 空跑、环境变量模板 | 新机器 clone 后一条命令跑通空测试，CI 绿 |
| M1 | 设计与建模 | 1d | ER 图、状态机、对话状态图、排课数学模型、API 契约 | 能讲清每个功能的输入/输出/异常分支 |
| M2 | 数据层 | 1d | 表结构、迁移、种子数据 | 空库 `upgrade head` 成功，seed 出 6 名学员 |
| M3 | 业务层 CRUD + 校验 | 1d | 学员/课程服务、冲突校验、状态机、时长累计 | 单测覆盖边界，脚本完成全量增删改查 |
| M4 | 地图与缓存 | 1d | 地理编码、驾车矩阵、缓存表 | 任意两地址查到时间，第二次走缓存 |
| M5 | 排课求解器 | 1d | CP-SAT 模型、独立校验器、无解诊断 | 6 学员 7 天 ≤30s 出解，独立校验 100% 通过 |
| M6 | Agent 编排 | 1.5d | LangGraph 图、工具、确认中断、多 Agent | 8 条剧本对话通过，重启后能恢复中断 |
| M7 | 通知确认闭环 | 0.5d | Mock 短信、确认链接页、回执回写、重试 | 确认后排课全链路状态自动流转 |
| M8 | 多模态与语音 | 0.5d | 图片建档、语音入口（浏览器 ASR） | 3 张地址截图正确提取并编码 |
| M9 | 前端页面 | 1d | 对话 / 排课 / 日历 / 确认页 | 手机宽度可完成 5 分钟全流程 |
| M10 | 测试、文档、Demo | 0.5d | README、seed、Demo 脚本/录屏 | 陌生人按 README 15 分钟跑通 |
| M11 | 容器化与上线 | 1d | 镜像、Compose、HTTPS、CI/CD、备份 | 公网 HTTPS 可访问，重启自愈，一键回滚 |

> 手册给的是 7 天节奏。上面是 **8 天版**（把部署单独拆出来，因为"部署 + 备案 + HTTPS"本身就是一天的坑）。只有 7 天时：M9 前端降到"能用就行"，M11 压缩到 Day 7 晚上，用 Caddy Basic Auth 兜底。

---

## 1. 开工前必须搞定的事（Day 0，今天 2 小时）

### 1.1 账号与密钥（阻塞项，缺一个就卡住后面的里程碑）

| # | 事项 | 用在哪 | 怎么弄 | 是否花钱 | 环境变量名 | 最晚需要 |
|---|---|---|---|---|---|---|
| 1 | GitHub 账号 + 邮箱验证 | 代码托管、CI | github.com 注册，开 2FA | 免费 | — | M0 |
| 2 | 高德开放平台 Key（**Web 服务**类型） | 地理编码、驾车矩阵 | lbs.amap.com → 控制台 → 应用管理 → 新建 Key → 服务平台选「Web服务」 | 个人开发者有免费配额 | `AMAP_KEY` | M4（建议 Day 0 就申请） |
| 3 | LLM API Key（文本 + 视觉） | 意图、槽位、工具调用、图片识别 | 文本：DeepSeek（`deepseek-flash`，OpenAI 兼容）；视觉：阿里云百炼 `qwen-vl-max`（两套 Key，都走 OpenAI 兼容协议） | 都有免费额度/低价 | `LLM_API_KEY` `LLM_BASE_URL` `LLM_MODEL` `VISION_API_KEY` `VISION_BASE_URL` `VISION_MODEL` | M6（建议 Day 0） |
| 4 | 服务器 | 部署 | 阿里云/腾讯云轻量应用服务器，**2C4G**、Ubuntu 24.04、40G SSD | 约 ¥60–120/月，学生机更便宜 | — | M11，但**今天就买** |
| 5 | 域名 + ICP 备案 | HTTPS 访问 | 域名注册商买域名；**大陆服务器必须备案**，周期 1–3 周 | 域名 ¥30–60/年 | `DOMAIN` | 今天就提交备案 |
| 6 | Docker Hub / GHCR | 镜像仓库 | 用 GitHub 自带的 GHCR 即可，无需额外注册 | 免费 | — | M11 |
| 7 | LangSmith（可选） | Agent 链路追踪、评测截图 | smith.langchain.com，免费额度 | 免费 | `LANGCHAIN_API_KEY` | M6 |
| 8 | 短信（可选，P1） | 真实短信 | 阿里云短信需企业资质 + 模板报备，个人很难过 | 按条计费 | `SMS_*` | 不做也不影响 P0 |

**关键提醒（很多人栽在这）：**
- 高德 Key 分「Web 服务」「Web 端(JS API)」「iOS/Android」，**服务端调用必须用「Web 服务」**，用错平台会返回"平台不匹配/无效 Key"一类错误（如 `USERKEY_PLAT_NOMATCH`），不是网络问题。
- 走公网就必须考虑**别人能不能改你的数据**。P0 至少加一层登录（单教练账号 + JWT），或者 Caddy `basic_auth` 兜底。裸奔上线 = 数据库被爬。
- 备案没下来之前：先用 `http://服务器IP:8000` 演示，或买香港/新加坡节点（免备案、延迟高）。**不要等备案才开始写代码**。

### 1.2 本机环境（我已检测，结果如下）

| 工具 | 现状 | 结论 / 动作 |
|---|---|---|
| Git | 2.55.0 ✅ | 够用 |
| Python | 3.14.2（默认）、3.13、**3.12** 已装 | **项目固定 3.12**：OR-Tools / LangGraph 生态对最新版 wheel 支持滞后，3.14 容易装不上 |
| uv | 0.13.6 ✅ | 用它管虚拟环境与依赖，别用全局 pip |
| Node | 24.19.0 ✅ | 够用（Vite 要求 ≥20） |
| pnpm | ❌ 未安装 | `corepack enable pnpm`（Node 自带 corepack） |
| Docker | 29.9.2 ✅ | 本地起 PostgreSQL 用 |
| gh CLI | ❌ 未安装 | `winget install --id GitHub.cli`，用于建仓库/PR |

一次性补齐命令（PowerShell）：

```powershell
winget install --id GitHub.cli -e
corepack enable pnpm
# 让 3.12 成为本项目的解释器（uv 会按 .python-version 自动选）
uv python pin 3.12
```

### 1.3 现在就要拍板的 6 个决策（直接影响目录结构和工期）

| 决策 | 推荐 | 备选 | 影响 |
|---|---|---|---|
| 前端做不做 | **做**（P0 排课必须要表单页） | 只做 Streamlit / 纯 API + curl | 不做前端，排课表单体验极差，Demo 观感差一档 |
| 数据库 | **PostgreSQL 17**（Docker） | SQLite 起步 | PG 才能验证 JSONB、并发、迁移；部署也一致 |
| LLM | **DeepSeek（文本）+ qwen-vl-max（视觉）** | 全部换成一家的 Key | 两套 Key 换来更强的工具调用（DeepSeek）与更稳的中文图片识别（qwen-vl） |
| 部署形态 | **Docker Compose + Caddy** | 裸机 systemd + Nginx | Compose 可复现、回滚快 |
| 登录 | **单教练账号 + JWT**（P0 最小实现） | Caddy basic_auth | 决定是否加 `coaches`/`users` 表 |
| 多教练 | **不做，只预留 `coach_id`** | 真做多租户 | 数据隔离会牵动所有查询，P1 再说 |

### 1.4 Day 0 验收（全部打勾才进 M0）

- [ ] `git config --global user.name/user.email` 已设置，`git config --global init.defaultBranch` 为 `main`
- [ ] GitHub 能 `ssh -T git@github.com` 通（国内网络见 §7.4）
- [ ] `AMAP_KEY` 已拿到，用下面这条命令能返回经纬度（把 `你的地址` 换成真实地址）

```powershell
curl "https://restapi.amap.com/v3/geocode/geo?address=北京市朝阳区望京SOHO&city=北京&key=$env:AMAP_KEY"
```

- [ ] LLM Key 能跑通一次 function calling（用官方 SDK 的 hello world 即可）
- [ ] 服务器能 SSH 登录，`docker --version` 有输出
- [ ] 备案已提交（如用大陆服务器 + 域名）
- [ ] 本机 `uv run python -c "import ortools; print(ortools.__version__)"` 能打印版本（在 3.12 环境下）

---

## 2. 技术选型（含论证，可直接改写进"设计说明"）

### 2.1 选型总表

| 层 | 选型 | 版本基线 | 为什么是它 | 备选与放弃原因 |
|---|---|---|---|---|
| 语言 | Python | 3.12 | OR-Tools / LangGraph / FastAPI 生态最全；3.12 的 wheel 覆盖最稳 | 3.14 太新，OR-Tools 常无 wheel；Node 全栈做 CP-SAT 不现实 |
| 包管理 | uv | 最新 | 装依赖秒级、自带 lock、能 pin Python 版本 | poetry 慢；pip+requirements 无锁 |
| Web 框架 | FastAPI | 最新 | 原生 async、Pydantic 校验、自动 OpenAPI（前端可直接生成类型） | Flask 无类型校验；Django 太重 |
| ORM / 迁移 | SQLAlchemy 2.0 + Alembic | 最新 | 2.0 类型化写法；Alembic 是迁移事实标准 | 手写 SQL 后期限难改 |
| 数据库 | PostgreSQL 17 | 17-alpine | JSONB 存排课配置/结果、`timestamptz`、并发稳 | SQLite 无 JSONB、并发写锁表 |
| Agent 编排 | LangGraph | 最新稳定 | 显式状态图 + checkpointer + `interrupt()`，天然支持"人机确认/断点恢复"，正是本项目难点 | 手写 while 循环无法演示状态管理；CrewAI 对中断恢复支持弱 |
| LLM 接入 | OpenAI 兼容协议（`langchain-openai`） | — | 换供应商只改 `base_url` + `model` | 直连各家 SDK 会被绑死 |
| 排课求解 | OR-Tools CP-SAT | 最新 | 手册要求；区间变量 + circuit + 时间维度正好表达"带时间窗的路径调度" | 启发式贪心不可解释、不保证约束 |
| 地图 | 高德 Web 服务 API | v3 geocode / v3 distance / v5 direction | 国内地址覆盖最好、中文地址强 | 百度坐标系不同（BD-09），换供应商要重做转换；Google 国内不可用 |
| 前端 | Vue 3 + Vite + JavaScript + Element Plus | — | Element Plus 表单/表格/日期选择器开箱即用，中文文档全，排课表单半天能搭完；不引入 TypeScript，降低第一周心智负担 | 手写 CSS 会吃掉一天；React 对新手要额外学 JSX/Hooks |
| 日历 | FullCalendar（Vue 3 版 `@fullcalendar/vue3`） | — | 周/日视图现成，支持事件拖拽（P1） | 自研日历至少半天 |
| 语音 | 浏览器 Web Speech API（ASR/TTS）+ 服务端 Provider 接口 | — | 零成本、真实可用、Demo 有"说话"效果 | 火山/讯飞要企业资质与计费，放 P1 |
| 图片 | 多模态 LLM（qwen-vl） | — | 地址截图/纸质表格可直接抽取，无需自建 OCR | PaddleOCR 只能识别文字，不懂"哪个是手机号" |
| 短信 | Provider 接口 + Mock（控制台 + 通知表） | — | 手册明确先 Mock | 阿里云短信个人难报备 |
| 部署 | Docker Compose + Caddy | Caddy 2.8+ | 自动 HTTPS、配置 10 行、反代 + 静态一站搞定 | Nginx + certbot 要手工续期 |
| CI/CD | GitHub Actions → GHCR → SSH 部署 | — | 免费、和仓库天然集成 | Jenkins 要另养一台机器 |
| 测试 | pytest + pytest-asyncio + httpx | — | FastAPI 官方推荐组合 | — |

### 2.2 五条必须能讲出来的选型理由（面试必问）

1. **为什么 LangGraph 而不是自己写循环**：多轮对话本质是状态机；`interrupt()` + Postgres checkpointer 让"高危操作二次确认"和"进程重启后恢复会话"变成框架能力，而不是自己维护一堆 session 字典。
2. **为什么 CP-SAT 而不是遗传算法/贪心**：约束是硬性的（不重叠、通勤缓冲、工作窗），CP-SAT 能证明可行/不可行，还能给出目标值；启发式只能"看起来差不多"，面试官一问"你怎么保证 H5"就露馅。
3. **为什么地图结果必须缓存**：排课一次要算 N×(N−1) 条弧，N=10 就是 90 次调用；不缓存会打爆配额、拖慢求解。缓存键用「起点经纬度(5 位小数)→终点经纬度+策略」。
4. **为什么外部服务要 Provider 接口**：Mock 让 CI 和 Demo 不依赖网络与配额；真实实现只换注入，业务层零改动——这就是工程化。
5. **为什么先做后端契约再做前端**：FastAPI 自动生成 OpenAPI，前端类型和 Mock 都从契约来，避免"接口对不上"返工。

### 2.3 版本基线（写法：lock 文件为准，下面只是最低要求）

```text
python = "3.12"
fastapi >= 0.115
sqlalchemy >= 2.0
alembic >= 1.13
pydantic >= 2.9
langgraph >= 0.2
langgraph-checkpoint-postgres >= 2.0
langchain-openai >= 0.2
ortools >= 9.10
psycopg[binary] >= 3.2
pytest >= 8
```

> 不要抄具体小版本号进 README，统一写"见 `uv.lock`"。半年后小版本全变了，锁文件才是可复现的真相。

### 2.4 明确"不选"的东西（省时间）

- ❌ 不上微服务、不上 K8s：单机 Compose 足够，多一层就是多一天。
- ❌ 不上 Redis（P0）：地图缓存放 PG 表就够；会话靠 LangGraph checkpointer。P1 再引入做限流/队列。
- ❌ 不做小程序：审核周期不可控，Web 足够演示。
- ❌ 不接真实短信：个人资质过不了，Mock 完全满足验收。
- ❌ 不用 Celery：排课是同步请求（≤30s），通知 Mock 是同步写库；真需要异步时再上。

---

## 3. 系统架构与仓库结构

### 3.1 分层架构

```mermaid
flowchart TB
    U[教练] -->|文字 / 语音 / 图片| FE[Vue 3 SPA<br/>对话 · 排课 · 日历]
    S[学员] -->|短信链接| CP[确认页 /confirm/:token]
    FE -->|REST + SSE| API[FastAPI]
    CP --> API
    API --> G[LangGraph 编排层<br/>主管路由 + 专职 Agent]
    G --> A1[学员 Agent]
    G --> A2[行程 Agent]
    G --> A3[排课 Agent]
    G --> A4[通知 Agent]
    A1 --> D[领域服务层<br/>students / lessons / schedules / notifications]
    A2 --> D
    A3 --> D
    A4 --> D
    D --> DB[(PostgreSQL 17)]
    D --> MAP[MapProvider<br/>高德 / Mock]
    D --> SMS[SmsProvider<br/>Mock / 阿里云]
    A3 --> CP2[OR-Tools CP-SAT]
    CP2 --> D
    G --> LLM[LLM Provider<br/>OpenAI 兼容]
```

**依赖规则（写进 CONTRIBUTING 或 README）：** `api → agent → services → repositories → models`，禁止反向 import；`providers` 只被 `services` 调用，Agent 不得直接碰 HTTP 客户端。

### 3.2 目录结构（monorepo，一个仓库两个应用）

```text
coach-agent/
├─ backend/
│  ├─ pyproject.toml
│  ├─ uv.lock
│  ├─ alembic.ini
│  ├─ app/
│  │  ├─ main.py                 # FastAPI 装配、/health
│  │  ├─ config.py               # pydantic-settings，全部环境变量
│  │  ├─ db/
│  │  │  ├─ session.py
│  │  │  └─ base.py
│  │  ├─ models/                 # SQLAlchemy: student, lesson, schedule, notification, coach
│  │  ├─ schemas/                # Pydantic 请求/响应
│  │  ├─ repositories/           # 只做 SQL，不做业务判断
│  │  ├─ services/
│  │  │  ├─ student_service.py
│  │  │  ├─ lesson_service.py    # 冲突校验、状态机、时长累计
│  │  │  ├─ schedule_service.py
│  │  │  └─ notification_service.py
│  │  ├─ providers/
│  │  │  ├─ map/                 # base.py / amap.py / mock.py
│  │  │  ├─ sms/                 # base.py / mock.py / aliyun.py(P1)
│  │  │  ├─ llm/                 # factory.py
│  │  │  └─ vision/              # base.py / qwen_vl.py / mock.py
│  │  ├─ scheduling/
│  │  │  ├─ model.py             # CP-SAT 建模
│  │  │  ├─ solver.py            # 求解入口、超时、无解诊断
│  │  │  └─ validator.py         # 独立约束校验器（不复用求解器代码）
│  │  ├─ agent/
│  │  │  ├─ graph.py             # StateGraph 装配
│  │  │  ├─ state.py             # 状态 schema
│  │  │  ├─ supervisor.py        # 路由
│  │  │  ├─ agents/              # student / lesson / schedule / notify
│  │  │  ├─ tools/               # LangChain tool 定义
│  │  │  └─ prompts/
│  │  └─ api/
│  │     ├─ deps.py
│  │     └─ routes/              # chat, students, lessons, schedules, notifications, confirm, auth
│  ├─ tests/
│  │  ├─ unit/                   # 冲突校验、状态机、求解器
│  │  ├─ integration/            # API + DB
│  │  └─ fixtures/
│  └─ scripts/
│     ├─ seed.py                 # 6 名学员 + 教练 + 一周课程
│     └─ demo.py                 # 端到端演示脚本
├─ frontend/
│  ├─ package.json
│  ├─ vite.config.js             # 开发服务器 + /api 代理到 8000（免 CORS）
│  ├─ index.html
│  └─ src/
│     ├─ main.js                 # 挂载 Vue + Element Plus + 路由
│     ├─ App.vue                 # 顶部导航 + <router-view>
│     ├─ router/index.js         # 5 个页面路由
│     ├─ api/client.js           # axios 实例、token 注入、错误提示
│     ├─ pages/                  # Chat / Schedule / Calendar / Confirm / Login
│     ├─ components/             # 可复用组件（消息气泡、确认卡片、课表行）
│     └─ styles/main.css
├─ deploy/
│  ├─ docker-compose.yml
│  ├─ Dockerfile.api
│  ├─ Dockerfile.web
│  ├─ Caddyfile
│  └─ .env.example
├─ docs/
│  ├─ design.md                  # 设计说明（提交物）
│  ├─ api.md                     # 可选：OpenAPI 导出
│  └─ demo.md                    # 演示脚本 + 录屏链接
├─ .github/workflows/ci.yml
├─ .github/workflows/deploy.yml
├─ .gitignore
├─ .gitattributes
├─ .env.example
├─ .pre-commit-config.yaml
└─ README.md
```

---

## 4. 领域模型与关键设计（M1 的产出，先想清楚再写代码）

### 4.1 数据表

| 表 | 关键字段 | 说明 |
|---|---|---|
| `coaches` | id, name, phone, depot_address, depot_lng, depot_lat, daily_max_minutes(默认480), work_start(08:00), work_end(20:00), time_preference, created_at | 出发地是排课起点，必填 |
| `students` | id, coach_id, name, phone, address, lng, lat, status(active/paused/graduated/deleted), purchased_minutes, preferred_duration, accumulated_minutes, time_preference_hard, time_preference_soft, note, created_at | 同名不同 ID；`phone` 唯一约束按 coach 维度 |
| `lessons` | id, coach_id, student_id(NULL=个人事务), type(lesson/event), date, start_at, end_at, duration_minutes, address, lng, lat, status(pending/confirmed/completed/cancelled), schedule_id, source(manual/agent/schedule), created_at | 个人事务允许 `student_id` 为空、不参与通勤约束 |
| `schedules` | id, coach_id, start_date, end_date, student_ids(JSONB), config(JSONB), status(draft/solved/confirmed/applied/failed), objective_value, total_travel_minutes, result(JSONB), created_at | 求解结果整包存 JSONB，便于回放 |
| `notifications` | id, lesson_id, channel(mock/sms), template, content, status(pending/sent/failed/delivered/confirmed), retry_count, provider_msg_id, confirm_token, sent_at, confirmed_at | 一节课一条通知，改课重发时新增记录 |
| `map_cache` | id, kind(geocode/route/matrix), cache_key, payload(JSONB), expires_at, created_at | `cache_key` 唯一；过期可重算 |
| `audit_logs` | id, coach_id, action, entity, entity_id, before(JSONB), after(JSONB), created_at | 撤销与追责 |

### 4.2 课程状态机（口径必须写进设计说明）

```mermaid
stateDiagram-v2
    [*] --> 待确认: 新建课程
    待确认 --> 学生已确认: 学员回执 / 链接确认
    学生已确认 --> 待确认: 修改时间或地点（自动重新通知）
    待确认 --> 已取消: 删除 / 取消
    学生已确认 --> 已取消: 取消并通知学员
    待确认 --> 已完成: 教练标记完成
    学生已确认 --> 已完成: 课后标记完成
    已完成 --> [*]
    已取消 --> [*]
```

规则：`已完成` 时按 `duration_minutes` 累加 `students.accumulated_minutes`，同一课程只累加一次（`completed_at` 幂等）；`已取消` 不累计。手册只写了两个状态，**"已完成"是我们的补充**，必须在设计说明里声明理由。

### 4.3 对话状态图

```mermaid
stateDiagram-v2
    [*] --> 意图识别
    意图识别 --> 槽位填充: 信息不全
    槽位填充 --> 意图识别: 已补齐
    意图识别 --> 方案预览: 排课 / 改课
    意图识别 --> 待确认: 其他写操作
    方案预览 --> 待确认: 教练采纳方案
    待确认 --> 执行: 教练确认
    待确认 --> 意图识别: 驳回 / 改口径
    执行 --> 结果播报
    结果播报 --> 可撤销: 5 分钟内
    可撤销 --> [*]
    结果播报 --> [*]
```

LangGraph 落地：`StateGraph` 一个节点 = 一个状态；`待确认` 用 `interrupt()` 挂起，前端收到 `{type:"confirm_required", summary}` 后回传 `Command(resume="yes")`；checkpointer 用 Postgres，`thread_id = f"{coach_id}:{conversation_id}"`。

### 4.4 排课 CP-SAT 建模（这是项目含金量核心）

**集合与参数**

- 学员 `s ∈ S`（只含 active）、日期 `d ∈ D`（排课周期，天）、每学员需求节数 `K_s`、时长 `dur_s ∈ {60,90,120}`。
- 时间离散到分钟，`H = work_end - work_start`（默认 720）。
- `travel[i][j]`：驾车分钟（含 10 分钟缓冲，来自缓存矩阵）；`0` 号节点 = 教练出发地。

**决策变量**

| 变量 | 类型 | 含义 |
|---|---|---|
| `y[s,d]` | Bool | 学员 s 在第 d 天有课 |
| `x[d,i,j]` | Bool | 第 d 天从 i 直接到 j（i,j ∈ {0}∪S） |
| `st[s,d]` | Int(0..H-dur_s) | 在该天的开始分钟（相对 work_start） |
| `dly[s,d]` | Int(0..H) | 软偏好偏差（分钟） |

**硬约束映射（与手册 H1–H8 一一对应）**

| 编号 | CP-SAT 写法 |
|---|---|
| H1 | `y[s,d] = 0` for 非 active 学员；候选集在建模前就过滤 |
| H2 | 每天一个 `AddCircuit(x[d])`；同一时刻只有一条路径，天然不重叠 |
| H3 | `dur_s ∈ {60,90,120}`；用 `AddAllowedAssignments` 或布尔选择 + `OnlyEnforceIf` |
| H4 | `0 ≤ st[s,d]` 且 `st[s,d] + dur_s ≤ H` |
| H5 | `st[j,d] ≥ st[i,d] + dur_i + travel[i][j] - M·(1 - x[d,i,j])`，`M = H + max_travel`；`travel` 已含 10 分钟缓冲 |
| H6 | 对每周 `w`：`Σ_{d∈w} y[s,d] ≤ freq` |
| H7 | `Σ_s y[s,d]·dur_s ≤ daily_max_minutes` |
| H8-硬 | 允许的星期：`y[s,d] = 0`；允许时段：`st[s,d]` 的 domain 取交集，不可行直接判无解 |
| H8-软 | `dly[s,d] ≥ abs(st[s,d] - 偏好窗口中心)` 的线性化（拆早到/晚到两个非负变量） |

**目标函数**

```text
minimize  Σ_{d,i,j} travel[i][j] · x[d,i,j]        # 主目标：总通勤最短
        + λ1 · Σ dly[s,d]                           # 软偏好偏差
        + λ2 · Σ 未满足的软偏好项
        + ε  · 每天课程数的方差（可选，避免某天过载）
```

`λ1` 取 1（1 分钟偏差 ≈ 1 分钟通勤），写进配置项并在设计说明里解释权重含义；求解器 `max_time_in_seconds=30`，`num_search_workers=4`。

**无解诊断（验收会看）**：给每个学员一个假设变量 `assume[s]`，`Add(y[s,d] ≤ assume[s])` 用 `OnlyEnforceIf` 之外的软方式（或直接对学员子集求解），求解后用 `sufficient_assumptions_for_infeasibility` 拿到最小冲突集，返回"张三：要求的时间窗与工作窗无交集"这类可解释原因。

**独立校验器**：`validator.py` 只吃"输入参数 + 结果 JSON"，重新检查 H1–H8 与时长/地点，不复用建模代码。测试里对随机 20 组参数跑"求解 → 校验"，必须全通过。这是防止"求解器自证清白"的关键设计。

### 4.5 外部服务抽象

```python
class MapProvider(Protocol):
    async def geocode(self, address: str, city: str) -> GeoPoint: ...
    async def travel_matrix(self, points: list[GeoPoint]) -> list[list[int]]: ...

class SmsProvider(Protocol):
    async def send(self, phone: str, content: str) -> SendResult: ...
```

- 工厂按 `MAP_PROVIDER=amap|mock`、`SMS_PROVIDER=mock|aliyun` 注入，业务层只依赖 Protocol。
- 短信确认链接：`/confirm/{token}`，token 用 `itsdangerous` 签发（含 `lesson_id` + 过期时间 7 天），一次性消费后置 `used_at`。
- 通知重试：指数退避 3 次（1s/5s/30s），每次写 `notifications` 一条状态变更记录，最终 `failed` 要能在页面上看到。

### 4.6 安全与幂等（部署到公网前必须做）

- 认证：`POST /auth/login`（手机号 + 固定验证码 or 密码）→ JWT，所有 `/api/*` 校验；`/confirm/*` 公开但带签名 token。
- 所有写接口带 `Idempotency-Key`，服务端落 `idempotency_keys` 表（或用 `audit_logs` 唯一索引），防止 Agent 重试造成重复建档/重复发短信。
- 日志脱敏：手机号中间四位打码，`Authorization`、`key` 一律不进日志。
- CORS 只允许 `FRONTEND_ORIGIN`；生产关掉 `/docs`（或加认证）。

---

## 5. 分阶段实施步骤与验收

> 每个阶段结束都：跑验收 → 打 commit → 打 tag（`v0.x`）。验收不过，**不加新功能**，先还债。

### M0 立项与工程基线（0.5d）

**做什么**

1. `git init`，按 §3.2 建目录骨架（空 `__init__.py` 即可）。
2. `.gitignore`（Python + Node + env + 数据）、`.gitattributes`（`* text=auto eol=lf`）、`.env.example`（只列 key，不含值）。
3. `backend/pyproject.toml` + `uv sync`；`frontend` 用 `pnpm create vite` 初始化。
4. `.pre-commit-config.yaml`：ruff check、ruff format、gitleaks（防密钥）。
5. `.github/workflows/ci.yml`：ruff + pytest + 前端 build（先空跑）。
6. README 骨架：一句话简介、架构图、快速开始（含可执行命令）、目录说明；Demo 步骤与截图留到 M10 补。

**验收标准**

```powershell
git clone <repo> tmp-check; cd tmp-check/backend
uv sync
uv run pytest -q          # 0 collected 也算通过
uv run ruff check .
```

- [ ] 干净 clone 后上面三条命令全部成功（CI 也要绿）
- [ ] `git ls-files | Select-String "\.env$"` 无输出
- [ ] `pre-commit run --all-files` 通过
- [ ] push 后 GitHub Actions 在 5 分钟内变绿

**提交点：** `chore: bootstrap repo, backend skeleton, ci`

---

### M1 设计与建模（1d）

**做什么**

1. `docs/design.md`：技术选型表（§2 改写）、模块划分、ER 图、课程状态机、对话状态图、排课变量/约束/目标定义、异常分支清单。
2. 接口契约：先写 OpenAPI 草案（或 FastAPI 的 `schemas/` + 路由占位），确定 `POST /api/chat`、`/api/students`、`/api/lessons`、`/api/schedules/solve`、`/api/notifications/{id}/confirm` 的请求/响应。
3. 20 条对话验收用例（JSONL 或 Markdown 表格）：输入、期望意图、期望工具、期望结果。
4. 画图：架构图、ER、状态机、对话图（Mermaid 即可，GitHub 直接渲染）。

**验收标准**

- [ ] 随便挑一个功能（如"改课"），能在 2 分钟内讲清：输入、校验、状态变化、通知副作用、失败回滚
- [ ] H1–H8 每条都能指出：对应哪个变量/约束、代码准备放哪个文件
- [ ] 20 条对话用例覆盖：建档、查学员、排课、确认、改课、取消、图片、歧义、槽位缺失、越权
- [ ] 设计说明里能回答"为什么不用遗传算法""为什么缓存矩阵""为什么 LangGraph"

**提交点：** `docs: design spec, er diagram, dialog state machine, cpsat model`

---

### M2 数据层（1d）

**做什么**

1. `deploy/docker-compose.dev.yml` 起 PostgreSQL 17（本地开发只起 db）。
2. SQLAlchemy 模型（7 张表，§4.1）+ 索引（`lessons(coach_id, date)`、`students(phone)`、`map_cache(cache_key)` unique）。
3. Alembic 初始化 + 第一版迁移。
4. `scripts/seed.py`：1 名教练（望京出发）+ 6 名学员（北京不同方位、经纬度真实）+ 一周课程。

**验收标准**

```powershell
docker compose -f deploy/docker-compose.dev.yml up -d db
uv run alembic upgrade head
uv run python -m scripts.seed
docker compose exec db psql -U app -d coach -c "select count(*) from students;"   # 6
docker compose exec db psql -U app -d coach -c "select name,lng,lat from students;" # 经纬度非空
uv run alembic downgrade -1 && uv run alembic upgrade head                        # 可回滚
```

- [ ] 空库一条命令建全表；重复执行 seed 不报错（幂等：先清空或用 `ON CONFLICT`）
- [ ] 6 名学员地址分布在北京 4 个以上方位（排课 Demo 才有对比效果）

**提交点：** `feat(db): models, migrations and seed data`

---

### M3 业务层 CRUD + 冲突校验 + 状态机（1d）

**做什么**

1. `student_service`：创建（手机号 `^1[3-9]\d{9}$`）、查询（姓名/手机/状态）、更新、状态流转、累计时长。
2. `lesson_service`：增删改查；时长必须 ∈ {60,90,120} 且等于 `end-start`；**冲突校验**（同教练时段重叠 + 前后课通勤缓冲）。
3. 状态机：新建 = 待确认；改已确认课程 → 回退待确认；完成 → 累计时长；取消 → 不累计。
4. 个人事务（`type=event`）：不参与通勤缓冲，但占用时间。
5. **手工调整课时**（手册明确允许）：`adjust_minutes(student_id, delta, reason)` 写 `audit_logs`，与"课程驱动累加"分开统计，页面上显示"课程累计 / 手工调整"两个数，避免对不上账。
6. 单元测试：相邻 0 缓冲、跨天、跨城、改期、重复完成、删除已确认课程、手工调整。

**验收标准**

```powershell
uv run pytest tests/unit/test_lesson_conflicts.py -v
uv run pytest -q
```

- [ ] 冲突用例覆盖：完全重叠、部分重叠、间隔 < 驾车时间、间隔 = 驾车时间（通过）、个人事务相邻
- [ ] 同一课程标记完成两次，累计时长只加一次
- [ ] 修改已确认课程后 `status == pending`，且生成一条待发通知
- [ ] 用 curl/httpx 脚本完成"建档 → 排课 → 改课 → 删除"，全部返回预期状态码

**提交点：** `feat(lesson): crud, conflict validation, status machine`

---

### M4 地图服务与缓存（1d）

**做什么**

1. `AmapProvider`：geocode、distance（`/v3/distance?type=1` 驾车）、driving 路线（`/v5/direction/driving`，取 polyline 给前端画线）。
2. `MockMapProvider`：内置北京 8 个地标坐标 + 直线距离 × 1.4 / 30km/h 估算时间。
3. 缓存：`map_cache` 表 + 进程内 LRU（两层）；geocode 永久有效（地址不变），route 30 天；缓存键含 provider 版本。
4. 错误处理：超时 5s、重试 2 次、配额错误（`infocode` 10003/10004 等）转成明确业务异常。
5. 批量预热脚本：给定学员列表，一次性算全 N×N 矩阵并落库。

**验收标准**

```powershell
uv run python -m scripts.warm_matrix --coach 1
uv run pytest tests/unit/test_map_cache.py -v
```

- [ ] 任意两名学员地址能返回驾车分钟与距离，误差可接受（对照高德网页版 ±20%）
- [ ] 同一对地址第二次调用 < 100ms，日志出现 `cache_hit=true`
- [ ] 无 Key / 断网时返回 `MapServiceUnavailable`，不 500 裸抛
- [ ] 清空缓存后批量预热 6 名学员（30 条弧）耗时 < 30s，配额消耗可统计

**提交点：** `feat(map): amap provider, travel matrix, two-level cache`

---

### M5 排课求解器（1d）

**做什么**

1. `scheduling/model.py`：按 §4.4 建 CP-SAT 模型（含软偏好、时长选择）。
2. `scheduling/solver.py`：输入校验（日期范围、学员数 ≤ 20）、30s 超时、结果解析成"按天课表 + 每日路线 + 总通勤"。
3. `scheduling/validator.py`：独立校验 H1–H8。
4. 无解诊断：返回冲突学员与原因。
5. 单测：可行解、无解、单学员、跨周频次、工作窗边界。

**验收标准**

```powershell
uv run python -m scripts.demo_solve --students 6 --days 7
uv run pytest tests/unit/test_scheduler.py -v
```

- [ ] 6 名学员 / 7 天 / 每周 1 次：≤30s 出解，`validator` 全绿
- [ ] 目标值可打印（总通勤分钟），且与"按结果逐段累加"一致（±1 分钟）
- [ ] 人为构造无解（学员硬性要求周日、教练工作窗排除周日）→ 返回该学员 + 原因，而不是 500
- [ ] 固定随机种子跑 10 次，结果稳定或目标值差异 < 5%（CP-SAT 多线程不保证完全确定，需在文档说明）

**提交点：** `feat(schedule): cpsat model, validator, infeasibility diagnosis`

---

### M6 Agent 编排（1.5d）

**做什么**

1. LangGraph `StateGraph`：`parse_intent → route → (student|lesson|schedule|notify)_agent → tools → confirm → execute → respond`。
2. 主管路由（supervisor）：按意图分派；歧义时返回选项（"你说的是张三还是张珊？"）。
3. 工具集（每个都带 Pydantic schema）：`create_student`、`search_students`、`update_student`、`adjust_minutes`、`create_lesson`、`reschedule_lesson`、`cancel_lesson`、`query_lessons`、`start_scheduling`、`apply_schedule`、`get_calendar_link`、`send_notifications`、`undo_last_action`。
4. `interrupt()` 做写操作确认；`Command(resume=...)` 恢复；Postgres checkpointer。
5. SSE 流式：`POST /api/chat` 返回 `text/event-stream`，事件类型 `token` / `tool_call` / `confirm_required` / `done` / `error`。
6. 撤销：`audit_logs` 反操作，5 分钟窗口。

**验收标准**

```powershell
uv run pytest tests/integration/test_agent_flows.py -v
uv run python -m scripts.demo_chat
```

- [ ] 8 条剧本全通过（建档缺字段追问、指代"他那节课"、多学员歧义、改课回退、取消二次确认、排课确认、查询、撤销）
- [ ] 任何写操作在确认前，数据库无变化（测试断言 count 不变）
- [ ] 对话中途 kill 进程再重启，用同一 `thread_id` 能继续（checkpointer 生效）
- [ ] 工具调用失败（如地图超时）时，Agent 给出可读原因，不吐堆栈

**提交点：** `feat(agent): langgraph multi-agent graph with hitl confirmation`

---

### M7 通知与确认闭环（0.5d）

**做什么**

1. `SmsProvider` + `MockSmsProvider`（打印 + 写 `notifications`）。
2. 模板渲染（学员称呼、日期星期、时间、地点、确认链接）。
3. `POST /api/schedules/{id}/confirm` → 批量发通知（逐条事务 + 重试）。
4. `/confirm/{token}` 页面 + `POST /api/confirm/{token}` → 状态回写 `confirmed`、通知 `confirmed`。
5. 失败重试与状态记录；改课重发新通知并作废旧 token。

**验收标准**

- [ ] 排课确认 → 生成 6 条通知记录，状态 `sent`，控制台打印完整短信
- [ ] 打开确认链接 → 课程变"学生已确认"，日历上 `[待确认]` 前缀消失
- [ ] 修改已确认课程 → 状态回退 + 新通知 + 旧 token 失效
- [ ] 模拟短信失败（Mock 抛异常）→ 重试 3 次 → `failed`，接口返回部分成功明细

**提交点：** `feat(notify): mock sms, confirm token, retry and status callback`

---

### M8 图片与语音入口（0.5d）

**做什么**

1. `POST /api/chat/image`（multipart）：多模态 LLM 提取 `{name, phone, address}`，返回待确认卡片；确认后建档。
2. 地址截图场景：只取地址 → geocode → 返回坐标与标准化地址。
3. 语音：前端 `MediaRecorder` + 浏览器 Web Speech API 转文字（Chrome/Edge），失败降级为"上传音频 + 服务端 Mock 转写"。
4. TTS：`speechSynthesis` 播报 Agent 回复（开关）。

**验收标准**

- [ ] 3 张不同来源的地址截图（聊天位置卡片、地图截图、手写地址）都能提取并编码成功
- [ ] 字段缺失/置信度低时，Agent 明确追问，不瞎猜
- [ ] 语音说"帮我查一下明天的课"，能走完整链路并语音播报结果
- [ ] 非图片文件 / 超大文件返回 4xx + 可读提示

**提交点：** `feat(multimodal): image extraction and voice entry`

---

### M9 前端页面（1d）

**做什么**

1. `/chat`：消息流、SSE 渲染、确认卡片（确认/驳回/撤销）、图片上传、语音按钮。
2. `/schedule`：学员多选、日期范围、每学员节数/时长、求解按钮、结果表 + 每日路线 + 总通勤、确认生效。
3. `/calendar`：周视图（FullCalendar），事件按状态着色，待确认带 `[待确认]`。
4. `/confirm/:token`：移动端优先的确认页（学员用）。
5. `/login`：单教练登录。
6. `/settings`（可并入对话页侧栏）：教练出发地、每日最大课时、工作时段——这三项是排课的硬输入，至少要有最简表单，不能只靠 seed 写死。

**验收标准**

- [ ] 手机宽度（375px）下，从排课到确认的 5 分钟演示全程不需要 curl
- [ ] 求解中显示 loading 与超时提示；无解显示具体学员与原因
- [ ] 页面刷新后对话历史还在（从后端拉取）
- [ ] 控制台无报错，Lighthouse 性能 ≥ 70（不强制，但别是 30）

**提交点：** `feat(web): chat, scheduling and calendar pages`

---

### M10 测试、文档、种子数据、Demo（0.5d）

**做什么**

1. README：一句话简介、架构图、功能清单、**5 分钟快速开始**、环境变量表、Demo 步骤、测试命令、部署说明、已知限制。
2. `scripts/seed.py` 幂等；`scripts/demo.py` 跑完 7 步 Demo。
3. 单测补齐：冲突校验、求解器、状态机；集成测试：API 主链路。
4. 录屏 3–5 分钟（按手册 Demo 脚本 7 步）。

**验收标准**

- [ ] 找一个人（或用全新目录 + 新 venv）按 README 从零跑通，≤15 分钟，不需要问你
- [ ] `uv run pytest -q` 全绿；核心模块（`lesson_service`、`scheduling`）覆盖率 ≥ 70%
- [ ] `python -m scripts.demo` 一条命令完成"建档 → 排课 → 通知 → 确认 → 改课"
- [ ] README 里的截图/录屏链接可访问

**提交点：** `docs: readme, demo script and seed data`，打 tag `v0.9.0`

---

### M11 容器化、CI/CD 与上线（1d）

**做什么**

1. `Dockerfile.api`（多阶段、非 root 用户、`uv sync --frozen --no-dev`）、`Dockerfile.web`（build 后 Caddy 托管）。
2. `deploy/docker-compose.yml`：`db` + `api` + `caddy`，healthcheck、`restart: unless-stopped`、named volume、资源限制。
3. `Caddyfile`：自动 HTTPS、`/api/*` 反代、SPA fallback、安全头。
4. GitHub Actions：`ci.yml`（PR 必跑）、`deploy.yml`（tag 触发：构建 → 推 GHCR → SSH 到服务器 `compose pull && up -d` → `alembic upgrade head`）。
5. 服务器初始化：非 root 用户、SSH key only、UFW 只开 22/80/443、Docker、2G swap、日志轮转、每日 `pg_dump`。
6. 回滚：镜像 tag 用 git sha，`IMAGE_TAG=xxx docker compose up -d`。

**验收标准（上线 checklist，逐条打勾）**

- [ ] `https://你的域名` 打开是登录页，证书有效（浏览器无警告），HTTP 自动跳 HTTPS
- [ ] `https://你的域名/api/health` 返回 `{"status":"ok","db":"ok"}`
- [ ] 服务器 `reboot` 后 60s 内服务自动恢复，数据还在（volume 生效）
- [ ] 打 tag `v1.0.0` → Actions 自动部署成功，页面版本号变化
- [ ] 回滚到上一个 tag 镜像，5 分钟内恢复
- [ ] `/backup` 下有当天的 `pg_dump` 文件，且能在本地恢复出一个可用库
- [ ] 未登录访问 `/api/students` 返回 401；日志里搜不到明文手机号和密钥
- [ ] 手机 4G 网络下完成一次完整 Demo（不依赖公司 WiFi）

**提交点：** `chore(deploy): docker, caddy, ci/cd and production hardening`，打 tag `v1.0.0`

---

## 6. Git 管理规范

### 6.1 初始化（在项目根目录）

```powershell
git init -b main
git config user.name "你的名字"
git config user.email "你的邮箱"
git config core.autocrlf false
```

`.gitignore` 最小可用版（直接抄）：

```gitignore
# Python
__pycache__/
*.py[cod]
.venv/
.pytest_cache/
.ruff_cache/
.mypy_cache/
*.egg-info/

# Node
node_modules/
dist/
.vite/

# 环境与密钥
.env
.env.*
!.env.example
*.pem
*.key

# 数据与产物
*.db
*.sqlite3
backups/
data/
*.log

# 编辑器 / 系统
.idea/
.vscode/
.DS_Store
Thumbs.db
```

`.gitattributes`：

```gitattributes
* text=auto eol=lf
*.png binary
*.jpg binary
*.pdf binary
```

`.env.example`（只放 key，不放值）：

```dotenv
APP_ENV=dev
DATABASE_URL=postgresql+psycopg://app:app@localhost:5432/coach
AMAP_KEY=
LLM_API_KEY=
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
VISION_API_KEY=
VISION_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
VISION_MODEL=qwen-vl-max
MAP_PROVIDER=amap
SMS_PROVIDER=mock
JWT_SECRET=change-me
FRONTEND_ORIGIN=http://localhost:5173
```

### 6.2 分支模型（单人也要走，面试会看）

| 分支 | 用途 | 规则 |
|---|---|---|
| `main` | 可演示、可部署 | 只接受 PR 合并；每次合并打 tag |
| `feat/<模块>` | 一个里程碑一个分支 | 例：`feat/student-crud`、`feat/scheduler`、`feat/agent-graph` |
| `fix/<问题>` | 修 bug | 合完即删 |
| `docs/<主题>` | 文档 | 可直推（可选） |

```powershell
git switch -c feat/student-crud
# ... 开发 ...
git add -A
git commit -m "feat(student): add crud with phone validation"
git push -u origin feat/student-crud
gh pr create --fill
gh pr merge --squash --delete-branch
```

> 单人项目也建议走 PR：一是 GitHub 上能形成"开发过程"的证据链，二是强迫自己写变更说明。

### 6.3 Commit 规范（Conventional Commits）

```text
<type>(<scope>): <subject>

type: feat | fix | docs | test | refactor | chore | perf | ci
scope: student | lesson | schedule | agent | notify | map | web | deploy | db
```

好例子：`feat(schedule): enforce travel buffer between lessons`
坏例子：`update`、`改了改`、`fix bug`（面试官看到会扣工程分）

**粒度**：一个 commit 一件事，能编译、能跑测试；禁止"周五晚上一次提交 3000 行"。

### 6.4 密钥与卫生

- 提交前 `pre-commit` 跑 `gitleaks`；没有 pre-commit 时至少 `git diff --cached | Select-String "sk-|AMAP|password"`。
- **万一提交了密钥**：① 立刻去平台作废/轮换（第一优先级，历史清理是第二步）② `git filter-repo --path .env --invert-paths` ③ 强推并通知协作者。
- 大文件（录屏 mp4）不进仓库：放 GitHub Release 或 B 站/网盘，README 放链接。

### 6.5 版本与发布

```powershell
git tag -a v0.5.0 -m "scheduler works end to end"
git push origin v0.5.0
```

| Tag | 含义 |
|---|---|
| `v0.1.0` | 骨架 + CI |
| `v0.3.0` | 业务 CRUD + 地图 |
| `v0.5.0` | 排课可用 |
| `v0.8.0` | Agent + 通知闭环 |
| `v0.9.0` | 前端 + Demo |
| `v1.0.0` | 上线 |

---

## 7. 上传 GitHub（两条路径）

### 7.1 路径 A：gh CLI（推荐，30 秒）

```powershell
winget install --id GitHub.cli -e
gh auth login          # 选 GitHub.com → HTTPS → 浏览器授权
cd C:\Users\ASUS\Desktop\JLAGENT
git init -b main
git add .
git commit -m "chore: bootstrap coach agent project"
gh repo create coach-agent --public --source=. --remote=origin --push
```

> `--public` 便于免费分支保护、Actions 额度和简历展示；不想公开就 `--private`（注意私有仓库分支保护需要 GitHub Pro，以套餐为准）。

### 7.2 路径 B：SSH（不装 gh 也能做）

```powershell
ssh-keygen -t ed25519 -C "你的邮箱"
Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub | Set-Clipboard
# 粘贴到 GitHub → Settings → SSH and GPG keys → New SSH key
ssh -T git@github.com          # 看到 "successfully authenticated" 即可
```

然后在 GitHub 网页新建空仓库（**不要勾** README/.gitignore），再：

```powershell
git remote add origin git@github.com:<用户名>/coach-agent.git
git branch -M main
git push -u origin main
```

### 7.3 建仓后必做的 4 个设置

1. **分支保护**（Settings → Branches → `main`）：Require PR、Require status checks（ci）。
2. **Actions 权限**：Settings → Actions → General → Workflow permissions 选 `Read and write`（推 GHCR 需要）。
3. **Secrets**：`SSH_HOST`、`SSH_USER`、`SSH_KEY`、`GHCR_TOKEN`（或用 `GITHUB_TOKEN` + `packages: write`）。
4. **仓库信息**：Description、Topics（`langgraph` `or-tools` `fastapi` `agent`）、README 首屏截图。

### 7.4 国内网络常见故障

| 现象 | 处理 |
|---|---|
| `Failed to connect to github.com port 443` | 配代理：`git config --global http.proxy http://127.0.0.1:7890`（端口按你的代理改） |
| SSH 22 端口超时 | `~/.ssh/config` 写 `Host github.com / HostName ssh.github.com / Port 443 / User git` |
| push 卡在 `Writing objects` | 大文件没忽略，`git count-objects -vH` 查，超 100MB 必须移出历史 |
| Actions 拉镜像慢 | 用 GHCR（`ghcr.io`）而不是 Docker Hub；必要时配镜像加速 |

---

## 8. 服务器部署

### 8.1 选型与前置

| 项 | 建议 | 说明 |
|---|---|---|
| 配置 | 2C4G / 40G SSD | OR-Tools + PG + API 同机，2G 内存容易 OOM；2C2G 必须加 2G swap |
| 系统 | Ubuntu 24.04 LTS | Docker 官方支持最好 |
| 地域 | 大陆（需备案）或香港（免备案） | 大陆延迟低但备案 1–3 周；Demo 急就香港 |
| 安全组 | 只开 22 / 80 / 443 | 数据库端口绝不对外 |
| 登录 | SSH 密钥，禁用密码 | `PasswordAuthentication no` |

> **你的情况：大陆服务器 + 域名未备案。** 备案没下来之前，域名解析到大陆 IP 的 80/443 会被拦截，所以第一版上线**不要配域名、不要开 80**，直接：
>
> 1. 安全组只放行 `22` 和 `8080`；
> 2. Caddy 监听 `:8080`（HTTP，无证书），访问 `http://服务器IP:8080`；
> 3. 备案通过后，把 Caddy 配置换成域名块（自动申请证书），安全组再开 80/443，其余代码零改动。
>
> 这样"部署"这件事不会卡在备案上；同时**今天就去提交备案**，别等代码写完。

### 8.2 服务器初始化（一次性）

```bash
# 本地把公钥传上去后
ssh root@<ip>
adduser deploy && usermod -aG sudo deploy
rsync --archive --chown=deploy:deploy ~/.ssh /home/deploy
# 先验证 deploy 能 sudo、能登录，再改 sshd 配置，避免把自己锁在外面
sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
systemctl restart ssh
ufw allow OpenSSH && ufw allow 80,443/tcp && ufw --force enable
apt update && apt upgrade -y
curl -fsSL https://get.docker.com | sh
usermod -aG docker deploy
# 2G 内存机器加 swap
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
```

### 8.3 Compose 拓扑

```yaml
services:
  db:
    image: postgres:17-alpine
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DB: coach
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U app -d coach"]
      interval: 5s
      retries: 10
    restart: unless-stopped

  api:
    image: ghcr.io/<owner>/coach-agent-api:${IMAGE_TAG:-latest}
    env_file: .env
    depends_on:
      db: {condition: service_healthy}
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"]
      interval: 10s
      retries: 5
    restart: unless-stopped

  caddy:
    image: caddy:2-alpine
    ports: ["80:80", "443:443"]
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - ./web:/srv:ro
      - caddy_data:/data
      - caddy_config:/config
    depends_on: [api]
    restart: unless-stopped

volumes:
  pgdata:
  caddy_data:
  caddy_config:
```

`Caddyfile`：

```caddyfile
{$DOMAIN} {
    encode zstd gzip
    handle /api/* {
        reverse_proxy api:8000
    }
    handle {
        root * /srv
        try_files {path} /index.html
        file_server
    }
    header {
        X-Content-Type-Options nosniff
        X-Frame-Options DENY
        Referrer-Policy no-referrer
    }
}
```

### 8.4 上线动作

```bash
# 服务器上
mkdir -p /opt/coach && cd /opt/coach
# 从仓库拷 deploy/ 内容，写 .env（真实密钥，权限 600）
# 前端产物由 CI 在 build 后 scp 到 /opt/coach/web（Caddy 直接托管静态文件，不用 node 镜像）
docker compose pull
docker compose run --rm api alembic upgrade head
docker compose up -d
docker compose ps
curl -I https://$DOMAIN
```

### 8.5 CI/CD（GitHub Actions 骨架）

```yaml
# .github/workflows/deploy.yml
name: deploy
on:
  push:
    tags: ["v*"]
jobs:
  build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v4
      - uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - uses: docker/build-push-action@v6
        with:
          context: .
          file: deploy/Dockerfile.api
          push: true
          tags: ghcr.io/${{ github.repository }}-api:${{ github.ref_name }}
  deploy:
    needs: build
    runs-on: ubuntu-latest
    steps:
      - uses: appleboy/ssh-action@v1
        with:
          host: ${{ secrets.SSH_HOST }}
          username: ${{ secrets.SSH_USER }}
          key: ${{ secrets.SSH_KEY }}
          script: |
            cd /opt/coach
            export IMAGE_TAG=${{ github.ref_name }}
            docker compose pull
            docker compose run --rm api alembic upgrade head
            docker compose up -d
            docker image prune -f
```

> 镜像 tag 与 git tag 对齐（`v1.0.0`），回滚就是 `IMAGE_TAG=v0.9.0 docker compose up -d`。

### 8.6 运维三件套

```bash
# 备份（每天 03:00）
docker compose exec -T db pg_dump -U app coach | gzip > /opt/coach/backups/coach-$(date +%F).sql.gz
find /opt/coach/backups -mtime +7 -delete
# 恢复演练（一月一次）
gunzip -c coach-2026-12-01.sql.gz | docker compose exec -T db psql -U app -d coach
```

- 日志：`docker compose logs -f --tail=200 api`；uvicorn 用 JSON 格式，带 `request_id`。
- 监控：最低配 `uptime-kuma` 或云监控 HTTP 探活 `/health`；有精力接 LangSmith 看 Agent 链路。

---

## 9. 总验收矩阵（手册 P0 → 里程碑 → 怎么验）

| 手册 P0 验收项 | 对应里程碑 | 验收方式 | 通过标准 |
|---|---|---|---|
| 学员增删改查、字段完整、手机号校验 | M3 | pytest + curl | 非法手机号 422；同名可建；状态可流转 |
| 课时按 60/90/120 正确累计 | M3 | 单测 | 完成一次加一次；取消不加；重复完成不重复加 |
| 课程增删改查 + 时间/通勤冲突校验 | M3 | 单测（6 类边界） | 冲突必拒且给出原因 |
| 状态机：待确认 ↔ 学生已确认 | M3/M7 | 集成测试 | 改已确认课回退并重发通知 |
| 可选学员 + 日期范围排课，满足全部硬约束 | M5 | 求解 + 独立 validator | 20 组随机输入全通过 |
| 总通勤最短、目标值可查看、方案可解释 | M5 | Demo 输出 | 打印总分钟数与每日路线 |
| 地图真实接入 + 缓存 | M4 | 调用 + 日志 | 二次调用命中缓存 |
| 多轮对话 + 工具调用 + 写操作确认 | M6 | 8 条剧本 | 确认前库不变 |
| 短信 Mock + 回执 + 状态回写 | M7 | 端到端 | 链接确认后状态变化 |
| 图片场景一跑通 | M8 | 3 张截图 | 地址提取并编码 |
| 代码可运行、README、种子数据 | M10 | 干净环境 | 15 分钟跑通 |

| P1 项 | 建议投入 | 备注 |
|---|---|---|
| 真实短信/ASR/TTS + 配置切换 | 有余力再做 | Provider 接口先留好，切换只改 env |
| 图片场景二（纸质建档） | 半天 | 多模态 LLM 直接可做 |
| 时间偏好（软约束） | 已包含在 M5 | 加分且不难 |
| 多教练扩展 | 只预留字段 | 真做会牵动全局查询 |
| 对话测试集 + 成功率统计 | 半天 | 面试很好讲，建议做 |
| Web + Docker + CI | M9/M11 已覆盖 | 直接算 P1 |

---

## 10. 风险清单（提前认领，别等爆炸）

| 风险 | 概率 | 影响 | 对策 |
|---|---|---|---|
| OR-Tools 在 3.14 装不上 | 高 | 阻塞 M5 | 项目锁 3.12；`uv python pin 3.12` |
| 高德配额/Key 类型错 | 中 | 阻塞 M4 | Day 0 申请并验证；缓存 + 批量；Mock 兜底 |
| CP-SAT 建模写不出时间传播 | 中 | 阻塞 M5 | 先做两阶段近似（先分天再排 TSP），跑通再上整体模型 |
| 无解时只有 `INFEASIBLE` 没原因 | 高 | Demo 尴尬 | 假设变量 + 冲突集；实在不行按学员逐个排除法给原因 |
| LangGraph 中断恢复踩坑 | 中 | 阻塞 M6 | 先写最小 `interrupt` demo，再接业务 |
| 时区错乱（UTC/本地混用） | 高 | 排课错位 | 全链路 `zoneinfo("Asia/Shanghai")`，DB 存 timestamptz |
| 公网裸奔被改数据 | 中 | 事故 | 上线前必须加认证；Caddy 也可加 basic_auth |
| 备案没下来 | 高 | 无法域名演示 | 先 IP:端口，或香港节点；Day 0 提交备案 |
| 服务器内存不够 OOM | 中 | 演示挂 | 2C4G 或加 swap；限制 uvicorn workers=2 |
| 演示环境断网 | 中 | 直播翻车 | 提前录屏；Mock 模式可离线跑全流程 |

---

## 11. 8 天日程（可直接当 TODO 用）

| Day | 上午 | 下午 | 晚上（30 min） | 结束标志 |
|---|---|---|---|---|
| 0（今天） | 账号/Key/服务器/备案 | 装 gh、pnpm，pin 3.12 | 跑通高德 + LLM hello world | §1.4 全勾 |
| 1 | M0 仓库 + CI | M1 设计文档 + 图 | 写 20 条对话用例 | CI 绿、design.md 成型 |
| 2 | M2 表 + 迁移 | M2 seed + 查询 | 补索引 | 空库一键建表 |
| 3 | M3 学员服务 | M3 课程 + 冲突校验 | 单测补齐 | 冲突用例全绿 |
| 4 | M4 地图 + 缓存 | M5 模型初版 | 跑通小规模求解 | 6 人 7 天出解 |
| 5 | M5 校验器 + 无解诊断 | M6 LangGraph 骨架 | 接 3 个工具 | 能建档、能查课 |
| 6 | M6 确认中断 + 多 Agent | M7 通知闭环 | 端到端联调 | 排课→确认→回写通 |
| 7 | M8 图片 + 语音 | M9 前端三页 | Demo 录屏 | 5 分钟全流程 |
| 8 | M10 README + 测试 | M11 容器 + 部署 | 上线验收 | 公网 HTTPS 可访问 |

---

## 12. 今天就能开始（2 小时清单）

- [ ] 注册/登录 GitHub，开 2FA
- [ ] 高德开放平台实名 → 建「Web 服务」Key → 用 §1.4 的 curl 验证
- [ ] 阿里云百炼开通 → 拿 Key → 跑通一次 function calling
- [ ] 买服务器（2C4G，Ubuntu 24.04）→ SSH 登录 → `docker --version`
- [ ] 域名下单 + 提交备案（如走大陆）
- [ ] `winget install GitHub.cli`、`corepack enable pnpm`
- [ ] `git init` + 建目录骨架 + 首次 commit + 推 GitHub
- [ ] 把本文件放进仓库 `docs/`，作为项目的第一份文档

---

**下一步（需要你拍板）：** 确认「部署在哪（大陆/香港/已有服务器）」「LLM 用哪家」「前端是否 P0 就做」，我就可以把 M2–M6 拆成任务级 TDD 计划（每个任务：改哪个文件、先写哪个失败测试、命令、期望输出、commit message），并按计划开始搭代码。
