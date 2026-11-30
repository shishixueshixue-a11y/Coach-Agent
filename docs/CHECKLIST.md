# 开工清单（按顺序照做）

> 用法：从上往下做，**每一条都能验证**；看不到"期望结果"就停下来先解决，别往下跳。
> 卡住时先看第 G 节「常见报错」，再看 `docs/PROJECT_STRUCTURE.md` 里对应文件的说明。

---

## A. 装软件（约 30 分钟）

| 软件 | 检查命令 | 期望 | 装不上怎么办 |
|---|---|---|---|
| Git | `git --version` | `2.4x` 以上 | 你已有 2.55，跳过 |
| uv | `uv --version` | `0.13` 以上 | 你已有，跳过 |
| Python 3.12 | `uv python find 3.12` | 输出一个 python.exe 路径 | `uv python install 3.12` |
| Node 20+ | `node -v` | `v20` 以上 | 你已有 24，跳过 |
| pnpm | `pnpm -v` | 输出 9.x | `corepack enable pnpm`，失败就用 `npm i -g pnpm` |
| Docker Desktop | `docker version` | 有 Server 段 | 装完要**启动 Docker Desktop**，托盘图标变绿 |
| gh（可选） | `gh --version` | 输出 2.x | `winget install --id GitHub.cli -e` |

补一条最容易漏的：

```powershell
uv python pin 3.12       # 在仓库根目录执行，生成 .python-version
```

---

## B. 账号与 Key（今天必须搞定，不然后面全卡）

### B1. GitHub
- [ ] 注册 / 登录，开启 2FA
- [ ] 配 SSH（二选一）：
  - 用 gh：`gh auth login` → GitHub.com → HTTPS → 浏览器授权
  - 用 SSH key：`ssh-keygen -t ed25519 -C "你的邮箱"` → 公钥粘到 GitHub → `ssh -T git@github.com`
- 验收：`ssh -T git@github.com` 出现 `successfully authenticated`

### B2. 高德 Key（必须选「Web 服务」）
- [ ] 登录 https://lbs.amap.com → 控制台 → 应用管理 → 创建新应用
- [ ] 添加 Key → 服务平台选 **Web服务**（不是 Web端(JS API)）
- [ ] 复制 Key，先写进 `.env` 的 `AMAP_KEY`
- 验收（PowerShell，把 `$env:AMAP_KEY` 换成你的 Key）：

```powershell
curl "https://restapi.amap.com/v3/geocode/geo?address=北京市朝阳区望京SOHO&city=北京&key=你的Key"
```

返回 JSON 里 `status` 为 `1` 且 `geocodes[0].location` 形如 `116.48,39.99` 即成功。

### B3. DeepSeek（文本模型）
- [ ] platform.deepseek.com 注册 → 创建 API Key
- [ ] 写入 `.env`：`LLM_API_KEY=sk-...`，`LLM_BASE_URL=https://api.deepseek.com`，`LLM_MODEL=deepseek-flash`
- 验收：充值/领取额度后，用官方文档的 curl 跑一次对话，返回 200

### B4. 阿里云百炼（视觉模型 qwen-vl，M8 才用，但先申请）
- [ ] 阿里云账号实名 → 开通「百炼」→ 创建 API Key
- [ ] 写入 `.env`：`VISION_API_KEY=...`，`VISION_MODEL=qwen-vl-max`
- 验收：百炼控制台"模型体验"里上传一张地址截图，能读出地址

### B5. 服务器（大陆 + 未备案）
- [ ] 买 2C4G / Ubuntu 24.04 轻量应用服务器
- [ ] 安全组放行 **22** 和 **8080**（先不要开 80/443）
- [ ] 记下公网 IP，`ssh root@IP` 能登录，`docker --version` 有输出
- [ ] 同时去域名注册商**提交 ICP 备案**（1–3 周，越早越好）

> 未备案阶段的上线方式：`http://服务器IP:8080`，Caddy 监听 8080、不配域名。
> 备案通过后再换成域名 + 自动 HTTPS，代码不用改。`deploy/Caddyfile` 里已经按这个写好了。

---

## C. 本地跑通骨架（约 30 分钟，这是 M0 的验收）

按顺序执行，**每一步都要看到期望输出**：

```powershell
# 0) 仓库根目录：生成自己的配置文件
Copy-Item .env.example .env

# 1) 起数据库
docker compose -f deploy/docker-compose.dev.yml up -d db
docker compose -f deploy/docker-compose.dev.yml ps        # db 状态应为 healthy
```

```powershell
# 2) 后端
cd backend
uv sync                                                    # 解析并安装依赖，生成 uv.lock（要提交）
uv run uvicorn app.main:app --reload --port 8000
```

期望：控制台出现 `Uvicorn running on http://127.0.0.1:8000`。
另开一个终端：

```powershell
curl http://127.0.0.1:8000/
# {"name":"coach-agent","docs":"/docs","health":"/api/health"}

curl http://127.0.0.1:8000/api/health
# {"status":"ok","db":"ok"}      ← 数据库没起来时是 503

cd backend
uv run pytest -q
# 2 passed
```

浏览器打开 http://127.0.0.1:8000/docs ，能看到 `/api/health`。

```powershell
# 3) 前端（新终端）
cd frontend
pnpm install
pnpm dev
# 没装 pnpm 就用：npm install 然后 npm run dev
```

期望：`Local: http://localhost:5173/`。打开后能看到顶部三个菜单：对话 / 排课 / 日历，点动能切换页面。

> 前端的 `/api` 请求由 Vite 代理到 8000，所以浏览器里访问的是 `localhost:5173/api/health`，也会返回 ok。

- [ ] 以上全部通过 → **M0 完成**

---

## D. Git 与 GitHub（约 20 分钟）

```powershell
cd C:\Users\ASUS\Desktop\JLAGENT
git init -b main
git config user.name "你的名字"
git config user.email "你的邮箱"
git config core.autocrlf false

git status                     # 确认列表里没有 .env
git add .
git commit -m "chore: bootstrap coach agent skeleton"

# 方式一：gh CLI 建仓并推送
gh repo create coach-agent --public --source=. --remote=origin --push

# 方式二：先在网页建空仓库（不要勾 README），再
git remote add origin git@github.com:你的用户名/coach-agent.git
git push -u origin main
```

验收：

- [ ] GitHub 网页能看到代码，且**没有** `.env`
- [ ] 本地 `git log --oneline` 至少 1 条提交
- [ ] 打开仓库 Actions，`ci` 变绿（第一次可能要等 3–5 分钟）

建仓后立刻做 3 件事：Settings → Branches 保护 `main`；Settings → Actions → Workflow permissions 选 `Read and write`；仓库加 Topics：`langgraph` `or-tools` `fastapi` `agent`。

---

## E. 每天做什么（对照大计划）

| 天 | 做什么 | 完成标志 | 详细验收 |
|---|---|---|---|
| Day 0 | A + B + C + D | 本地跑通、GitHub 有代码 | 本文档 |
| Day 1 | 写 `docs/design.md`：ER 图、状态机、对话图、排课数学定义、20 条对话用例 | 能讲清"改课"的完整分支 | 计划的 M1 |
| Day 2 | 建表 + Alembic 迁移 + 种子数据（6 名学员） | 空库一条命令建全表 | M2 |
| Day 3 | 学员/课程 CRUD + 冲突校验 + 状态机 | 冲突用例测试全绿 | M3 |
| Day 4 | 高德地理编码 + 驾车矩阵 + 缓存 | 第二次调用命中缓存 | M4 |
| Day 5 | CP-SAT 模型 + 独立校验器 | 6 人 7 天 ≤30 秒出解 | M5 |
| Day 6 | LangGraph 图 + 工具 + 确认中断 | 8 条剧本对话通过 | M6 |
| Day 7 | 短信 Mock + 确认回写 + 图片/语音入口 | 排课→通知→确认闭环 | M7 / M8 |
| Day 8 | 前端完善 + README + 录屏 + 部署 | 公网 IP:8080 可访问 | M9 / M10 / M11 |

> 详细的任务内容、验收动作、风险对策都在 [实施计划](superpowers/plans/2026-11-30-coach-agent-project-plan.md)。

---

## F. 每次提交前 30 秒自查

- [ ] `git status` 里没有 `.env`、没有 `node_modules`、没有 `.venv`
- [ ] `uv run pytest -q` 通过（或明确知道为什么跳过）
- [ ] commit message 形如 `feat(lesson): add conflict validation`，不是"改一下"
- [ ] 新加的外部调用有超时和异常处理，不是裸 `requests.get`

---

## G. 常见报错速查

| 报错 / 现象 | 原因 | 解决 |
|---|---|---|
| `No interpreter found for Python 3.12` | uv 没装 3.12 | `uv python install 3.12`，再 `uv python pin 3.12` |
| `connection refused ... 5433` | 数据库没起 / 端口没映射（宿主端口是 5433，容器内 5432） | `docker compose -f deploy/docker-compose.dev.yml up -d db`，`docker ps` 看状态 |
| 库能连但密码认证失败 | 本机原生 PostgreSQL 占了 5432，连接被它抢走 | 确认 `.env` 的 `DATABASE_URL` 端口是 **5433**；见 `deploy/docker-compose.dev.yml` 注释 |
| `/api/health` 返回 503 | 后端连不上库 | 检查 `.env` 的 `DATABASE_URL` 与容器端口 |
| 前端请求 404 | 没走代理 / 路径少了 `/api` | 请求写 `/api/xxx`；确认 `vite.config.js` 的 proxy |
| CORS 报错 | 直连 8000 且 Origin 不在白名单 | 开发时统一走 Vite 代理；或把地址加进 `FRONTEND_ORIGIN` |
| `pnpm: 无法识别` | 没装 | `corepack enable pnpm`；仍失败 `npm i -g pnpm` |
| `docker: error during connect` | Docker Desktop 没启动 | 启动 Docker Desktop，等托盘变绿 |
| 高德返回 `INVALID_USER_KEY` / `USERKEY_PLAT_NOMATCH` | Key 类型不对 / 没实名 | 重新建「Web 服务」Key，完成实名认证 |
| `pip install ortools` 失败（3.14） | 没有对应 wheel | 确认在 3.12 环境：`uv run python -V` |
| `git push` 443 超时 | 网络 | 配代理，或 SSH 走 `ssh.github.com:443`（见计划 §7.4） |
| 中文乱码（PowerShell） | 编码 | `chcp 65001`；文件统一 UTF-8 |

---

## H. 最终要交的东西（对照手册）

- [ ] 可运行代码仓库（README + 依赖声明 + 种子数据脚本）
- [ ] `docs/design.md` 设计说明（选型、模块、状态图、排课变量与约束）
- [ ] 3–5 分钟 Demo 录屏（按手册 7 步脚本）
- [ ] 公网可访问地址（未备案就 `http://IP:8080`）
