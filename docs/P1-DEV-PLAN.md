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
