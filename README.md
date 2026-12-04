# 陪练教练智能助手

教练用自然语言（文字 / 语音 / 图片）完成「建档 → 排课 → 通知 → 确认 → 改课」的业务闭环。排课以 **总通勤时间最短** 为目标，用 OR-Tools CP-SAT 求解，地图走高德真实接口并缓存。

> 当前状态：**P0 业务闭环已完成**（建档 / 排课 / 通知 / 确认 / 改课 / 日历 / 对话助手）；部署、指标看板与多资源建模在 P1。

## 产品资料

- [产品功能介绍（Markdown）](docs/PRODUCT-INTRO.md)
- [产品功能介绍（Word）](docs/陪练教练智能助手-产品功能介绍.docx)
- [项目体检报告（2026-12-04）](docs/HEALTH-CHECK-2026-12-04.md)

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12 · uv · FastAPI · SQLAlchemy 2.0 · Alembic |
| 数据库 | PostgreSQL 17（Docker） |
| Agent | LangGraph（状态图 + 断点恢复 + 人机确认） |
| 排课 | OR-Tools CP-SAT |
| 外部服务 | 高德地图 · DeepSeek（文本）· 硅基流动（ASR/TTS）· 阿里云号码认证（验证码） |
| 前端 | Vue 3 · Vite · JavaScript · Element Plus |
| 部署 | Docker Compose · Caddy · GitHub Actions |

## 技术方案

整体是「单体 FastAPI + 分层 + 可替换 Provider」：排课这种重计算放在独立求解器里，对话这种重交互放在 LangGraph 里，两者都通过 service 层复用同一套业务规则；数据库是唯一事实来源。

### 1. 总体架构

```mermaid
flowchart TB
  UI["Vue 3 SPA<br/>对话 / 学员 / 排课 / 日历"]
  EDGE["Caddy / Vite 代理<br/>同源 /api"]
  API["FastAPI Routers<br/>鉴权 · 校验 · 错误映射"]
  SVC["Services<br/>业务规则 · 事务 · 状态机"]
  REPO["Repositories<br/>SQLAlchemy"]
  DB[("PostgreSQL 17")]
  AGENT["LangGraph Agent<br/>Supervisor · 专家 · 审批"]
  SOLVER["CP-SAT 排课<br/>建模 · 求解 · 独立校验"]

  subgraph EXT["外部能力（Provider 可切 Mock）"]
    MAP["高德地图<br/>geocode · travel · route"]
    SMS["阿里云 PNVS<br/>验证码"]
    SPEECH["硅基流动<br/>ASR / TTS"]
    LLM["DeepSeek<br/>对话模型"]
    VISION["qwen-vl<br/>图片 / PDF"]
  end

  UI -->|HTTPS| EDGE
  EDGE -->|/api| API
  API --> SVC
  SVC --> REPO
  REPO --> DB
  API --> AGENT
  AGENT --> SVC
  API --> SOLVER
  SOLVER --> MAP
  SVC --> MAP
  SVC --> SMS
  API --> SPEECH
  API --> VISION
  AGENT --> LLM
```

分层原则：**路由只做 HTTP 适配，业务规则在 service，SQL 在 repository，外部能力在 provider**。这样同一套规则可以同时被 API、Agent 工具、CLI 脚本复用。

### 2. 排课链路

```mermaid
sequenceDiagram
  autonumber
  actor C as 教练
  participant API as FastAPI
  participant DB as PostgreSQL
  participant S as CP-SAT
  participant V as 独立校验器

  C->>API: POST /api/schedules/solve
  API->>DB: 读取教练 / 学员 / 周期内已有课程
  API->>S: 建模并求解
  S-->>API: 课表 + 总通勤 + 目标值
  API->>V: 用结果重算 H1–H8
  V-->>API: violations
  API->>DB: 写 schedules（solved / failed）
  API-->>C: 方案，或可读的无解原因

  C->>API: POST /api/schedules/{id}/confirm
  API->>DB: 行锁 + 生成 lessons / notifications
  API-->>C: 待发通知
  C->>API: 逐人 / 批量发送
  API-->>C: 发送结果
```

关键点：

- 求解阶段**只写 `schedules`**，不生成课程；教练确认后才落 `lessons` 和通知。
- 周期内已有课程作为「不可移动占用」参与建模，二次排课不会排出与日历冲突的方案。
- 求解器输出必须再过一遍独立校验器；有 `violations` 的方案直接置 `failed`，不能确认。
- 确认用 `SELECT ... FOR UPDATE` 行锁，课程/通知先提交、短信后发，避免「短信已发、事务回滚」。
- 无解不是 500：返回 200 + `status=infeasible` + 每条原因（谁、卡在哪个约束）。

### 3. Agent 链路

```mermaid
flowchart LR
  U["教练消息<br/>文字 / 语音转写"] --> SUP["Supervisor<br/>路由"]
  SUP -->|student / lesson / schedule| EXP["领域专家<br/>绑定工具子集"]
  SUP -->|chitchat| CHAT["闲聊回复"]
  EXP -->|tool_calls| AP{"approval"}
  AP -->|只读| TOOLS["ToolNode"]
  AP -->|写操作| ASK["interrupt<br/>确认卡片"]
  ASK -->|yes| TOOLS
  ASK -->|no| END["结束，不改数据"]
  TOOLS --> EXP
```

- 写操作审批是**图结构**保证的：只有 `approval` 能连到 `tools`，提示词无法绕过。
- `no_repeat` 节点拦截「同名同参数重复调用」和「同一工具连续三轮」，避免模型原地打转；同一条消息里查多个日期属于合法批量调用。
- `AGENT_CHECKPOINTER=postgres` 时确认状态可跨重启恢复；内存模式重启后用 `chat_messages` 最近 20 条重建上下文。
- 语音只是输入通道：ASR 转成文字后走与打字完全相同的对话/审批链路。

### 4. 关键技术决策

| 问题 | 方案 | 原因 |
|---|---|---|
| 多约束排课 | OR-Tools CP-SAT + 独立校验器 | 硬约束多，需要最优/可行解，还要能解释无解 |
| 通勤时间 | 高德真实驾车时间 + 10 分钟缓冲，两级缓存 | 跨区误差大，缓存控制配额与延迟 |
| 二次排课 | 已有课程作为固定占用，含前后通勤 | 避免方案看着可行、确认时 409 |
| 软偏好 | 目标函数惩罚项，先投影到工作窗 | 偏好不该制造无解 |
| 写操作安全 | 图结构审批 + 确认卡 | 靠提示词要求“先确认”不可靠 |
| 会话恢复 | checkpointer + 消息表回放 | 进程重启后还能接着聊、接着确认 |
| 多教练隔离 | 业务表直接带 `coach_id`，子表通过父表归属；token 带教练身份 | 查询默认按教练过滤，越权返回 404 |
| 外部依赖 | Provider 协议 + Mock + 自动降级 | 无 Key 也能跑通全流程、测试不烧配额 |
| 确认凭证 | 签名 token（7 天）+ 短信验证码 | 防伪造；学员本人确认 |
| 可观测性 | 请求号 + 结构化日志 + LangSmith trace | 前端报错能定位到一条日志/一条 trace |

### 5. 部署形态

**开发环境（当前）**：PostgreSQL 跑在 Docker（宿主 `5433`），FastAPI 跑在本机 `8000`，Vite 跑在 `5173` 并把 `/api` 代理到后端。

```mermaid
flowchart LR
  B["浏览器"] --> V["Vite :5173"]
  V -->|/api 代理| A["FastAPI :8000"]
  A --> P[("PostgreSQL :5433")]
```

**生产目标（P1，尚未落地）**：Caddy 暴露 `:8080`，静态前端与 `/api` 同源；api 容器 entrypoint 先跑 `alembic upgrade head`；数据库单独容器 + volume；密钥走环境变量。

```mermaid
flowchart LR
  B["浏览器"] --> C["Caddy :8080"]
  C --> W["前端静态文件"]
  C -->|/api| A["FastAPI 容器"]
  A --> P[("PostgreSQL 容器")]
  A --> X["外部 Provider"]
```

> 生产 compose、Dockerfile、`.env.prod` 还在 P1 清单里，仓库目前只有开发用 compose 与 Caddyfile。

## 数据模型（ER 图）

> 所有表都有 `created_at` / `updated_at`（`TimestampMixin`），图中省略；JSONB 字段在下方单独说明。
> 图用 Mermaid 编写，GitHub / VS Code Markdown Preview 可直接渲染；不支持时看下方的文字说明。

```mermaid
erDiagram
  COACHES ||--o{ STUDENTS : 拥有
  COACHES ||--o{ LESSONS : 授课
  COACHES ||--o{ SCHEDULES : 创建
  COACHES ||--o{ CONVERSATIONS : 对话
  COACHES ||--o{ AUDIT_LOGS : 写入
  STUDENTS |o--o{ LESSONS : 上课
  SCHEDULES |o--o{ LESSONS : 生成
  LESSONS ||--o{ NOTIFICATIONS : 通知
  CONVERSATIONS ||--o{ CHAT_MESSAGES : 包含

  COACHES {
    bigint id PK
    string name
    string phone
    string password_hash
    string depot_address
    string depot_city
    double depot_lng
    double depot_lat
    int daily_max_minutes
    time work_start
    time work_end
    int work_minutes
    string time_preference
  }

  STUDENTS {
    bigint id PK
    bigint coach_id FK
    string name
    string phone
    string address
    string city
    double lng
    double lat
    string status
    int purchased_minutes
    int driving_minutes
    int work_minutes
    int preferred_duration
    jsonb preferred_weekdays
    jsonb availability
    string time_preference_hard
    string time_preference_soft
    string note
  }

  LESSONS {
    bigint id PK
    bigint coach_id FK
    bigint student_id FK
    bigint schedule_id FK
    string type
    date date
    timestamptz start_at
    timestamptz end_at
    int duration_minutes
    string address
    double lng
    double lat
    string status
    string source
    timestamptz completed_at
  }

  SCHEDULES {
    bigint id PK
    bigint coach_id FK
    date start_date
    date end_date
    jsonb student_ids
    jsonb config
    string status
    int objective_value
    int total_travel_minutes
    jsonb result
  }

  NOTIFICATIONS {
    bigint id PK
    bigint lesson_id FK
    string channel
    string template
    string content
    string phone
    jsonb payload
    string status
    int retry_count
    string provider_msg_id
    string confirm_token UK
    timestamptz sent_at
    timestamptz confirmed_at
  }

  CONVERSATIONS {
    bigint id PK
    bigint coach_id FK
    string thread_id UK
    string title
    timestamptz last_message_at
    int message_count
  }

  CHAT_MESSAGES {
    bigint id PK
    bigint conversation_id FK
    string role
    string content
    jsonb tool_calls
  }

  AUDIT_LOGS {
    bigint id PK
    bigint coach_id FK
    string action
    string entity
    bigint entity_id
    jsonb before
    jsonb after
  }

  MAP_CACHE {
    int id PK
    string kind
    string cache_key UK
    jsonb payload
    timestamptz expires_at
  }
```

### 关系与删除规则

- **教练 1:N** 学员、课程、排课任务、对话、审计日志；删除教练会级联删除其名下数据。
- **学员 1:N** 课程；`lessons.student_id` 可空，个人事务（`type=event`）不绑定学员。
- **排课任务 1:N** 课程；`lessons.schedule_id` 可空，手工建课没有排课任务；删除任务时课程保留（`SET NULL`）。
- **课程 1:N** 通知。一节课初发、改课、取消都会各留一条，旧通知不覆盖；`confirm_token` 唯一，重发后旧链接不失效但状态可追。
- **对话 1:N** 消息；删除对话级联删除消息。`thread_id` 唯一，对应 LangGraph 的检查点。
- **`map_cache` 独立**：没有外键，是带过期时间的通用缓存（`geocode / travel / matrix / route`）。
- **`audit_logs`**：按 `coach_id + created_at`、`entity + entity_id` 建索引，存变更前后整行快照。

### 状态机

| 实体 | 状态流转 |
|---|---|
| 学员 | `active ↔ paused`；`active/paused → graduated/deleted`；`deleted → active` |
| 课程 | `pending → confirmed → completed`；`pending/confirmed → cancelled`；`cancelled → pending`（撤销删除） |
| 排课任务 | `draft → solved → applied`；`solved → failed`（无解或校验不通过） |
| 通知 | `pending → sent → delivered/confirmed`；`pending/sent → failed` |

### JSONB 字段

| 表.字段 | 内容 |
|---|---|
| `students.preferred_weekdays` | `[1,3,5]`，ISO 周几；空表示不限 |
| `students.availability` | `allowed_days` / `allowed_window` / `preferred_window` |
| `schedules.student_ids` | 本次参与排课的学员 id 列表 |
| `schedules.config` | 频次、时长、seed、是否返程等求解参数 |
| `schedules.result` | 完整课表、无解原因、violations，便于回放与审计 |
| `notifications.payload` | 通道附加信息，验证码通道存 `{verify: true, out_id}` |
| `chat_messages.tool_calls` | 该轮调用的工具名与参数摘要 |
| `audit_logs.before/after` | 变更前后的整行快照 |

### 关键索引与约束

- `students (coach_id, phone)` 唯一：同一教练下手机号不重复；`students (coach_id, status)` 支撑列表。
- `lessons (coach_id, date, start_at)`：冲突校验按「同教练 + 同一天」取相邻课。
- `lessons.schedule_id` / `lessons.student_id`：按排课任务、按学员回查。
- `notifications.lesson_id` / `notifications.status`：按课程取通知、按状态扫描待发。
- `conversations.thread_id` 唯一；`(coach_id, last_message_at)` 支撑历史列表。
- `chat_messages (conversation_id, id)`：按会话顺序取消息。
- `map_cache.cache_key` 唯一；`kind` 索引。
- 相关表用 `CHECK` 约束把状态、时长、课型限定在枚举内，避免脏字符串进库。

## 目录

```text
backend/    FastAPI 应用、求解器、Agent
frontend/   Vue 3 单页应用
deploy/     Compose 与 Caddy 配置
docs/       计划、清单、结构说明、设计文档
```

## 其他人如何克隆并运行

可以。仓库不包含任何密钥，别人 clone 后用自己的 Key 就能跑；没有 Key 也能用 Mock 跑通大部分流程。两种方式按需选：

### 方式 A：Docker 一键运行（不需要装 Python/Node）

前置：Docker Desktop（Windows/Mac）或 Docker Engine + Compose（Linux）。

```bash
git clone https://github.com/shishixueshixue-a11y/Coach-Agent.git
cd Coach-Agent

cp .env.prod.example .env.prod
```

本地体验的最小配置（`nano .env.prod`）：

```ini
APP_ENV=dev
ALLOW_ANONYMOUS_COACH=false
POSTGRES_PASSWORD=coachlocal
DATABASE_URL=postgresql+psycopg://app:coachlocal@db:5432/coach
PUBLIC_BASE_URL=http://localhost:8080
FRONTEND_ORIGIN=http://localhost:8080
JWT_SECRET=把 openssl rand -hex 32 的输出贴这里

# 没有高德 Key 就先用 Mock；有 Key 再改 amap
MAP_PROVIDER=mock
AMAP_KEY=
VITE_AMAP_JS_KEY=
VITE_AMAP_JS_SECURITY_CODE=

LLM_API_KEY=你的 DeepSeek Key
SMS_PROVIDER=mock
AGENT_CHECKPOINTER=postgres
```

启动：

```bash
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml up -d --build
```

首次构建会下载后端依赖和前端包，约 5–15 分钟。起来后灌演示数据（**会清空当前库**）：

```bash
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml \
  run --rm -e APP_ENV=dev -e MAP_PROVIDER=mock api python -m scripts.seed
```

打开 `http://localhost:8080`，用 `13900000001 / coach123` 登录。

> 8080 被占用时，把 `deploy/docker-compose.prod.yml` 的 `"8080:8080"` 改成 `"8081:8080"`，同时把 `.env.prod` 的两个 URL 改成 `http://localhost:8081`。
>
> 国内网络构建慢时，在 `.env.prod` 里取消 `PIP_INDEX_URL` / `NPM_REGISTRY` 注释；Linux 服务器还可以叠加 `deploy/docker-compose.hostnet.yml` 使用宿主机网络。

### 方式 B：本地开发（改代码推荐）

```bash
git clone https://github.com/shishixueshixue-a11y/Coach-Agent.git
cd Coach-Agent
cp .env.example .env
```

编辑 `.env`：

- 没有高德 Key：`MAP_PROVIDER=mock`
- 没有短信：`SMS_PROVIDER=mock`
- 只填 `LLM_API_KEY` 也能跑通对话

然后按下面的「快速开始」起数据库、后端和前端。

### Key 怎么准备

| Key | 用途 | 没有时 |
|---|---|---|
| `JWT_SECRET` | 登录和确认链接签名 | 必须自己生成，`openssl rand -hex 32` |
| `POSTGRES_PASSWORD` | 数据库密码 | 自己设，和 `DATABASE_URL` 保持一致 |
| `AMAP_KEY` | 后端地址解析 / 通勤时间 | 用 `MAP_PROVIDER=mock` 估算，能跑但坐标不真实 |
| `VITE_AMAP_JS_KEY` + `VITE_AMAP_JS_SECURITY_CODE` | 前端可拖拽地图 | 自动回退静态图 |
| `LLM_API_KEY` | 对话 Agent | 页面能开，但对话会报模型错误 |
| `SMS_PROVIDER=pnvs` + 阿里云 Key/签名/模板 | 真实学员验证码 | 用 `mock`，验证码显示在注册页提示里 |
| `SILICONFLOW_API_KEY` | 语音识别 / 朗读 | ASR 走 Mock，TTS 走浏览器朗读 |
| `VISION_PROVIDER=qwen` + Key | 图片/PDF 识别 | 默认 Mock，返回固定示例 |

申请入口：高德开放平台（Web 服务 Key 和 JS API Key 是两种，别混用）、DeepSeek 开放平台、阿里云号码认证服务、硅基流动控制台。

### 常见问题

- **登录提示手机号或密码不正确**：`APP_ENV=prod` 时 `.env` 的演示账号后门是关闭的；灌种子数据后演示账号已写入密码哈希，可以直接登录。空库则先在注册页注册。
- **为什么不灌种子数据就没有账号**：系统默认不预置数据，注册需要短信验证码；本地用 `SMS_PROVIDER=mock` 时验证码会显示在页面提示里。
- **地图是空白/直线**：检查 `AMAP_KEY`、`VITE_AMAP_JS_KEY`；改了 VITE 变量要重新构建 web 镜像，Vite 是构建时注入。
- **麦克风按钮不可用**：浏览器只在 HTTPS 或 `localhost` 下允许麦克风；用 IP 访问时改用「上传录音」。
- **短信真的发出去了**：`SMS_PROVIDER=pnvs` 会真实调用阿里云并计费；演示阶段建议 `mock`。
- **Windows 下 npm run dev 报 esbuild EPERM**：用 `node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173` 直接起。

> 不要把 `.env` / `.env.prod` 提交到 Git；如果 Fork 后要公开仓库，先确认里面没有自己的 Key。

## 快速开始

前置：Git、uv、Node 20+、Docker Desktop。

```powershell
# 1) 配置环境变量
Copy-Item .env.example .env

# 2) 起数据库
docker compose -f deploy/docker-compose.dev.yml up -d db

# 3) 后端
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000
# 打开 http://127.0.0.1:8000/docs，或访问 http://127.0.0.1:8000/api/health

# 4) 前端（新终端）
cd frontend
pnpm install
pnpm dev
# 没有 pnpm 就用：npm install && npm run dev
# 打开 http://localhost:5173
```

## 部署（腾讯云 Ubuntu 2C2G）

仓库已经带了生产部署件，不需要在服务器上装 Python/Node：

| 文件 | 作用 |
|---|---|
| `deploy/backend.Dockerfile` | Python 3.12 + pip + ffmpeg，启动前自动跑 Alembic |
| `deploy/frontend.Dockerfile` | Node 构建前端 → Caddy 托管静态文件 |
| `deploy/docker-compose.prod.yml` | db / api / web 三个服务 |
| `deploy/entrypoint.sh` | 等数据库 → 迁移 → 启动 uvicorn |
| `deploy/Caddyfile` | 同源反代 `/api`、`/confirm`，托管 SPA |
| `.env.prod.example` | 生产环境变量模板 |

### 1. 服务器准备（Ubuntu 22.04/24.04）

```bash
sudo apt update && sudo apt upgrade -y

# Docker + compose 插件
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker
docker compose version

# 2C2G 建议加 2G swap，避免构建前端/求解时 OOM
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
free -h

# 确认服务器能拉 GitHub
ssh -T git@github.com
git clone git@github.com:shishixueshixue-a11y/Coach-Agent.git
cd Coach-Agent
```

### 2. 配置 `.env.prod`

```bash
cp .env.prod.example .env.prod
openssl rand -hex 32          # 生成 JWT_SECRET
nano .env.prod
chmod 600 .env.prod
```

必须改的项：

- `POSTGRES_PASSWORD` 和 `DATABASE_URL` 里的密码保持一致；
- `JWT_SECRET` 填上面生成的 64 位串（`APP_ENV=prod` 时默认值会拒绝启动）；
- `PUBLIC_BASE_URL`、`FRONTEND_ORIGIN` 改成 `http://服务器IP:8080`；
- `AMAP_KEY`、`LLM_API_KEY`；要真实短信再加阿里云 PNVS 的 Key/签名/模板；
- `SMS_PROVIDER=mock` 时验证码会显示在注册页的提示里，适合先跑通；正式用改 `pnvs`。

### 3. 启动

```bash
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml up -d --build
```

首次构建在 2C2G 上大约 10–20 分钟（后端要装 OR-Tools + ffmpeg，前端要跑 Vite build）。如果 npm/PyPI 下载慢，在 `.env.prod` 里取消这两行的注释再构建：

```bash
PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple
NPM_REGISTRY=https://registry.npmmirror.com
```

```bash
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml ps
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml logs -f api
curl http://127.0.0.1:8080/api/health
```

`/api/health` 返回 `{"status":"ok","db":"ok"}` 即成功。

### 4. 腾讯云安全组

入站放行：

- `22`（SSH）
- `8080`（应用；如果后面换 80/443 再改）

**不要**放行 `5432` / `8000`，数据库和 API 只走 Docker 内网。

浏览器打开 `http://服务器IP:8080`。空库可以直接注册教练；想先看演示数据可执行（**会清空现有数据**）：

```bash
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml \
  run --rm -e APP_ENV=dev api python -m scripts.seed
```

### 5. 更新版本

```bash
cd Coach-Agent
git pull --ff-only
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml up -d --build
```

`entrypoint.sh` 会自动 `alembic upgrade head`，不需要手动迁移。

### 6. HTTPS / 域名

- 有域名并解析到服务器后，把 `deploy/Caddyfile` 的 `:8080` 改成 `你的域名`，安全组放行 `80/443`，`PUBLIC_BASE_URL` / `FRONTEND_ORIGIN` 改成 `https://域名`，Caddy 会自动申请证书；
- 腾讯云大陆服务器的域名走 80/443 需要 ICP 备案；没备案先用 `IP:8080` 演示；
- 浏览器麦克风只在 HTTPS 或 localhost 可用，IP + HTTP 下请用「上传录音」入口。

### 7. 数据备份

```bash
docker compose --env-file .env.prod -f deploy/docker-compose.prod.yml \
  exec -T db pg_dump -U app coach > coach-$(date +%F).sql
```

建议把备份放到对象存储或另一台机器；`pgdata` 是 Docker volume，删容器不会丢，但删 volume 会丢。

## 地图服务与缓存

排课的通勤时间来自地图服务。默认 `MAP_PROVIDER=amap`（需要 `AMAP_KEY`）；没有 Key 或纯离线演示时可切 `mock`，用直线距离估算，不消耗任何配额。

```powershell
# 1) 切到高德真实接口：.env 里填 AMAP_KEY（必须是「Web 服务」类型的 Key）+ MAP_PROVIDER=amap
# 2) 用真实坐标覆盖种子数据里的估算坐标
cd backend
.\.venv\Scripts\python.exe -m scripts.backfill_coords --dry-run   # 先看新旧坐标差多少
.\.venv\Scripts\python.exe -m scripts.backfill_coords --clear-cache

# 3) 预热通勤矩阵（6 学员 + 出发地 = 21 对，首次 21 次调用；第二次全命中缓存，<1 秒）
.\.venv\Scripts\python.exe -m scripts.warm_matrix

# 4) 日常维护
.\.venv\Scripts\python.exe -m scripts.clear_map_cache --all
```

- **地图不可用时**：接口返回 `503 MAP_SERVICE_UNAVAILABLE` 并带 `infocode`（10003 配额、10009 Key 类型不对、20003 地址解析不出）。
- **路线是真实驾车路径**：静态图带 `mode=route`（后端逐段规划 + 抽稀后渲染），交互地图走 `POST /api/map/route` 拿折线；折线按 `kind='route'` 缓存，同一对起终点只花一次配额。
- 免费额度按日 5000 次计，本项目一次完整预热约 28 次调用，足够反复演示。
- 地址要写全（"通州区**新华西街58号**万达广场"），只写到商圈名可能被解析到同名的另一个区。

## 智能排课

给定学员与日期范围，用 OR-Tools CP-SAT 排出"总驾车通勤最短"的课表。

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.demo_solve                 # 6 学员 / 下周一~周日
.\.venv\Scripts\python.exe -m scripts.demo_solve --students 3 --days 5
.\.venv\Scripts\python.exe -m scripts.demo_solve --fuzz 20       # 随机 20 组，全部过校验器
```

- 输出：每天的课程顺序与时段、当天通勤、目标值、求解耗时；随后打印**独立校验器**结果（重算 H1–H8，不复用建模代码）。
- 无解时逐个移除学员定位冲突源，输出"去掉某人后可解，说明它的时间窗与其他人冲突"。
- 求解结果只写 `schedules` 表，**不直接生成课程**——教练确认后才落 `lessons`，避免驳回留下脏数据。
- 接口：`POST /api/schedules/solve`（无解返回 200 + `status=infeasible` + 原因，参数错才是 422）。

## 对话 Agent（LangGraph）

教练说人话，Agent 调用业务工具完成建档 / 查档 / 建课 / 改课 / 排课。**所有写操作先弹确认卡片**，确认后才执行。

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.demo_agent                    # 交互式多轮对话
.\.venv\Scripts\python.exe -m scripts.demo_agent -m "我明天有几节课？"   # 单轮
.\.venv\Scripts\python.exe -m scripts.demo_agent --thread demo-1     # 续上一个会话
```

- 结构：`supervisor` 路由 → 学员/课程/排课 三个专家 → `approval`（写操作 `interrupt()` 等你确认）→ 工具执行。
- 确认是**图结构**保证的：只有 approval 能连到 tools，提示词骗不过去。
- **历史对话**：每轮都落 `conversations` / `chat_messages`，页面右上「历史」可回看与续聊；进程重启后靠最近 20 条消息重建上下文。
- 接口：`POST /api/chat`、`POST /api/chat/resume`、`GET /api/conversations`、`GET /api/conversations/{id}`。

## 通知与确认闭环

排课方案经教练确认后，生成课程并逐节发送通知。通道由 `SMS_PROVIDER` 决定：

- `mock`：只打印到控制台并写 `notifications` 表，0 成本，适合本地演示；
- `pnvs`：阿里云号码认证，真实下发 6 位验证码，学员在确认页输入验证码完成确认。

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.demo_notify --reset    # 排课 → 确认 → 发通知 → 模拟回执
```

- 短信里的链接形如 `http://127.0.0.1:8000/confirm/<token>`，签名、7 天有效。
- 不点链接也能验：`POST /api/notifications/mock-receipt {"lesson_id": <id>}`。
- 图片入口：`POST /api/vision/extract-address`（上传地址截图 → 地址 + 经纬度）；语音入口：`POST /api/asr/transcribe`。
- 发送失败会重试（1s/5s/30s），状态与 `retry_count` 都落库。
- 日历里也可手动代确认：点「待确认」徽标 → 弹窗确认/取消，适合学员电话/微信口头确认。

## 语音输入与朗读

教练可以直接说话：录音（或上传录音文件）→ 转写 → 走**与文字完全相同**的对话链路；助手的回复点右下角小喇叭即可朗读。

```powershell
# 1) .env 填 SILICONFLOW_API_KEY（硅基流动，一个 Key 同时管 ASR + TTS）
# 2) 一条命令验证 TTS → ASR 回环
cd backend
.\.venv\Scripts\python.exe -m scripts.smoke_speech
.\.venv\Scripts\python.exe -m scripts.smoke_speech --text "把王芳改到周四下午三点" --save out.mp3
```

- 转写：`POST /api/asr/transcribe`（webm/m4a/mp3/wav，≤10MB）→ `{"text","provider"}`；webm/opus 会先用 ffmpeg 转 mp3。
- 朗读：`GET /api/tts/status` 决定走服务端还是浏览器；`POST /api/tts/speak` 直接返回 mp3 字节。
- `ASR_PROVIDER=auto` / `TTS_PROVIDER=auto` 的语义：**有 Key 走真实通道，没 Key 自动降级**（ASR→Mock，TTS→浏览器朗读）。
- 浏览器麦克风只在 HTTPS 或 localhost 可用；用 IP 直连访问时点「上传录音」，手机会调起系统录音机。
- 已知现象：英文缩写会掉字母（`望京SOHO` → `望京oho`），排课尽量说中文地名。

## 前端

```powershell
cd frontend
npm install
npm run dev        # http://localhost:5173
```

> 没有 pnpm 就用 npm；`npm install` 需要能 spawn 子进程（esbuild），在部分受限环境里要先解除限制。
> 若 `npm run dev` 报 esbuild `spawn EPERM`，可用 `node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173` 直接起。

页面：`/login` 登录 · `/chat` 对话 · `/students` 学员 · `/schedule` 排课 · `/calendar` 日历 · `/me` 个人中心。
演示账号：**13900000001 / coach123**（右上角头像进入个人中心可退出登录）。
学员确认页由后端渲染：`http://127.0.0.1:8000/confirm/<token>`。

## 验收

完整的"点一遍"清单见 [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)：教练视角 4 个页面 + 学员视角确认页 + 边界场景与预期结果。

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q              # 179 passed
.\.venv\Scripts\python.exe -m scripts.verify_p0      # P0 核验 18 项
```

## 文档

- [开工清单（照着做）](docs/CHECKLIST.md)
- [P1 开发文档：要准备的账号 / Key / 服务器 + 6 项要求怎么落地](docs/P1-DEV-PLAN.md)
- [目录骨架与每个文件的职责](docs/PROJECT_STRUCTURE.md)
- [实施计划（技术选型 / Git / 部署 / 验收）](docs/superpowers/plans/2026-11-30-coach-agent-project-plan.md)
