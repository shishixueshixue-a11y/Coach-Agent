# 当前进度与恢复指南

> 快照时间：2026-12-03 深夜（关机前）。代码已全部提交，工作区干净。

## 一、开机后怎么恢复（3 条命令）

```powershell
# 1) 数据库（Docker Desktop 要先启动）
docker compose -f deploy/docker-compose.dev.yml up -d db

# 2) 后端
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --host 127.0.0.1

# 3) 前端（新窗口）
cd frontend
node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 5173
```

登录：`13900000001 / coach123`（演示账号），或注册教练（手机号 `150****5363`，完整号码见本地数据库）。

> 注意：后端现在是**不带 `--reload`** 启动的（reload 在这个沙箱里会触发命名管道权限错误），
> 改完后端代码要手动重启。

## 二、已完成

| 模块 | 状态 |
|---|---|
| P0 闭环（建档 / 排课 / 通知 / 确认 / 改课 / 日历） | ✅ |
| 对话 Agent（LangGraph，8 工具，6 类节点，写操作审批） | ✅ |
| 真实短信（阿里云号码认证·验证码） | ✅ |
| ASR / TTS（硅基流动，Mock 可切） | ✅ |
| 图片场景一（地址截图）、场景二（纸质资料/PDF） | ✅ |
| 多教练（手机号注册 + 数据隔离） | ✅ |
| 日历手动确认（待确认徽标/按钮 → 弹窗确认或取消） | ✅ |
| 手动建课规则（工作窗 / 每日上限 / 学员偏好星期） | ✅ |
| 可观测性（请求日志 + trace） | 70% |
| 评估（23 条用例 + 6 指标 + CI 门禁） | 85% |

> 2026-12-04 做过一次完整体检，修复了鉴权、排课 H4、已有课程冲突、检查点连接等问题，
> 详见 `docs/HEALTH-CHECK-2026-12-04.md`。

## 三、部署

生产部署件已补齐，按 README 的「部署（腾讯云 Ubuntu 2C2G）」执行：

- `deploy/backend.Dockerfile`（uv + ffmpeg + Alembic）
- `deploy/frontend.Dockerfile`（Node 构建 → Caddy 静态托管）
- `deploy/docker-compose.prod.yml`（db / api / web）
- `deploy/entrypoint.sh`（等库 → 迁移 → uvicorn）
- `deploy/Caddyfile`（`/api`、`/confirm` 反代 + SPA fallback）
- `.env.prod.example`（生产环境变量模板）

上线前仍需拍板三件事：

1. **数据**：清库重来（干净演示）还是沿用现有数据？
2. **线上短信**：`mock`（打印到容器日志，0 成本）还是真发（0.06 元/条）？
3. **LangSmith**：线上开（能看 trace，对话内容上传）还是关（只本地评估）？

## 四、当前基线

- 后端测试：**179 passed**
- 评估：23 条，命中 100%、F1 0.848、安全 100%、参数 100%、审批 100%、答案 91.3%
- 工具 8 个（读 2 / 写 6），节点 6 类
- 数据：教练 2 个（演示 + 钟教练），学员 6 个（钟教练名下）

## 五、可选备份（关机前）

```powershell
# 在仓库根目录执行（需要 Docker Desktop 在运行）
docker exec coach-db pg_dump -U app coach > backups/coach-2026-12-03.sql
```

`backups/` 已在 `.gitignore` 里，不会进仓库。

## 六、还没做的（按优先级）

1. 多资源建模（车辆 / 场地）
2. 部署（上面第三节）
3. 指标看板 `/api/metrics` + 告警
4. 线上抽样回灌评估
5. Demo 录屏 + 架构图
