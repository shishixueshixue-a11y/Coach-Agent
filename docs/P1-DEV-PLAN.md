# P1 开发文档：从"能演示"到"能交付"

> 对应手册 P1 的 6 条要求。本文回答两个问题：**你要准备什么（账号 / Key / 服务器 / 资质）**，以及**每条要求具体怎么落地（改哪些文件、怎么验收）**。
> P0 的验收见 [ACCEPTANCE.md](ACCEPTANCE.md)；本文只写增量。

---

## 0. 一句话结论

P1 的 6 条里，**4 条是"换实现"**（短信 / 语音 / 视觉 / 部署，接口形状 P0 已经留好，加 Provider 即可），
**2 条是"加维度"**（学员偏好、多教练/多资源，要动数据库和求解器）。

真正会卡住进度的不是写代码，是**审核类资源**：ICP 备案（1–3 周）、短信签名（数小时到 2 天）、小程序主体（若做）。
所以本文第 2 节列的东西**今天就该提交**，别等代码写完。

---

## 1. 现状盘点：每条要求离"完成"还差什么

| # | P1 要求 | P0 已有什么 | P1 还差什么 | 性质 |
|---|---|---|---|---|
| 1 | 真实短信 / ASR / TTS，与 Mock 可配置切换 | `providers/sms/`（Protocol + Mock）、`/api/asr/transcribe`（返回固定文本）、`notifications` 表有 `channel/retry_count/provider_msg_id` | 阿里云短信实现（**必须模板化**）、ASR 实现（含音频转码）、TTS（P0 完全没有） | 换实现 |
| 2 | 图片场景二：纸质资料拍照建档 | 场景一已通：`/api/vision/extract-address`（图 → 地址 → 坐标） | 多字段结构化抽取（姓名/电话/住址/准驾车型）、**人工确认卡片**、脱敏存储 | 换实现 + 新 UI |
| 3 | 学员时间偏好 | `students.availability` JSONB（`{"mon":[["09:00","12:00"]]}`），求解器按此过滤 | 偏好分级（必须空 / 尽量空 / 想排）、周视图编辑器、对话里说"周三晚上不行"能落库 | 加维度 |
| 4 | 多教练、多资源扩展建模 | `coach` 表存在但只有 1 行；`lessons.coach_id` 已有；登录是写死的单账号 | `users` 表 + 真 JWT、`resources`（车/场地）、资源冲突校验、求解器按教练分桶 | 加维度（最大） |
| 5 | 对话测试集 + 意图识别 + 工具调用成功率评估 | 8 个工具、20 条对话用例写在 `docs/dialogue-cases.md`（人读的表格） | 机器可跑的 `evals/cases.jsonl`、runner、指标报表、CI 夜间跑 | 新增能力 |
| 6 | Web 或小程序界面、容器化部署与 CI | Vue 单页已可用；`ci.yml` 只跑测试和 `pnpm build`；`deploy/` 只有 dev compose + Caddyfile | Dockerfile ×2、prod compose、镜像构建与自动部署、HTTPS | 补工程 |

---

## 2. 你要准备的东西

### 2.1 必须新申请（有审核周期，先提交）

| 资源 | 用途 | 在哪申请 | 审核 / 到手 | 参考费用 | 对应环境变量 |
|---|---|---|---|---|---|
| **短信签名 + 模板** | P1-1 真实发短信 | 阿里云 → 短信服务 → 签名管理 / 模板管理 | 签名 2 小时–2 天；模板 2 小时 | 签名和模板免费，发送 ¥0.045/条 | `SMS_SIGN_NAME`、`SMS_TEMPLATE_*` |
| **短信 AccessKey** | 调 API | 阿里云 → RAM 控制台 → 建子账号，只授 `AliyunDysmsFullAccess` | 立即 | 免费 | `SMS_ACCESS_KEY_ID/SECRET` |
| **语音识别 Key** | P1-1 ASR | 阿里云百炼（和视觉同一个 Key，复用即可） | 立即 | 按音频时长，约 ¥0.01–0.03 / 10 秒 | `ASR_API_KEY` |
| **服务器** | 部署 | 阿里云/腾讯云轻量应用服务器 2C4G，Ubuntu 24.04 | 立即 | ¥70–120/月 | — |
| **域名 + ICP 备案** | 短信里的确认链接、HTTPS | 域名注册商买域名 → 同一家提交备案 | **备案 1–3 周**（个人主体可备，需居住证/核验） | 域名 ¥60–100/年，备案免费 | `PUBLIC_BASE_URL` |
| **对象存储（可选）** | 存识别原图 | 阿里云 OSS | 立即 | ¥0.12/GB/月 | `OSS_*` |

两个**必须提前知道的坑**：

1. **短信签名个人很难过。** 阿里云要求签名来源是已备案网站 / 已上线 App / 公众号 / 小程序之一，个人开发者多数卡在这。
   可行路径：① 用控制台的**测试签名 + 测试模板**，只能发给你在控制台绑定的测试号码（上限 5 个）——演示和验收完全够用；
   ② 或先备案一个域名，用网站名义申请签名；③ 或有营业执照就走企业签名。
   **建议按 ① 做演示，同时提交 ② 走正式流程**，代码两条路一样。
2. **短信模板不能发自由文本。** 现在 `render_content()` 拼的是整段话，直连阿里云会报 `isv.SMS_TEMPLATE_ILLEGAL`。P1 必须改成"模板 + 变量"，见 5.1。

### 2.2 已有，直接复用

| 资源 | 状态 | 说明 |
|---|---|---|
| 高德「Web 服务」Key | 已配 | 免费额度 5000 次/日，本项目一天演示约 30 次 |
| 高德 JS API Key（可选） | 未配 | 只想用静态地图就不用；要交互地图就再建一个「Web端(JS API)」Key |
| DeepSeek API Key | 已配 | 对话 + 评估跑批都用它；评估一次 60 条约 ¥0.5 |
| 百炼 Key（qwen-vl-max） | 已配 | 场景二的 OCR 直接复用，不用新申请 |
| GitHub 仓库 + Actions | 已配 | P1 加镜像构建和部署 job |
| Docker Desktop / uv / pnpm | 已配 | — |

> 注意：`.env` 里现在的 `VISION_MODEL` 值（`Qwen/Qwen3.8-27B`）是错的，P1 统一改成 `qwen-vl-max`。

### 2.3 服务器要准备的清单

- [ ] 2C4G / 40G 系统盘 / Ubuntu 24.04，安全组放行 **22、80、443**（备案前用 8080 也行）
- [ ] `ssh root@IP` 能登录；装好 Docker + compose 插件（`curl -fsSL https://get.docker.com | sh`）
- [ ] 服务器时区设成 `Asia/Shanghai`（否则课程时间全错）
- [ ] 生成部署用 SSH 密钥对，**私钥放 GitHub Secrets**（`DEPLOY_KEY`），公钥写进服务器 `~/.ssh/authorized_keys`
- [ ] 装 `ffmpeg`（ASR 转码要用）：`apt install -y ffmpeg`
- [ ] 备案通过后，DNS 加 A 记录指向服务器；Caddy 自动签 HTTPS

**先不要**在没备案的 IP 上开 80/443——部分云厂商会拦，用 `http://IP:8080` 演示即可，`deploy/Caddyfile` 已经按这个写过。

### 2.4 省钱 / 降级方案（答辩现场断网也不怕）

| 组件 | 正式方案 | 零成本兜底 | 切换方式 |
|---|---|---|---|
| 短信 | 阿里云 | Mock（打印到控制台 + 落库） | `SMS_PROVIDER=mock` |
| ASR | 百炼 qwen-audio | Mock（返回固定文本） | `ASR_PROVIDER=mock` |
| TTS | 阿里云语音合成 | **浏览器 `speechSynthesis`**（0 元、无需 Key） | `TTS_PROVIDER=browser` |
| 视觉 | qwen-vl-max | Mock（返回样例地址） | `VISION_PROVIDER=mock` |
| 地图 | 高德 | Mock 估算 | `MAP_PROVIDER=mock` |
| 数据库 | 云上 Postgres | 容器内 Postgres | compose |

**所有 Provider 必须成对存在（真实 + Mock），且单元测试只测 Mock，不打网络。** 这是 P1 的硬性工程要求，也是"可配置切换"的验收口径。

---

## 3. 环境变量最终形态

在现有 `.env` 上追加（`config.py` 里加对应字段，默认值一律指向 Mock，保证 `git clone` 后能直接跑）：

```ini
# ---------- P1 新增 ----------
APP_ENV=prod
PUBLIC_BASE_URL=https://coach.example.com     # 短信里的确认链接，必须是公网可达
FRONTEND_ORIGIN=https://coach.example.com
JWT_SECRET=<openssl rand -hex 32>             # 生产必须换，别用 change-me

# 短信（aliyun 走模板；mock 打印全文）
SMS_PROVIDER=mock
SMS_ACCESS_KEY_ID=
SMS_ACCESS_KEY_SECRET=
SMS_SIGN_NAME=
SMS_TEMPLATE_SCHEDULE=                        # 排课通知
SMS_TEMPLATE_CHANGE=                          # 改课通知
SMS_TEMPLATE_REMIND=                          # 课前提醒

# 语音
ASR_PROVIDER=mock                             # mock | dashscope
ASR_API_KEY=                                  # 可复用 VISION_API_KEY
ASR_MODEL=qwen-audio-turbo
TTS_PROVIDER=browser                          # browser | aliyun | mock
TTS_API_KEY=
TTS_VOICE=zhixiaobai

# 存储（场景二原图，可关）
STORAGE_PROVIDER=none                         # none | local | oss
OSS_ENDPOINT=
OSS_BUCKET=
OSS_ACCESS_KEY_ID=
OSS_ACCESS_KEY_SECRET=

# 评估
EVAL_MODEL=deepseek-chat
EVAL_CASSETTE_DIR=evals/cassettes
```

`.env.example` 同步更新（占位留空、注释写清"哪个 Key 是哪类服务"），`.env` 永不入库。

---

## 4. 代码结构增量

```text
backend/app/
  config.py                   + 上述字段
  providers/
    sms/aliyun.py             ← 新增：模板化发送，重试复用 notification_service
    asr/{base,mock,dashscope}.py   ← 新增
    tts/{base,mock,browser_proxy,aliyun}.py  ← 新增（browser 只是占位，真播放在前端）
    vision/qwen.py            ← 改：支持 schema 化多字段抽取
  services/
    ocr_service.py            ← 新增：抽字段 → 校验 → 返回待确认草稿
    preference_service.py     ← 新增：偏好读写 + 与 availability 合并
    auth_service.py           ← 新增：users 表 + bcrypt + JWT
  api/routes/
    vision.py                 + POST /api/vision/extract-student（场景二）
    asr.py                    ← 改：接 Provider
    tts.py                    ← 新增
    preferences.py            ← 新增
    auth.py                   ← 改：真登录，返回 JWT
  scheduling/
    model.py                  + 偏好软约束、资源约束、按教练分桶
    validator.py              + H9 偏好、H10 资源重叠
  models/
    user.py, resource.py, student_preference.py  ← 新增
backend/evals/                ← 新增：cases.jsonl / run.py / report
backend/alembic/versions/0005_p1_*.py
deploy/
  docker-compose.prod.yml, backend.Dockerfile, frontend.Dockerfile, .env.prod.example
frontend/src/pages/
  ChatPage.vue                + 录音按钮、播放按钮、纸质资料入口
  StudentDetailPage.vue       + 时间偏好周视图、识别结果确认卡片
```

---

## 5. 六个工作包

### 5.1 W1 真实短信 + ASR + TTS（2.5 人日）

**短信**

1. Provider 接口从 `send(phone, content)` 改为 `send(phone, template_key, params: dict)`，`SmsProvider` 多一个 `render` 方法供 Mock 打印全文。
2. `notifications` 加 `template_key`、`params` JSONB（迁移 0005）；`render_content()` 保留，仅用于 Mock 与页面展示。
3. 三个模板参数尽量少（阿里云对单个变量的内容长度有上限，超了会被拒；整条 ≤ 70 字，超了按长短信拆分计费。链接建议用短链或多变量拼接）：
   - 排课：`${coach}${date}${time}${place}${link}`
   - 改课：`${coach}${old}${new}${link}`
   - 提醒：`${coach}${time}${place}`
4. 失败重试沿用现有 1s/5s/30s；阿里云错误码映射：`isv.BUSINESS_LIMIT_CONTROL`（限流，retryable）、`isv.SMS_TEMPLATE_ILLEGAL`（配置错，不重试，直接 500 并在日志打出模板号）。
5. 验收：`SMS_PROVIDER=aliyun` 时，绑定的测试手机能收到短信，链接点开是确认页；`SMS_PROVIDER=mock` 时行为与 P0 完全一致（对比截图）。

**ASR**

1. 前端 `MediaRecorder` 录音（`audio/webm;codecs=opus`，≤60s），上传 `/api/asr/transcribe`。
2. 后端先 `ffmpeg -i in.webm -ar 16000 -ac 1 out.mp3`（服务器装 ffmpeg；用 `subprocess.run(timeout=20)`，失败返回 503）。
3. 调百炼 `qwen-audio-turbo`（OpenAI 兼容接口，`input_audio` base64），提示词固定为"只输出转写文本，不要解释"。
4. 识别结果直接进现有对话链路（`/api/chat`），**不新增一套逻辑**——这是 P0 就设计好的。
5. 验收：说"帮我查一下明天有几节课"，转写文本 ≥ 90% 字面正确，且能触发 `query_lessons`。

**TTS**

1. 默认 `browser`：前端 `speechSynthesis.speak(new SpeechSynthesisUtterance(text))`，`lang='zh-CN'`，选中 `zh-CN` 音色；0 成本、无网络。
2. `aliyun`：`POST /api/tts` 返回 mp3（base64 或直链），前端 `<audio>` 播放；单条回复 ≤ 200 字，避免长语音。
3. 验收：切换 `TTS_PROVIDER` 只改 `.env`，前端不用改代码。

### 5.2 W2 图片场景二：纸质资料拍照建档（1.5 人日）

**链路**：拍照 → 压缩矫正 → 多模态结构化抽取 → 字段校验 → **教练确认卡片** → 才写库。

1. 预处理：Pillow 读 EXIF 转正，长边压到 1600px，JPEG q=80（原图 4MB → 约 300KB，省 token 也省流量）。
2. 抽取：`qwen-vl-max` + JSON 输出，字段固定：
   ```json
   {"name":"","phone":"","address":"","license_type":"C1","note":"","confidence":0.0}
   ```
   给模型的约束写死在 prompt 里：读不出就留空，**不要猜**；`confidence` 是模型自评，<0.6 的字段前端标黄。
3. 校验：手机号 `^1[3-9]\d{9}$`；地址走 `geocode`，解析不出就让教练手改（不阻断流程）；重名学员提示"是否同一人"。
4. 脱敏：身份证号只存掩码 `110***********1234`；**默认不落原图**（`STORAGE_PROVIDER=none`），需要留证才开 OSS 且 7 天生命周期。
5. 接口：`POST /api/vision/extract-student` 返回草稿（不入库），`POST /api/students` 由教练确认后调用——沿用现有建档接口，不新增写路径。
6. 验收：3 张不同光照/角度的纸质表照片，姓名 + 手机号 100% 正确，地址能 geocode；错字段能手改后保存。

### 5.3 W3 学员时间偏好（1 人日）

1. 数据结构升级（兼容旧格式）：
   ```json
   {"mon":[{"start":"09:00","end":"12:00","kind":"ok|avoid|prefer"}]}
   ```
   旧格式 `["09:00","12:00"]` 读取时视为 `ok`，迁移 0005 做一次性转换（保留原字段名，避免大改）。
2. UI：学员详情页加"可练时间"周视图，点格子循环切换 空 → 想排 → 不排；手机端一行一天，纵向滚动。
3. 对话：工具 `update_student_preference`（写操作，走 approval），支持"周三晚上不行""周末只上午"→ 解析成区间；解析不确定时反问，不要默认覆盖全天。
4. 求解器：`ok` 为硬约束（时段外不可排），`avoid` 为软约束（罚 λ1/分钟），`prefer` 为奖励（−λ2/分钟）；
   目标 `min(总通勤分钟 + λ1·avoid 分钟 − λ2·prefer 分钟)`，λ 走配置。
5. 校验器加 **H9**：任何课程不得落在 `avoid` 区间——软约束也要可验证。
6. 验收：给某学员设"周三 18:00–22:00 不排"，重排 20 次课表，0 节落进去；validator 全绿。

### 5.4 W4 多教练 / 多资源（2.5 人日，最大的一块）

**范围先划死**：做"多档案 + 单点登录"，不做 SaaS 多租户（注册、邀请、计费都不做）。

1. `users` 表：`id / phone / password_hash(bcrypt) / role(coach|admin) / coach_id / is_active`。
2. 登录：`POST /api/auth/login` 返回 JWT（`pyjwt`，HS256，24h），后续请求 `Authorization: Bearer`；
   现有 `get_current_coach_id` 从 JWT 取，写死账号删掉；前端把 token 存 localStorage（已是这个形状），加 401 拦截跳登录。
3. `resources` 表：`id / coach_id / kind(car|venue) / name / plate`；`lessons.resource_id` 外键（可空，兼容旧数据）。
4. 冲突：现有 `lesson_service` 的时间重叠检查加一个资源维度——**同一 resource_id 同一时段只能一节课**；跨教练共用车辆时也成立。
5. 求解器：不做全局联合优化（8 个教练 × 7 天 × N 学员会直接把 CP-SAT 规模炸掉），改成**按教练分桶串行**：
   `POST /api/schedules/solve {coach_id, start, end}` → 内部对每个 coach 跑一次现有单教练模型，车辆在桶之间做贪心分配。
   文档里写清这是"扩展建模的第一版"，并给联合优化的接口预留（`mode=joint` 先返回 501）。
6. 数据权限：所有查询强制带 `coach_id`，越权返回 404 而不是 403（不泄露存在性）。
7. 验收：两个教练各自登录、各自排课、互相看不到对方学员；同一辆车排同一时段第二节课返回 409。

### 5.5 W5 对话测试集与评估（1.5 人日）

1. `backend/evals/cases.jsonl`，60 条，字段：
   ```json
   {"id":"L01","intent":"query_lessons","utterance":"我明天有几节课？",
    "history":[],"expect_tools":["query_lessons"],"forbid_tools":["create_lesson"],
    "expect_answer_contains":["节"],"expect_args":{"date":"2026-12-04"}}
   ```
   覆盖 8 类意图 × 5 条 + 20 条多轮/歧义（"后天那个学员"、"改到 5 点"缺日期）。
2. `backend/evals/run.py`：
   - `--record`：真调 LLM，把每步响应存 `evals/cassettes/<case_id>.json`；
   - `--replay`：读 cassette 回放，工具照常真执行（打到测试库），CI 用这个——**不烧钱、不 flaky**；
   - 输出 `report.json` + markdown：意图准确率、工具选择 P/R/F1、参数准确率、任务完成率、平均轮数、P95 延迟、token 成本。
3. CI：`.github/workflows/eval.yml`，`workflow_dispatch` + 每周一 09:00 cron，`--replay` 跑，artifact 上传报告；
   每周一次手动 `--record` 刷新 cassette（模型升级后 cassette 会过期，报告里标注录制日期）。
4. 门槛：意图准确率 ≥ 90%、写工具误触发 = 0（安全项，必须 0）、任务完成率 ≥ 85%；低于门槛 CI 红灯。
5. 验收：`python -m evals.run --replay` 一条命令出表；故意把某条 case 的 `expect_tools` 改错，CI 能变红。

### 5.6 W6 界面 + 容器化 + CI/CD（2 人日）

1. **界面**：P0 的 Vue 单页已满足"Web 界面"。P1 加：录音按钮、语音播放、偏好周视图、识别确认卡片、多教练切换（admin 才有）。
2. **小程序：建议不做，做 PWA**（`manifest.json` + Service Worker + 添加到主屏）。理由写进答辩：小程序要企业主体 + 备案域名 + HTTPS + 域名白名单，2 人日做不完，PWA 覆盖 90% 的"手机上像 App"的诉求。
   若必须做：微信 AppID、企业主体、已备案域名，成本另算 5 人日。
3. **镜像**：
   - `deploy/backend.Dockerfile`：`python:3.12-slim` + `uv sync --frozen` + `ffmpeg`，非 root 用户，`HEALTHCHECK` 打 `/api/health`；
   - `deploy/frontend.Dockerfile`：`node:20` 构建 → `nginx:alpine` 托管，`/api` 反代到 `api:8000`；
   - `deploy/docker-compose.prod.yml`：`db / api / web / caddy`，卷持久化 Postgres，`restart: unless-stopped`。
4. **迁移**：容器 entrypoint 先 `alembic upgrade head` 再起 uvicorn，避免"新代码打旧表"。
5. **CI/CD**：`ci.yml` 加 `docker/build-push-action` 推 GHCR（国内拉取慢就推阿里云 ACR）；`deploy` job 用 `appleboy/ssh-action` 在 main 分支成功后 `docker compose pull && up -d`。
6. **可观测**：`/api/health` 已有；加请求日志（带 request_id）、`/api/metrics` 暴露 QPS/延迟/错误率（Prometheus 文本格式即可，不引依赖）。
7. 验收：本地 `docker compose -f deploy/docker-compose.prod.yml up -d` 一把起全栈；push 到 main 后 5 分钟内公网地址自动更新。

---

## 6. 排期（单人，10 个工作日）

| 天 | 内容 | 当天可演示的东西 |
|---|---|---|
| D1 | W1 短信 Provider + 模板化 + 迁移 0005 | 真实手机收到排课短信 |
| D2 | W1 ASR（录音 → 转写 → 对话） | 按住说话，Agent 正确响应 |
| D3 | W1 TTS + 前端录音/播放 | 语音问答闭环 |
| D4 | W2 纸质建档 | 拍一张表，出学员卡片 |
| D5 | W3 时间偏好 + 求解器软约束 + H9 | 偏好生效、校验器全绿 |
| D6–D7 | W4 多教练/多资源 | 两个教练互不干扰 |
| D8 | W5 评估集 + runner + CI | 一张指标表 |
| D9 | W6 镜像 + compose | 一条命令起全栈 |
| D10 | W6 CI/CD + HTTPS + 回归 + 文档 | 公网域名可访问、push 自动发布 |

> 只有晚上做的话，按 ×2 估：约 3 周。**备案和短信签名必须在 D1 之前提交**，否则 D1 空转。

---

## 7. 成本（参考价，下单前以官网为准）

| 项 | 用量 | 估算 |
|---|---|---|
| 服务器 2C4G | 3 个月 | ¥210–360 |
| 域名 | 1 年 | ¥60–100 |
| ICP 备案 | — | 免费 |
| 短信 | 200 条 | ¥9（测试签名阶段 0 元） |
| ASR | 100 次 × 10s | ¥10–30 |
| TTS | 云端方案 500 条 | ¥15 以内；浏览器方案 0 元 |
| 视觉 OCR | 100 张 | ¥3–10 |
| 对话 LLM | 演示 + 评估 | ¥20 以内 |
| 地图 | 免费额度内 | 0 |
| **合计（首季度）** | | **约 ¥300–500** |

答辩前如果只做本地演示 + 一台最小服务器，可以压到 ¥150 以内。

---

## 8. 合规与风险

| 风险 | 影响 | 对策 |
|---|---|---|
| 短信签名审核不过 | P1-1 无法"真发" | 先用测试签名（绑定 5 个号）；代码两条路一致，签名过了只改 `.env` |
| 备案周期 | 没有域名 → 短信链接不可用、不能 HTTPS | 今天提交；期间用 `http://IP:8080` 演示，`PUBLIC_BASE_URL` 跟着改 |
| 个人信息（手机号/住址/身份证） | 法律风险 | 身份证只存掩码；原图默认不存；日志脱敏（手机号中间 4 位打码）；提供删除接口 |
| 录音 | 需告知 | 录音前弹一句"语音仅用于本次识别，不保存"；音频不落盘，转写后即丢 |
| 高德商用授权 | 免费额度仅限非商用/演示 | 答辩属演示；若真上线，走企业授权 |
| 多教练后数据越权 | 严重 | 所有查询强制 `coach_id` 过滤；越权返 404；补 3 条越权测试 |
| 求解器加软约束后变慢 | 排课超时 | 软约束用整数罚分、给 `max_time_in_seconds`；分桶求解控制规模 |
| 评估烧钱 / 结果漂移 | CI 红 | cassette 回放；`--record` 手动跑；报告标注录制日期 |

---

## 9. P1 验收清单（逐条可执行）

| # | 命令 / 操作 | 期望 |
|---|---|---|
| 1 | `.env` 里 `SMS_PROVIDER=aliyun`，跑 `python -m scripts.demo_notify` | 测试手机收到短信，链接可点，`notifications.channel='aliyun'` |
| 2 | 改回 `SMS_PROVIDER=mock` 重跑 | 控制台打印全文，行为与 P0 一致 |
| 3 | 页面上按住说话说"明天几节课" | 转写正确 → 回复课程列表 → 自动朗读 |
| 4 | 上传一张纸质学员表照片 | 出确认卡片（姓名/电话/地址/准驾），未确认不入库 |
| 5 | 给学员设"周三晚不排"，排一周课 | 0 节落在周三晚；validator H9 通过 |
| 6 | 两个教练分别登录 | 各看各的学员；同车同时段冲突返回 409 |
| 7 | `python -m evals.run --replay` | 输出指标表，写工具误触发 = 0 |
| 8 | 服务器 `docker compose -f deploy/docker-compose.prod.yml up -d` | `https://域名` 可打开，登录后全流程可用 |
| 9 | `git push` 到 main | Actions 绿 → 服务器 5 分钟内更新 |
| 10 | `pytest -q` | 全绿，且新增用例不依赖网络 |

---

## 10. 需要你拍板的 4 件事

> ① 已定：**短信保持 Mock**（真实通道只写实现与开关，不申请签名），其余 5 项照做，详见第 12 节。

1. **短信走哪条路**：只做测试签名（0 元、仅 5 个号、当天可用）还是等正式签名（要备案域名或营业执照）？
   → 建议：先测试签名跑通，正式签名并行提交。
2. **小程序还是 PWA**：小程序要多 5 人日 + 企业主体；PWA 2 人日搞定"装到桌面"。
   → 建议：PWA。
3. **多教练深度**：只做"多档案 + 单登录 + 数据隔离"，还是连注册/邀请/角色后台一起做？
   → 建议：只做前者，后者不写进 P1。
4. **评估是否允许 CI 每周调一次真模型**（约 ¥5/周）：允许的话报告更可信，不允许就只留手动 `--record`。
   → 建议：允许，但只跑 60 条。

---

## 11. 今天就能做的三件事

1. 买服务器 + 域名，**立刻提交 ICP 备案**（唯一的长周期项）。
2. 阿里云短信控制台：申请测试签名 + 测试模板，绑定你自己的手机号；建 RAM 子账号拿 AccessKey。
3. 本地把 `SMS_PROVIDER` 的接口改成模板参数化（半天），这样签名一过就能直接发，不用返工。

---

## 12. 变体：有服务器、不用域名（IP 直连）、短信保持 Mock

> 这是当前实际方案。对应第 10 节的决定：短信 = Mock（P1-1 只保留"可切换"的接口与实现骨架，不接真实通道）。
> 下面只列**剩下的 5 项**还要准备什么，以及一个必须先决策的技术坑（麦克风）。

### 12.1 不用准备的东西（明确砍掉）

| 项 | 为什么不用 |
|---|---|
| 域名 / ICP 备案 | 用 `http://服务器IP:8080` 直连 |
| 短信签名 / 模板 / RAM AccessKey | `SMS_PROVIDER=mock`，控制台打印 + 落库 |
| 企业资质 / 小程序 AppID | 界面走 Web（PWA 可选） |
| OSS | 场景二原图默认不落盘，`STORAGE_PROVIDER=none` |
| 高德商用授权 | 演示属非商用，免费额度够 |

### 12.2 还需要准备的（3 个必须 + 3 个可选）

| # | 项 | 具体动作 | 卡不卡进度 |
|---|---|---|---|
| 1 | **语音 Key（ASR/TTS）** | 二选一：① 阿里云百炼（复用现有 `VISION_API_KEY`，控制台「模型体验」验证 `qwen-audio-turbo`）；② **硅基流动**（新申请一个 Key，同时管 ASR + TTS，见 12.9）。两者都需要先跑一次冒烟验证 | **卡**：没这个语音只能是 Mock |
| 2 | **服务器 5 项配置** | 见 12.4，约 20 分钟 | **卡**：不配就上不了线 |
| 3 | **两个密钥** | `JWT_SECRET`（`openssl rand -hex 32` 生成）、`PUBLIC_BASE_URL=http://服务器IP:8080` | 不卡，5 分钟 |
| 4 | 部署 SSH 密钥 | `ssh-keygen -t ed25519`，公钥进服务器、私钥进 GitHub Secrets | 不卡（也可先手动 `git pull` 部署） |
| 5 | 第二个教练 + 车辆数据 | 姓名/手机号/密码；2 台车（车牌、车型）；1 个场地地址 | 不卡（W4 用，可先用假数据） |
| 6 | DeepSeek 余额 | ≥ ¥10，评估跑批用 | 不卡（W5 用） |

### 12.3 ⚠️ 无域名带来的唯一硬限制：麦克风需要 HTTPS

浏览器的 `getUserMedia` / `MediaRecorder` 只在**安全上下文**可用，而安全上下文 = `https://` 或 `localhost`。
`http://服务器IP:8080` **不是**安全上下文，点录音会直接被拒（`NotAllowedError` 或 `mediaDevices` 为 undefined）。

| 方案 | 成本 | 适用 | 说明 |
|---|---|---|---|
| **A. 双入口：麦克风 + 上传音频文件**（推荐） | 0 | 手机 + 电脑 | 前端做两个按钮：麦克风按钮在安全上下文下显示；另一个是「上传录音」，调系统录音机录完选文件。`<input type="file" accept="audio/*" capture>` 不需要安全上下文，手机浏览器直接调起录音机 |
| B. 语音演示放本机 | 0 | 答辩在电脑上 | `http://127.0.0.1:5173` 就是安全上下文，麦克风正常；服务器只演示文字/图片/排课 |
| C. 自签 HTTPS（Caddy `tls internal`） | 0，20 分钟 | 必须手机端按住说话 | 手机要装 Caddy 根证书并在 iOS「证书信任设置」里信任；换 IP 要重签 |
| D. 临时隧道（`cloudflared tunnel --url`） | 0 | 应急 | 给一个临时 `https://xxx.trycloudflare.com`，地址每次重启变，国内不稳 |

**结论**：按 A 做。代码里语音入口本来就设计成"音频文件 → 转写 → 走文字链路"，上传文件和麦克风录音在服务端是同一条路径，只是前端采集方式不同。这样 IP 直连部署不影响任何 P1 功能。

> 顺带影响：PWA「添加到主屏」也要求 HTTPS，所以 PWA 只在本机/自签环境验，服务器上不承诺安装能力。这是无域名的合理取舍，答辩时说一句即可。

### 12.4 服务器一次性配置（照抄，约 20 分钟）

```bash
# 1) 时区（必须，否则课程时间整体偏移 8 小时）
timedatectl set-timezone Asia/Shanghai && date

# 2) 装 Docker 与 ffmpeg（ASR 要把 webm 转 mp3）
curl -fsSL https://get.docker.com | sh
apt update && apt install -y ffmpeg
docker --version && docker compose version && ffmpeg -version | head -1

# 3) Docker 拉镜像加速（国内直连 Docker Hub 常失败）
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'EOF'
{ "registry-mirrors": ["https://docker.1ms.run", "https://docker.m.daocloud.io"] }
EOF
systemctl restart docker

# 4) 建目录（web 静态文件、Postgres 数据、备份）
mkdir -p /opt/coach/{web,data,backup}

# 5) 放行端口（云厂商安全组也要放行 8080，这一步只是本机防火墙）
ufw allow 22/tcp && ufw allow 8080/tcp && ufw --force enable

# 6) 验证（在你自己电脑上执行）
curl http://服务器IP:8080/api/health     # 部署后应返回 {"status":"ok","db":"ok"}
```

两个容易踩的点：
- **安全组和 ufw 是两层**，只开 ufw 不开安全组，外面依然连不上。
- 内存 4G 以下给 2G swap，否则 `docker compose build`（ortools 依赖较大）可能被 OOM 杀掉：
  `fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile`

### 12.5 部署链路：建议「服务器本地构建」而不是镜像仓库

无域名 + 国内网络的情况下，GHCR 拉取经常超时。两种走法：

| 走法 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| **A. 服务器本地 build**（推荐） | Actions 只跑测试；部署 job 里 `git pull && docker compose -f deploy/docker-compose.prod.yml up -d --build` | 不依赖镜像仓库，2C4G 构建约 4–6 分钟 | 服务器要有源码与 2G+ 空闲内存 |
| B. 镜像仓库 | Actions 推 GHCR/阿里云 ACR，服务器 pull | 回滚快 | GHCR 国内慢；ACR 要额外配置 |

`.env` 相应调整（相对第 3 节）：

```ini
APP_ENV=prod
PUBLIC_BASE_URL=http://服务器IP:8080     # 短信（Mock）里的链接就是它，浏览器直接能打开
FRONTEND_ORIGIN=http://服务器IP:8080
JWT_SECRET=<openssl rand -hex 32>

SMS_PROVIDER=mock                        # 不接真实通道，但 aliyun 实现照样写，靠这个开关切
ASR_PROVIDER=dashscope
ASR_API_KEY=<与 VISION_API_KEY 相同>
TTS_PROVIDER=browser                     # 前端 speechSynthesis，0 成本
STORAGE_PROVIDER=none
```

> 上线检查：把 `PUBLIC_BASE_URL` 写错成 `127.0.0.1` 是最常见的事故——Mock 短信打出来的确认链接在手机上会打不开。

### 12.6 各工作包在"无域名 + Mock 短信"下还要准备什么

| 工作包 | 额外准备 | 验收方式变化 |
|---|---|---|
| W1 短信 | 无。仍写 `aliyun.py` + 模板化接口 + 单测（打桩），只是不填 Key | `SMS_PROVIDER=mock` 下行为与 P0 一致；`aliyun` 用单测证明参数拼装正确 |
| W1 ASR | 百炼开通 + 一段 10 秒测试音频 | 服务器上用「上传录音」跑通；本机用麦克风跑通 |
| W1 TTS | 无 | Chrome/Edge 中文音色正常；Safari 需用户手势触发（点播放按钮） |
| W2 纸质建档 | **3–5 张真实纸质表照片**（驾驶证、报名表、手写便签），敏感处可打码。没有真实照片我可以用合成图，但真实照片才暴露 OCR 问题 | 手机拍照上传 → 确认卡片 → 入库 |
| W3 偏好 | 1 个决策：默认可练时段（建议工作日 09:00–21:00、周末 08:00–20:00）+ 偏好粒度（建议 30 分钟） | 与域名无关 |
| W4 多教练 | 第二个教练账号 + 2 台车 + 1 个场地 | 两个浏览器分别登录 |
| W5 评估 | DeepSeek 余额；`evals/cassettes/` 是否入库（建议入库，几百 KB） | CI 只跑回放，不需要 Key |
| W6 部署 | 12.4 的 6 条命令 + GitHub Secrets（`DEPLOY_KEY`、`DEPLOY_HOST`） | 验收改成 `http://IP:8080` 能登录、能跑完整闭环 |

### 12.7 更新后的成本

| 项 | 估算 |
|---|---|
| 服务器 | 已有，¥0 增量 |
| 域名 / 备案 / 短信 / OSS | ¥0 |
| ASR（100 次 × 10 秒） | ¥10–30 |
| 视觉 OCR（100 张） | ¥3–10 |
| 对话 + 评估 | ¥20 以内 |
| **合计** | **< ¥60** |

### 12.8 需要你给我 4 个信息，然后就能开工

1. 服务器：**IP、系统版本、CPU/内存、是否已装 Docker**、安全组是否已放行 8080。
2. GitHub 仓库地址（用于配 Actions 与 Secrets）。
3. W4 的数据：第二个教练（姓名/手机号/密码）+ 2 台车（车牌、车型）+ 1 个场地地址。
4. 语音答辩场景：**手机按住说话**，还是**电脑演示 + 手机看页面**？——决定要不要做 12.3 的 C 方案。

### 12.9 语音改用硅基流动：一个 Key 打通 ASR + TTS

> 状态：**已落地**（`app/providers/asr|tts/`、`/api/asr/*`、`/api/tts/*`，117 个测试全绿）。
> 现有 `.env` 里的 Key 本身就是硅基流动的（原来误填在 dashscope 域名下，已修正），所以 ASR/TTS 现在就是真跑。

**结论：可以，而且比百炼更省事。** 硅基流动把语音和文本放在同一个 OpenAI 风格的 `/v1` 下，同一个 Bearer Key 就能调 ASR、TTS，顺带还有视觉和文本模型。

| 能力 | 推荐模型 | 端点 | 返回 |
|---|---|---|---|
| ASR | `FunAudioLLM/SenseVoiceSmall` | `POST /v1/audio/transcriptions`（multipart） | `{"text": "..."}` |
| ASR 备选 | `TeleAI/TeleSpeechASR` | 同上 | 同上（电话音/方言可换） |
| TTS | `FunAudioLLM/CosyVoice2-0.5B` | `POST /v1/audio/speech`（JSON） | 二进制音频，支持 mp3 / opus / wav / pcm |
| TTS 备选 | `fishaudio/fish-speech-1.5` | 同上 | 音色更全（alex / anna / bella …） |
| 视觉 | `Qwen/Qwen2-VL-72B-Instruct`、`GLM-4.1V-9B-Thinking` | `/v1/chat/completions` | 可替代 qwen-vl-max |
| 文本 | `deepseek-ai/DeepSeek-V3` 等 | `/v1/chat/completions` | 可替代 DeepSeek 官方 |

> 依据：[转写接口](https://docs.siliconflow.com/cn/api-reference/audio/create-audio-transcriptions)、[合成接口](https://docs.siliconflow.com/cn/api-reference/audio/create-speech)、[视觉模型](https://docs.siliconflow.com/cn/userguide/capabilities/vision)。

`.env` 只需一个 Key：

```ini
SILICONFLOW_API_KEY=sk-...
ASR_PROVIDER=siliconflow
ASR_BASE_URL=https://api.siliconflow.cn/v1
ASR_MODEL=FunAudioLLM/SenseVoiceSmall
TTS_PROVIDER=siliconflow
TTS_BASE_URL=https://api.siliconflow.cn/v1
TTS_MODEL=FunAudioLLM/CosyVoice2-0.5B
TTS_VOICE=FunAudioLLM/CosyVoice2-0.5B:anna
```

**先冒烟，再写代码**（下面两条命令能跑通，1 小时的接入就不会翻车）：

```bash
# 1) ASR：准备一段 10 秒 mp3
curl -s https://api.siliconflow.cn/v1/audio/transcriptions \
  -H "Authorization: Bearer $KEY" \
  -F model=FunAudioLLM/SenseVoiceSmall \
  -F file=@test.mp3
# 期望：{"text":"帮我查一下明天有几节课"}

# 2) TTS：存成 mp3 听一下
curl -s https://api.siliconflow.cn/v1/audio/speech \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"model":"FunAudioLLM/CosyVoice2-0.5B","input":"明天上午九点，望京SOHO，两节课。","voice":"FunAudioLLM/CosyVoice2-0.5B:anna","response_format":"mp3"}' \
  -o tts.mp3
```

四个坑：

1. **域名别混**：国内控制台签发的 Key 走 `api.siliconflow.cn`，文档站 `docs.siliconflow.com` 是国际站，两个站账号体系独立、Key 不互通。
2. **音频格式**：转写接口对浏览器录的 `webm/opus` 不一定认，先 `ffmpeg -i in.webm -ar 16000 -ac 1 out.mp3`（服务器已装 ffmpeg）；手机上传的 m4a/mp3 一般直接可用。
3. **SenseVoice 不带标点**：短指令（"明天几节课"）没影响；长句会连成一片，提示词里让下游模型自己断句。
4. **音色必须带模型前缀**：写 `anna` 会 400，要写 `FunAudioLLM/CosyVoice2-0.5B:anna`。

选型对比：

| 维度 | 百炼 qwen-audio | 硅基流动 SenseVoiceSmall |
|---|---|---|
| Key 数量 | 复用视觉 Key（0 新增） | 新增 1 个，ASR + TTS 共用 |
| 中文准确率 | 很高 | 高（日常指令足够） |
| 标点/改写 | 有 | 无 |
| 价格 | 中 | 低 |
| 稳定性 | 大厂 SLA | 够用，偶发 503/429 需重试 |

**建议组合**：ASR + TTS 用硅基流动（1 个 Key）；文本继续 DeepSeek 官方（tool calling 已调好，不折腾）；视觉先用现有百炼 `qwen-vl-max`（中文纸质表单更稳），若想只留 1 个 Key，再拿 `Qwen2-VL-72B` 做 A/B 换过去。

代码改动只有 3 个文件（`providers/asr/siliconflow.py`、`providers/tts/siliconflow.py`、`config.py` 加字段），Provider 工厂按 `ASR_PROVIDER` / `TTS_PROVIDER` 切，Mock 保留 —— 断网答辩仍能跑。

### 12.10 模型广场里那 9 个语音模型怎么选

我们的场景很窄：**教练对着手机说 5–30 秒中文短指令**（"明天几节课""把小王改到周四下午""这周给我排一下"），
单说话人、可能有车内/路边噪声、下游还有 LLM 兜底理解。所以选型只看三条：**中文短句准不准、快不快、便不便宜**，多语言、说话人分离、情感识别全是无关项。

| 模型 | 类型 | 要不要 | 理由 |
|---|---|---|---|
| **FunAudioLLM/SenseVoiceSmall** | ASR | ✅ **默认** | 234M 小模型，中文短句稳、延迟低、价格最低；纯转写不改写 |
| **XingChenAGI/XingChenASR-V3.2-Ultra** | ASR | ⭕ 备选 | 官方标"中英 + 60 种方言混合、工业级降噪"，噪声大/带口音时换它 |
| Qwen/Qwen3-ASR-1.7B | ASR | 🔬 A/B | 新模型、52 语言，1.7B 比 SenseVoice 大一个量级，延迟可能翻倍；只有前两个都不满意才试 |
| XingChenAGI/Xing-Audio4.0-ASR-Preview | ASR | ❌ | **仅支持英文** |
| XingChenAGI/XingChenASR-Diarize-V3.0 | ASR | ❌ | 说话人分离（会议场景），我们只有一个说话人，白花钱 |
| XingChenAGI/XingChenGSR-V1.0 | ASR | ⚠️ 慎用 | 生成式识别会"语义改写"，把"周三晚上不排"改写成更通顺的话——排课指令一个字都不能变 |
| **FunAudioLLM/CosyVoice2-0.5B** | TTS | ✅ **默认** | 中文自然、0.5B 快，`mp3` 直出，前端 `<audio>` 就能播 |
| fnlp/MOSS-TTSD-v0.5 | TTS | ❌ | 双人对话剧本合成（播客场景），我们只需要单声道播报 |
| FunAudioLLM/SenseVoiceSmall 旁的 fish-speech-1.5 | TTS | ⭕ 备选 | 音色多（alex/anna/bella…），CosyVoice 音色不合口味时换 |

一句话：**ASR 用 SenseVoiceSmall，TTS 用 CosyVoice2-0.5B，其余不看**；噪声场景排课老出错再升 Ultra。

**别只看榜单，用你自己的 20 条录音做 A/B**（半天，结论比官方描述可靠得多）：

1. 录 20 条，覆盖真实分布：安静室内 6 条、车内 6 条、路边 6 条，另 2 条故意带口音/方言；
   内容要包含最容易错的**人名、小区名、时间表达、车牌号**（"望京SOHO""周三晚上七点半""京A12345"）。
2. 每个模型跑一遍，记四个数：**字错误率 CER**、**下游意图命中率**（转写文本喂给 Agent，工具是否调对）、
   **P50/P95 延迟**、**单次成本**。
3. 判决标准：CER < 10% 且意图命中率 ≥ 90% 就够用，取最便宜的那个；两个都过就选快的。
4. 把模型名放 `.env`（`ASR_MODEL=`），换模型不改一行代码；A/B 结果回填到 W5 的评估报告里，答辩正好能讲。


