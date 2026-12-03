# 接口契约

> 状态：`✅ 已实现`（Day 2）/ `🔜 计划`（Day 3-6）。
> 权威定义以 `/docs`（FastAPI 自动生成的 OpenAPI）为准，本文解释**语义与错误码**，那些是 OpenAPI 表达不出来的东西。

Base URL：`http://127.0.0.1:8000`（开发时前端走 Vite 代理 → `localhost:5173/api/...`）
鉴权：P0 单教练，暂不校验身份；Day 7 上线前换成 JWT（`Authorization: Bearer <token>`）。
写操作：建议带 `Idempotency-Key: <uuid>`，防止 Agent 重试造成重复建档 / 重复发短信。

## 统一错误体

```jsonc
{
  "code": "CONFLICT",                     // 机器可读，前端按它分支
  "message": "通勤时间不足：与 09:00-10:00（李明）之间需要 58 分钟（含缓冲），实际只有 5 分钟",
  "details": {                            // 可选，结构化上下文
    "conflict_type": "travel_buffer",
    "conflict_lesson_id": 12,
    "required_minutes": 58,
    "actual_minutes": 5
  }
}
```

| HTTP | code | 何时出现 |
|---|---|---|
| 422 | `VALIDATION_ERROR` | 手机号格式错、时长不在 60/90/120、起止时间与时长矛盾、字段类型错 |
| 409 | `CONFLICT` | 手机号重复、时间重叠、通勤不足、状态不允许（如删已完成课程） |
| 404 | `NOT_FOUND` | 学员 / 课程不存在（含"不属于当前教练"，不区分，避免探测） |
| 503 | `MAP_SERVICE_UNAVAILABLE` | 高德超时 / 配额超限 / Key 无效 / 地址解析不出。`details.infocode` 给运维定位（10003 配额、10009 Key 类型、20003 地址解析失败） |

---

## 学员

### `POST /api/students` ✅

建档。姓名、手机号、地址必填；手机号 `^1[3-9]\d{9}$`；同一教练下手机号唯一。

```jsonc
// 请求
{"name": "李明", "phone": "13800138001", "address": "北京市朝阳区望京西园三区",
 "purchased_minutes": 360, "preferred_duration": 60,
 "time_preference_hard": "仅周一、周三、周五可上课，08:00-18:00",
 "time_preference_soft": "最好下午 14:00 以后", "note": "刚拿驾照"}

// 201 响应（节选）
{"id": 7, "status": "active", "driving_minutes": 0, "work_minutes": 0,
 "lng": 116.4815, "lat": 39.9964}
```

行为说明：
- 经纬度不传时由服务端 geocode（地址必填正是为了这个），**不会留空**——留空会让通勤校验静默失效。
- `preferred_duration` 只能是 60/90/120。
- 重名允许，靠 `id` 区分。

### `GET /api/students` ✅

`?q=` 姓名模糊或手机号精确；`?status=active|paused|graduated|deleted`；`limit`（默认 50）/ `offset`。

### `GET /api/students/{id}` ✅

返回完整档案，含 `driving_minutes` / `work_minutes` 两个累计值。

### `PATCH /api/students/{id}` ✅

可改：`name / phone / address / city / preferred_duration / time_preference_hard / time_preference_soft / note`。
**不可改**：`driving_minutes`、`work_minutes`（课时只能走课程完成或 `adjust-minutes`）、`status`（走下面的状态接口）。传了会 422。
改 `address` 时会自动重新 geocode。

### `PATCH /api/students/{id}/status` ✅

```jsonc
{"status": "paused"}
```

合法迁移：`active ↔ paused`、`active/paused → graduated`、`graduated → active`（复训）、任意 → `deleted`（软删）、`deleted → active`（恢复）。
`graduated → paused` 拒绝（先去复训）。重复设置同一状态返回 200（幂等）。

### `POST /api/students/{id}/adjust-minutes` ✅

教练手工修正课时，**必须写原因**，会落 `audit_logs`。

```jsonc
{"driving_delta": 30, "work_delta": 0, "reason": "上次课忘记标记完成"}
```

调整后不能为负（422）。

---

## 课程

### `POST /api/lessons` ✅

```jsonc
// 授课
{"student_id": 7, "type": "lesson",
 "start_at": "2026-12-02T08:00:00+08:00", "end_at": "2026-12-02T09:00:00+08:00",
 "duration_minutes": 60}

// 个人事务（无学员）
{"type": "event", "start_at": "2026-12-02T12:00:00+08:00",
 "end_at": "2026-12-02T13:00:00+08:00", "duration_minutes": 60, "address": "望京SOHO"}
```

校验顺序（任何一步失败都不写库）：
1. `duration_minutes ∈ {60,90,120}` 且 `== end_at - start_at`，且 `end_at > start_at`；
2. `type=lesson` 必须有学员，且学员 `status=active`（H1）；
3. 冲突校验：同一天内任一时段不重叠（H2）+ 相邻课留足地图驾车时间（H5），个人事务不产生通勤约束。

> 时间必须带时区（`+08:00`）。不带时区按北京时间处理。

### `GET /api/lessons` ✅

`?date=2026-12-02`、`?student_id=7`、`?status=pending`、`limit/offset`。按 `start_at` 升序，供日历与"我明天有几节课"使用。

### `PATCH /api/lessons/{id}` ✅

可改：`start_at / end_at / duration_minutes / address / lng / lat / student_id / type`。
- 改完重新跑完整冲突校验（排除自身）；
- **已确认**的课改了时间或地点 → 状态自动回退 `pending`，并生成一条 `pending` 通知；
- `completed` / `cancelled` 的课不可改（409）。

### `POST /api/lessons/{id}/confirm` ✅

模拟学员回执（Day 6 由短信回调 / 确认链接调用同一个 service）。幂等。

### `POST /api/lessons/{id}/complete` ✅

标记完成并累计课时（按 design.md D-1：`lesson` → 学员驾驶课时；`event` 有学员 → 该学员工作课时；`event` 无学员 → 教练工作课时）。**重复调用不重复累计**。

### `DELETE /api/lessons/{id}?force=` ✅

软删为 `cancelled`。
- 未确认：直接删；
- 已确认：必须 `force=true`，否则 409 且 `details.requires_confirmation = true`（前端据此弹二次确认）；
- 已完成：409，不可删。

---

## 排课 🔜（Day 4）

### `POST /api/schedules/solve`

```jsonc
{"start_date": "2026-12-07", "end_date": "2026-12-13",
 "student_ids": [7, 8, 9], "config": {"weekly_freq": 1, "daily_max_minutes": 480}}
```

响应：`{"schedule_id": 1, "status": "solved", "objective_value": 132, "total_travel_minutes": 132, "days": [...]}`；
无解时 200 + `{"status": "infeasible", "infeasible_students": [{"student": "张伟", "reason": "..."}]}`。

### `POST /api/schedules/{id}/confirm` 🔜

教练确认方案 → 落 `lessons` + 生成待发通知。**确认之前不得发送任何通知**。

---

## 通知与确认 🔜（Day 6）

### `POST /api/notifications/send` 🔜
批量发送（Mock 打印 + 写表），带重试与状态记录。

### `POST /api/notifications/mock-receipt` 🔜
模拟学员回执：`{"lesson_id": 12, "action": "confirm"}` → 回写课程状态为 `student 已确认`。

### `GET /confirm/{token}` 🔜
学员确认页（公开接口，签名 token，一次性）。token 失效 → 400 + 提示联系教练。

---

## 对话 ✅（Day 5）

### `POST /api/chat`

```jsonc
// 请求（thread_id 可省略，省略则新建会话）
{"message": "我明天有几节课？", "thread_id": "1:abc123"}

// 正常回复
{"thread_id": "1:abc123", "status": "replied",
 "reply": "明天（12-04，周五）共有 2 节课：…", "tool_calls": []}

// 写操作需要确认（此时工具尚未执行）
{"thread_id": "1:abc123", "status": "confirm_required", "reply": null,
 "interrupt": {"type": "confirm_required",
               "summary": [{"tool": "create_lesson",
                            "arguments": {"student_id": 2, "start_at": "2026-12-10 09:00",
                                          "end_at": "2026-12-10 10:00", "duration_minutes": 60}}]}}
```

### `POST /api/chat/resume` ✅

```jsonc
{"thread_id": "1:abc123", "decision": "yes"}   // yes 执行 / no 取消
```

确认状态存在 LangGraph checkpointer 里，`AGENT_CHECKPOINTER=postgres` 时刷新页面、重启服务都还能续上。

---

## 健康检查

### `GET /api/health` ✅

`{"status": "ok", "db": "ok"}`；数据库不可达返回 503 `{"status": "degraded", "db": "down"}`，供容器 healthcheck 与云监控使用。
