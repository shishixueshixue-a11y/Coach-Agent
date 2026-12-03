# Day 6 · 短信通知与确认闭环 + 多模态入口 开发文档（M7/M8）

> 上游依据：实施计划 §M7 / §M8 · 手册 §短信通知与确认闭环 · §对话式交互（语音/图片）

**Goal:** 打通「教练确认课表 → 批量发通知（Mock）→ 学员回执/点链接 → 课程变"学生已确认"」这条闭环；
同时把图片地址识别（场景一）与语音入口做出来（模型可 Mock）。

**手册 Day 6 目标：** 通知确认与多模态（短信 Mock、确认回写、语音与图片入口）
**手册 Day 6 自检问题：**「排课到确认的端到端闭环能否演示？」

## 0. 开工前检查

| 项 | 现状 | 结论 |
|---|---|---|
| `notifications` 表 | ✅ 0 行，结构齐全（含 `confirm_token`、`retry_count`） | 直接用 |
| 排课结果 | ✅ `schedules.result` 里有按天课表 | 确认时据此生成 lessons |
| `VISION_API_KEY` | ✅ 已填（51 位） | 但见下方风险 |
| `VISION_MODEL` | ⚠️ `.env` 里是 `Qwen/Qwen3.8-27B`，不是 dashscope 视觉模型名 | **视觉默认走 Mock**，真实调用留开关 |
| dashscope 端点 | ❌ 当前 SSL EOF（沙箱网络） | 同上 |
| `itsdangerous` | ✅ 已装 | 用于签名确认链接 |

**决策**：视觉按手册"入口必做、模型可 Mock"实现——`VISION_PROVIDER=mock` 默认；`qwen` 实现写好但不在本轮强验证。
这样"图片 → 地址 → 建档"的链路是可演示的，只是识别结果来自 Mock。

## 进度（2026-12-03）

| 任务 | 状态 | 说明 |
|---|---|---|
| D6-1 短信 Provider | ✅ | Mock 打印 + 写库；阿里云明确报 P1 |
| D6-2 签名 token | ✅ | itsdangerous，7 天；过期/篡改有可读错误 |
| D6-3 排课确认 | ✅ | 生成 lessons + 通知；求解阶段不发 |
| D6-4 确认页 | ✅ | `GET/POST /confirm/{token}`，一次性 |
| D6-5 模拟回执 | ✅ | `POST /api/notifications/mock-receipt` |
| D6-6 重试与失败记录 | ✅ | 1s/5s/30s；`retry_count = 尝试次数 − 1` |
| D6-7 图片入口 | ✅ | `POST /api/vision/extract-address`（Mock 识别 + 真实 geocode） |
| D6-8 语音入口 | ✅ | `POST /api/asr/transcribe`（Mock） |
| D6-9 端到端脚本 | ✅ | `demo_notify`：3 节课程 / 3 条通知 / 1 条回执 |
| D6-10 文档与提交 | ✅ | design §8.1、api.md、README、notes §8 |

**当前测试：95 passed**（Day 5 的 86 + 通知与确认 9）。
**遗留**：视觉真实模型未验证（模型名与端点问题），`VISION_PROVIDER=mock` 为默认。

## 1. 闭环设计

```text
排课求解（Day 4）→ schedules 表（未生成课程）
      ↓ 教练确认
POST /api/schedules/{id}/confirm
      ↓ 生成 lessons（status=pending, source=schedule）
      ↓ 逐节创建 notifications（pending）并发送（Mock 打印 + 落库）
GET /confirm/{token}  ← 短信里的链接（7 天有效、一次性）
      ↓ 学员点"确认"
lesson.status = student已确认；notification.confirmed_at = now
```

**另提供**：`POST /api/notifications/mock-receipt`（模拟回执），手册要求的"模拟回执的命令或接口"。

## 2. 关键规则

| 规则 | 说明 |
|---|---|
| 教练确认前不发通知 | 只有 `/schedules/{id}/confirm` 会触发发送；求解本身不发 |
| 一节课多条通知 | 改课重发会新增记录，不覆盖历史 |
| 发送失败要重试 | 最多 3 次（1s/5s/30s 退避），`retry_count` 累加，最终 `failed` |
| token 一次性 | 确认后置 `confirmed_at`，再次访问提示"已确认过" |
| token 过期 | 7 天；过期提示联系教练 |
| 已确认课程改期 | 回退 `pending` + 生成新通知（Day 2 已实现） |

## 3. Provider 抽象

```python
class SmsProvider(Protocol):
    def send(self, phone: str, content: str) -> SendResult: ...
```

- `MockSmsProvider`：打印到控制台 + 返回 `provider_msg_id="mock-<uuid>"`；
- `AliyunSmsProvider`：占位类，缺 Key 时抛明确错误（P1 再接）；
- 由 `SMS_PROVIDER` 切换，业务层不感知。

视觉同理：`VisionProvider.extract_address(image_bytes) -> str`，`mock` 返回固定地址，`qwen` 走 dashscope。

## 4. 任务清单

| # | 任务 | 验收 |
|---|---|---|
| D6-1 | `providers/sms`（base/mock/factory） | 发一条 → 控制台有输出 + `notifications` 多一行 |
| D6-2 | 签名 token（itsdangerous，7 天） | 过期/篡改都返回明确错误 |
| D6-3 | `POST /api/schedules/{id}/confirm` | 生成 lessons + 通知，课程与通知数量对得上 |
| D6-4 | `GET/POST /confirm/{token}` | 学员点确认 → 状态变 `confirmed`，页面提示成功 |
| D6-5 | `POST /api/notifications/mock-receipt` | 不回链接也能模拟回执 |
| D6-6 | 发送重试与失败记录 | 假 provider 抛错 2 次后成功；3 次都错则 `failed` |
| D6-7 | `providers/vision` + `POST /api/vision/extract-address` | 上传图片 → 返回地址 + 经纬度（Mock） |
| D6-8 | 语音入口 Mock：`POST /api/asr/transcribe` | 上传音频 → 返回文本 + `provider=mock` |
| D6-9 | `scripts/demo_notify.py` 端到端 | 排课 → 确认 → 发通知 → 回执 → 状态确认 |
| D6-10 | 文档与提交 | api.md / design.md / notes / 清单 |

## 5. 风险

| 风险 | 对策 |
|---|---|
| token 被枚举 | itsdangerous 签名 + 有效期；不暴露 lesson_id 明文给外部 |
| 重复点击确认 | 幂等：已确认直接返回成功 |
| 确认页被爬 | 只在 token 有效时返回课程信息，且不含手机号全量 |
| 视觉模型不可用 | 默认 Mock；`VISION_PROVIDER=qwen` 时失败返回 503 明确原因 |
| 一次发几十条短信 | 批量发送逐条记录状态，单条失败不影响其他 |

## 6. 完成定义

1. `demo_notify.py` 一条命令跑完"排课确认 → 通知 → 回执 → 状态确认"；
2. 通知表能看出每次发送的状态与重试次数；
3. 确认链接过期/重复访问有可读提示；
4. 图片上传能拿到地址并用于建档（Mock 识别）；
5. 测试覆盖：发送/重试/回执/确认页/视觉 Mock；
6. 文档与提交。
