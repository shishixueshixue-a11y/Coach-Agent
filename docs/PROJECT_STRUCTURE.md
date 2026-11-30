# 目录骨架说明：每个文件为什么这样设计

> 这份文档回答三个问题：**这个文件夹管什么？这个文件为什么存在？我要加功能时该放哪？**
> 配合 [开工清单](CHECKLIST.md) 和 [实施计划](superpowers/plans/2026-11-30-coach-agent-project-plan.md) 一起看。

---

## 一、先记住 5 条规则

1. **按职责分层，不按技术分层。** 不是"所有 SQL 放一个文件"，而是"学员的业务规则都在 `services/student_service.py`"。改一个需求，尽量只动一个文件夹。
2. **一个文件只做一件事。** `lesson_service.py` 负责课程规则，`lessons.py` 只负责 HTTP 参数和返回码；两者混在一起，测试就没法只测规则。
3. **依赖只能单向。** `api → agent → services → repositories → models`，`providers` 只被 `services` 调用。反向 import 会让代码变成一团线。
4. **外部服务必须能换。** 高德、短信、大模型都定义 `Protocol` 接口 + Mock 实现。这样 CI 不花钱、Demo 不怕断网、换供应商不改业务代码。
5. **测试跟着业务走。** 一个业务规则一个测试文件，名字和被测文件对应，出 bug 时能一秒定位。

---

## 二、全树（✅ = 骨架里已有，⏳ = 对应里程碑创建）

```text
JLAGENT/
├─ README.md                        ✅ 项目门面：是什么、怎么跑、文档入口
├─ .env.example                     ✅ 环境变量清单（只有 key，没有值）
├─ .env                             ⛔ 本地私有，永不提交
├─ .gitignore / .gitattributes      ✅ 忽略产物、统一换行
├─ .pre-commit-config.yaml          ✅ 提交前自动检查 + 密钥扫描
├─ .github/workflows/ci.yml         ✅ push/PR 自动跑 lint + test + build
│
├─ backend/
│  ├─ pyproject.toml                ✅ 依赖与工具配置（uv 的唯一入口）
│  ├─ .python-version               ✅ 锁 3.12
│  ├─ uv.lock                       ⏳ uv sync 后生成，必须提交
│  ├─ alembic.ini                   ⏳ M2 由 `alembic init` 生成
│  ├─ alembic/versions/             ⏳ 每次改表结构新增一个迁移脚本
│  ├─ app/
│  │  ├─ main.py                    ✅ 只做装配：中间件、路由、异常处理器
│  │  ├─ config.py                  ✅ 所有环境变量在这里读一次
│  │  ├─ db/{base,session}.py       ✅ ORM 基类、引擎、会话依赖
│  │  ├─ models/                    ⏳ 7 张表的 ORM 定义
│  │  ├─ schemas/                   ⏳ 请求/响应模型（对外契约）
│  │  ├─ repositories/              ⏳ 纯 SQL 读写
│  │  ├─ services/                  ⏳ 业务规则（冲突校验、状态机、累计、通知）
│  │  ├─ providers/                 ⏳ 外部服务适配（map/sms/llm/vision）
│  │  ├─ scheduling/                ⏳ CP-SAT 建模 / 求解 / 独立校验
│  │  ├─ agent/                     ⏳ LangGraph 图、节点、工具、提示词
│  │  └─ api/
│  │     ├─ deps.py                 ✅ 依赖出口（以后加鉴权只改这里）
│  │     └─ routes/                 ✅ health；⏳ 其余路由
│  ├─ tests/
│  │  ├─ test_health.py             ✅ 第一个测试
│  │  ├─ unit/                      ⏳ 业务规则测试（不连库、不联网）
│  │  ├─ integration/               ⏳ 路由 + 真数据库
│  │  └─ fixtures/                  ⏳ 测试数据（JSON / 图片样例）
│  └─ scripts/
│     ├─ seed.py                    ⏳ 一键造 6 名学员 + 教练
│     └─ demo.py                    ⏳ 端到端演示脚本
│
├─ frontend/
│  ├─ package.json                  ✅ 依赖与脚本
│  ├─ vite.config.js                ✅ 开发服务器 + /api 代理
│  ├─ index.html                    ✅ 唯一 HTML 入口
│  └─ src/
│     ├─ main.js                    ✅ 挂载 Vue + Element Plus + 路由
│     ├─ App.vue                    ✅ 导航 + <router-view>
│     ├─ router/index.js            ✅ 5 个页面的路由表
│     ├─ api/client.js              ✅ axios 实例 + token + 错误处理
│     ├─ pages/                     ✅ 5 个页面骨架
│     ├─ components/                ⏳ 消息气泡、确认卡片、课表行
│     └─ styles/main.css            ✅ 全局样式
│
├─ deploy/
│  ├─ docker-compose.dev.yml        ✅ 本地只起 PostgreSQL
│  ├─ Caddyfile                     ✅ 未备案方案：:8080 + 静态 + 反代
│  ├─ docker-compose.yml            ⏳ M11 生产拓扑（db + api + caddy）
│  ├─ Dockerfile.api                ⏳ M11
│  └─ Dockerfile.web                ⏳ M11
│
└─ docs/
   ├─ CHECKLIST.md                  ✅ 按天照着做的清单
   ├─ PROJECT_STRUCTURE.md          ✅ 本文件
   ├─ design.md                     ⏳ M1：设计说明（提交物）
   └─ superpowers/plans/...         ✅ 总计划
```

---

## 三、根目录：为什么是这几个文件

| 文件 | 职责 | 为什么这样设计 |
|---|---|---|
| `README.md` | 门面 + 快速开始 | 面试官/同学第一眼看这里；"15 分钟能跑通"是验收项，所以命令必须是复制即用的 |
| `.env.example` | 变量清单 | 新人 clone 后 `Copy-Item .env.example .env` 就能跑；**真值永远不进仓库** |
| `.gitignore` | 挡产物与密钥 | 最贵的错误是提交了 `.env`；其次是提交 `node_modules` 把仓库撑爆 |
| `.gitattributes` | 统一换行 | Windows 开发 + Linux 部署，不统一会出现"整个文件都改了"的假 diff |
| `.pre-commit-config.yaml` | 提交前检查 | 人一定会忘，所以让机器拦：格式化 + gitleaks 扫密钥 |
| `.github/workflows/ci.yml` | 自动验证 | 每次 push 都证明"别人 clone 下来能跑"，防止本地能跑、线上崩 |

---

## 四、backend：为什么分成这 8 层

### 4.1 入口与配置

| 文件 | 职责 | 为什么 |
|---|---|---|
| `app/main.py` | 创建 FastAPI、挂中间件、include_router | 入口只做装配。如果在这里写业务，测试就得启动整个应用 |
| `app/config.py` | `Settings` + `get_settings()` | 环境变量散落在各处时，换环境必漏；集中一处 + `lru_cache`，测试还能整体替换 |
| `app/db/base.py` | `Base` | Alembic 靠它发现所有表；一个基类避免循环 import |
| `app/db/session.py` | engine + `get_db()` | 每个请求一个 Session，请求结束关闭；P0 用同步，代码直白、报错好读 |

### 4.2 数据与契约

| 文件 | 职责 | 为什么 |
|---|---|---|
| `app/models/*.py` | 表结构（Student、Lesson…） | ORM 只描述"数据长什么样"，不写"能不能排课"这种规则 |
| `app/schemas/*.py` | Pydantic 请求/响应 | 对外契约与数据库解耦：前端要的字段可以和表不一样；校验（手机号、时长）也在这里做第一道 |
| `app/repositories/*.py` | 纯查询 | 把 SQL 收在一处：以后加索引、换写法、做分页都只改这里；service 里出现 `select()` 就是分层破了 |

### 4.3 业务核心

| 文件 | 职责 | 为什么 |
|---|---|---|
| `app/services/student_service.py` | 建档、改资料、状态流转 | 手机号格式、同名、状态合法性都是业务规则，不是 HTTP 的事 |
| `app/services/lesson_service.py` | 课程 CRUD、冲突校验、状态机、时长累计 | 全项目最复杂的规则集中地；**必须能脱离数据库单测**（冲突算法传入课程列表即可） |
| `app/services/schedule_service.py` | 组装排课输入、调用求解器、落库 | 求解器只算数学题，不管数据库和权限 |
| `app/services/notification_service.py` | 渲染模板、发送、重试、回执 | 发送失败要重试与记录，这部分逻辑不该污染课程服务 |

### 4.4 外部服务

| 文件 | 职责 | 为什么 |
|---|---|---|
| `providers/map/base.py` | `MapProvider` 协议 | 业务只认"给我两点之间的分钟数"，不认高德 |
| `providers/map/amap.py` | 高德实现 | Key、坐标系、错误码都在这里，泄漏不到业务层 |
| `providers/map/mock.py` | 假实现 | 单测/离线 Demo 用，避免每次测试都烧配额 |
| `providers/llm/`、`providers/vision/` | 模型调用封装 | 换模型只改 base_url 和 model，Agent 代码不动 |
| `providers/sms/` | Mock / 阿里云 | 手册要求"业务代码不感知差异"，这就是落地方式 |

### 4.5 排课

| 文件 | 职责 | 为什么 |
|---|---|---|
| `scheduling/model.py` | 决策变量、约束、目标函数 | 纯数学，不碰数据库；可以拿固定输入反复调 |
| `scheduling/solver.py` | 求解入口、超时、结果解析、无解诊断 | 把 CP-SAT 的 `status` 翻译成业务能懂的"可行/不可行+原因" |
| `scheduling/validator.py` | 独立校验 H1–H8 | **故意不复用建模代码**：自己检查自己等于没检查；测试用它验求解结果 |

### 4.6 Agent

| 文件 | 职责 | 为什么 |
|---|---|---|
| `agent/state.py` | 对话状态结构 | 状态字段就是图的"内存"，先定义清楚再画边 |
| `agent/graph.py` | 装配 StateGraph、checkpointer | 入口只做连线；节点逻辑在各自文件 |
| `agent/supervisor.py` | 意图路由 | 多 Agent 的分工点：谁来处理这个请求 |
| `agent/agents/*.py` | 专职节点 | 学员/行程/排课/通知各自独立，prompt 与工具互不污染 |
| `agent/tools/*.py` | 工具定义 | 工具 = 薄封装，只做参数校验 + 调 service；**绝不在工具里写 SQL** |
| `agent/prompts/*.txt` | 提示词 | 提示词是内容不是代码，放文件里便于对比和迭代 |

### 4.7 HTTP 与测试

| 文件 | 职责 | 为什么 |
|---|---|---|
| `api/routes/*.py` | 路径、参数、状态码 | 只做"翻译"：HTTP → service 调用 → HTTP。出现业务 if/else 就说明放错层了 |
| `api/deps.py` | 依赖出口 | 以后加 `get_current_coach`，只改这里；路由不用改 import |
| `tests/test_health.py` | 冒烟测试 | 证明应用能装配；用 `dependency_overrides` 示范"测试不连真库" |
| `tests/unit/` | 规则测试 | 冲突校验、状态机、求解器：快、稳定、不联网 |
| `tests/integration/` | 接口测试 | 真库 + 真路由，验证事务与序列化 |
| `tests/fixtures/` | 测试素材 | 地址截图、样例 JSON；别把二进制散落在测试代码里 |

---

## 五、frontend：为什么按页面切，而不是按类型切

| 文件 | 职责 | 为什么 |
|---|---|---|
| `index.html` | 唯一 HTML 入口 | Vite 的约定；SPA 只有这一个页面，路由在前端 |
| `src/main.js` | 创建应用、装插件 | 全局只在这里初始化一次；页面里不碰 `createApp` |
| `src/App.vue` | 布局壳 | 导航与内容区分离，换皮肤只改这里 |
| `src/router/index.js` | 路由表 | 页面清单的唯一真相；用懒加载，首屏不下载所有页面 |
| `src/api/client.js` | axios 实例 | 统一 baseURL、超时、token、错误处理；页面里不写 `axios.get('http://...')` |
| `src/pages/*.vue` | 一个路由一个文件 | 页面是"组装层"：调 api、拼组件、处理 loading/empty/error |
| `src/components/` | 可复用块 | 消息气泡、确认卡片在多个页面出现时才抽出来，避免过早抽象 |
| `src/styles/main.css` | 全局样式 | 只放 reset 与变量；页面样式写在 `<style scoped>` 里 |

> 为什么没有 Pinia / Vuex：目前只有"当前登录教练"和"当前会话 id"两个全局值，`localStorage` + 路由参数足够。等出现第三个跨页面共享状态再引入，别为了架构而架构。

---

## 六、deploy 与 CI

| 文件 | 职责 | 为什么 |
|---|---|---|
| `docker-compose.dev.yml` | 本地只起数据库 | 开发不需要容器化 API（热重载更方便）；数据库用容器保证与生产同版本 |
| `Caddyfile` | 静态托管 + `/api` 反代 | 一个进程搞定 HTTPS/反代/SPA fallback；未备案时监听 `:8080` |
| `docker-compose.yml`（M11） | db + api + caddy | 三个容器、一个网络、named volume；重启服务器能自愈 |
| `Dockerfile.api`（M11） | 多阶段构建 | 构建层装依赖，运行层只带产物 + 非 root 用户，镜像小且安全 |
| `ci.yml` | lint + test + build | 拦住"在我电脑上能跑"；前端 build 还能提前发现语法错误 |

---

## 七、加新功能时，文件放哪（三个例子）

**例 1：加"暂停学员"接口**
1. `schemas/student.py`：加 `StudentStatusUpdate`
2. `services/student_service.py`：加 `pause(student_id)`，校验状态机
3. `api/routes/students.py`：加 `POST /api/students/{id}/pause`
4. `tests/unit/test_student_status.py`：加"已毕业不能暂停"用例

**例 2：接真实短信**
1. `providers/sms/aliyun.py`：实现 `SmsProvider`
2. `providers/sms/factory.py`：按 `SMS_PROVIDER` 返回实现
3. `services/notification_service.py`：**一行不改**（这是验收点）
4. `.env.example`：补短信配置项

**例 3：排课加"午休不排课"**
1. `scheduling/model.py`：加一条禁止区间约束
2. `docs/design.md`：约束表加 H9
3. `tests/unit/test_scheduler.py`：加午休用例
4. `scheduling/validator.py`：同步加校验（独立实现）

---

## 八、前后端接口对照（做页面前先对一遍）

| 页面 | 调用的接口 | 里程碑 |
|---|---|---|
| `/chat` | `POST /api/chat`（SSE）、`POST /api/chat/image` | M6 / M8 |
| `/schedule` | `GET /api/students`、`POST /api/schedules/solve`、`POST /api/schedules/{id}/confirm` | M3 / M5 / M7 |
| `/calendar` | `GET /api/lessons?from=&to=` | M3 |
| `/confirm/:token` | `GET /api/confirm/{token}`、`POST /api/confirm/{token}` | M7 |
| `/login` | `POST /api/auth/login` | M3（可选） |

---

## 九、反例：看到这些就说明分层坏了

- ❌ 路由里出现 `db.query(...)` 或 `select(...)` → 应该进 repository/service
- ❌ service 里出现 `HTTPException` → service 抛业务异常，路由负责转 HTTP 码
- ❌ Agent 工具里直接 `httpx.get("https://restapi.amap.com/...")` → 必须走 `MapProvider`
- ❌ 前端页面里写死 `http://127.0.0.1:8000` → 一律 `/api/...`
- ❌ `main.py` 里堆业务函数 → 只做装配
- ❌ 测试里连真实高德/真实 LLM → 用 Mock，否则 CI 又慢又贵还不稳定
