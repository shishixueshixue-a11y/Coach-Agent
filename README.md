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

## 目录

```text
backend/    FastAPI 应用、求解器、Agent
frontend/   Vue 3 单页应用
deploy/     Compose 与 Caddy 配置
docs/       计划、清单、结构说明、设计文档
```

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

## 地图服务与缓存

排课的通勤时间来自地图服务，默认用离线估算（`MAP_PROVIDER=mock`），不消耗任何配额。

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

排课方案经教练确认后，生成课程并逐节发送通知（P0 为 Mock：打印到控制台 + 写 `notifications` 表），学员点短信里的链接即可确认。

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.demo_notify --reset    # 排课 → 确认 → 发通知 → 模拟回执
```

- 短信里的链接形如 `http://127.0.0.1:8000/confirm/<token>`，签名、7 天有效、一次性。
- 不点链接也能验：`POST /api/notifications/mock-receipt {"lesson_id": 226}`。
- 图片入口：`POST /api/vision/extract-address`（上传地址截图 → 地址 + 经纬度）；语音入口：`POST /api/asr/transcribe`（P0 Mock）。
- 发送失败会重试（1s/5s/30s），状态与 `retry_count` 都落库。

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
.\.venv\Scripts\python.exe -m pytest -q              # 117 passed
.\.venv\Scripts\python.exe -m scripts.verify_p0      # P0 核验 18 项
```

## 文档

- [开工清单（照着做）](docs/CHECKLIST.md)
- [P1 开发文档：要准备的账号 / Key / 服务器 + 6 项要求怎么落地](docs/P1-DEV-PLAN.md)
- [目录骨架与每个文件的职责](docs/PROJECT_STRUCTURE.md)
- [实施计划（技术选型 / Git / 部署 / 验收）](docs/superpowers/plans/2026-11-30-coach-agent-project-plan.md)
