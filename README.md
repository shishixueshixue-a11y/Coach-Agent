# 陪练教练智能助手

教练用自然语言（文字 / 语音 / 图片）完成「建档 → 排课 → 通知 → 确认 → 改课」的业务闭环。排课以 **总通勤时间最短** 为目标，用 OR-Tools CP-SAT 求解，地图走高德真实接口并缓存。

> 当前状态：**M0 工程骨架**（可启动、可测路由，业务功能按 `docs/CHECKLIST.md` 逐阶段补齐）。

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.12 · uv · FastAPI · SQLAlchemy 2.0 · Alembic |
| 数据库 | PostgreSQL 17（Docker） |
| Agent | LangGraph（状态图 + 断点恢复 + 人机确认） |
| 排课 | OR-Tools CP-SAT |
| 外部服务 | 高德地图 · DeepSeek（文本）· qwen-vl（视觉）· 短信 Mock |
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

## 文档

- [开工清单（照着做）](docs/CHECKLIST.md)
- [目录骨架与每个文件的职责](docs/PROJECT_STRUCTURE.md)
- [实施计划（技术选型 / Git / 部署 / 验收）](docs/superpowers/plans/2026-11-30-coach-agent-project-plan.md)
