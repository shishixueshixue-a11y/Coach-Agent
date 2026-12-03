# Day 7 · 联调、前端与 P0 验收 开发文档（M9/M10）

> 上游依据：实施计划 §M9 / §M10 · 手册 §UI 建议 · §验收标准（P0）

**Goal:** 把前六个里程碑接成"能从浏览器点一遍"的产品：教练端四页（对话/学员/排课/日历）+ 学员确认页，
并逐条核验手册 12 项 P0。

## 进度（2026-12-03）

| 任务 | 状态 | 说明 |
|---|---|---|
| 前端工程 | ✅ | Vue 3 + Vite + Element Plus；`npm install` 80 包 |
| 对话页 | ✅ | 消息流、工具标签、确认卡片、快捷问句、新会话 |
| 学员页 | ✅ | 列表/新增/状态切换；手机号与必填校验走后端 |
| 排课页 | ✅ | 选学员+日期+频次 → 求解 → 方案表 → 确认并发通知 → 学员确认链接 |
| 日历页 | ✅ | 按日查看、前后翻页、状态着色、教学分钟汇总 |
| 学员确认页 | ✅ | 后端渲染 HTML（签名 token、一次性、过期提示） |
| 联调 | ✅ | Vite 代理 `/api` → 8000；时间统一按北京时间展示 |
| P0 核验 | ✅ | `scripts/verify_p0.py` 18/18 通过 |
| 验收手册 | ✅ | [docs/ACCEPTANCE.md](../../ACCEPTANCE.md)（教练/学员视角 + 输入与预期） |
| 单元/集成测试 | ✅ | 95 passed |

## 环境注意

- `npm install` 与 Vite（esbuild）需要能 spawn 子进程；受限环境下会 `EPERM`，需放宽或直接用
  `node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173`。
- 后端 8000、前端 5173；学员确认页在 8000（HTML），链接由 `.env` 的 `PUBLIC_BASE_URL` 拼接。
- 演示数据可用 `python -m scripts.seed` 与 `python -m scripts.demo_notify --reset` 重置。

## P0 核验对照

| 手册 P0 | 核验方式 | 结果 |
|---|---|---|
| 学员建档/查询/修改/状态 + 手机号校验 | `verify_p0` P0-1 | ✅ |
| 工作/驾驶两类课时按 60/90/120 累计 | `verify_p0` P0-2 | ✅ |
| 课程增删改查 + 时间/通勤冲突 | `verify_p0` P0-3 | ✅ |
| 课程状态机 | `verify_p0` P0-4 | ✅ |
| 自动排课满足全部硬约束 | `verify_p0` P0-5（validator 0 违规） | ✅ |
| 总通勤最短 + 目标值可查可解释 | `verify_p0` P0-6 | ✅ |
| 地图真实接入 + 缓存 | `verify_p0` P0-7（travel 22 条 / geocode 9 条） | ✅ |
| 多轮对话 + 写操作确认 | `verify_p0` P0-8 + `demo_agent` | ✅ |
| 短信 Mock + 回执 + 状态回写 | `verify_p0` P0-9 + `demo_notify` | ✅ |
| 图片场景一（地址截图） | `verify_p0` P0-10（Mock 识别 + 真实坐标） | ✅ |
| 代码可运行 / README / 种子数据 | pytest 95 + seed 幂等 | ✅ |

## 未做（P1 / 需要你决定）

- 部署到公网（Docker Compose + Caddy）：需要服务器与 8080 端口；本地 Compose 可先起。
- 真实视觉模型（当前 `VISION_PROVIDER=mock`）、真实 ASR/TTS、阿里云短信。
- 多教练、登录鉴权、SSE 流式对话。
