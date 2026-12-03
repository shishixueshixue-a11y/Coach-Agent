# Day 5 · LangGraph Agent 编排 开发文档（M6）

> 上游依据：实施计划 §M6 · 手册 §对话式交互 · [design.md §6](../../design.md) · [dialogue-cases.md](../../dialogue-cases.md)

**Goal:** 让教练用一句话驱动全部业务操作（建档/查档/建课/改课/排课），写操作必须先复述并等确认；
刷新页面、服务重启后能继续未完成的确认。

**手册 Day 5 目标：** LangGraph 状态图、工具接入、多轮对话、确认节点
**手册 Day 5 自检问题：**「对话能否驱动全部业务操作，而不是只能脚本调用？」

## 0. 开工前检查

| 项 | 现状 | 处理 |
|---|---|---|
| DeepSeek Key / 模型 | ✅ 可用模型：`deepseek-flash`、`deepseek-v4-pro`；`.env` 配置的是前者 | 无需改动 |
| 业务能力 | ✅ 学员/课程 CRUD、冲突校验、排课求解都已实现 | 直接封装成工具 |
| `agent/` 目录 | 空 | 本次填充 |
| 依赖 | ✅ 已装 langgraph / langchain-openai / langgraph-checkpoint-postgres | — |

## 进度（2026-12-03）

| 任务 | 状态 | 说明 |
|---|---|---|
| D5-1 LLM 客户端 | ✅ | DeepSeek，base_url 自动补 `/v1`，temperature=0 |
| D5-2 工具集（8 个） | ✅ | 6 写 + 2 读；失败返回 JSON，不抛异常 |
| D5-3 图结构 | ✅ | supervisor + 3 专家 + approval + tools |
| D5-4 检查点 | ✅ | 默认 memory；`AGENT_CHECKPOINTER=postgres` 可切 Postgres |
| D5-5 接口 | ✅ | `POST /api/chat`、`POST /api/chat/resume` |
| D5-6 Demo 脚本 | ✅ | `scripts/demo_agent`（交互 / 单轮 / 续会话） |
| D5-7 用例回归 | ⚠️ 部分 | 已覆盖：多轮上下文、写前确认、只读不打断、闲聊；20 条全量回归留 Day 6 |
| D5-8 文档与提交 | ✅ | design §6.3、api.md、README、notes §6 |

**当前测试：86 passed**（Day 4 的 77 + Agent 工具/图 9）。

## 1. 关键决策（已拍板）

| 决策 | 选择 | 理由 |
|---|---|---|
| 工具怎么调业务 | **直接调 service**，不走自己的 HTTP | 同一个事务边界；不绕鉴权；Agent 与 API 共用一套规则 |
| 多 Agent 分工 | **supervisor + 3 个专家**（学员 / 课程 / 排课） | 手册要求"体现分工设计"；每个专家只拿到自己域的工具，减少误调用 |
| 确认机制 | 写操作在工具执行前 `interrupt()` | 手册：所有写操作先复述要点请教练确认 |
| 检查点 | 运行时 Postgres（断点恢复），测试用 MemorySaver | 刷新页面/重启服务后确认状态不丢 |
| 流式输出 | Day 5 返回完整 JSON；SSE 留到 Day 6 | 先保证正确性，再上流式，避免一次引入两层复杂度 |

## 2. 工具清单

| 工具 | 类型 | 作用 | 底层 |
|---|---|---|---|
| `search_students` | 读 | 按姓名/手机号/状态查学员 | `StudentService.search` |
| `create_student` | **写** | 建档（缺字段时返回"需要补充什么"） | `StudentService.create` |
| `change_student_status` | **写** | 活跃/暂停/毕业切换 | `StudentService.change_status` |
| `list_lessons` | 读 | 按日期/学员查课表 | `LessonService.search` |
| `create_lesson` | **写** | 建课（时长档位 + 冲突校验） | `LessonService.create` |
| `reschedule_lesson` | **写** | 改时间/地点（已确认自动回退待确认） | `LessonService.update` |
| `cancel_lesson` | **写** | 删课（已确认需二次确认） | `LessonService.delete` |
| `solve_schedule` | **写** | 排课（只写 schedules，不生成 lessons） | `scheduling.service.solve_and_persist` |

写工具必须能被前端识别：统一前缀 `WRITE_TOOLS` 集合，approval 节点据此决定是否 `interrupt()`。

## 3. 图结构

```text
START → supervisor ─┬─ student_agent ─┐
                    ├─ lesson_agent  ─┼→ approval ─┬→ tools →（回到同一个专家）
                    └─ schedule_agent┘             └→ END（教练取消）
```

- `supervisor`：一次 LLM 分类（student / lesson / schedule / chitchat），只输出路由标签，不碰数据。
- 专家节点：绑定各自工具子集，产出 `AIMessage`（可能带 `tool_calls`）。
- `approval`：如果最后一条消息里有写工具调用 → `interrupt({"type": "confirm_required", ...})`；
  教练回 `yes` 才进 `tools`，回 `no` 则给每个 tool_call 补一条"已取消"的 ToolMessage 并结束本轮。
- 只读工具不打断，直接执行。

## 4. 状态与检查点

```python
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    coach_id: int
    route: str          # supervisor 的结果
    approved: bool      # approval 的结论
```

`thread_id = f"{coach_id}:{conversation_id}"`；checkpointer 表由 `PostgresSaver.setup()` 自动建。

## 5. 任务清单

| # | 任务 | 验收 |
|---|---|---|
| D5-1 | `app/agent/llm.py`：ChatOpenAI 指向 DeepSeek，base_url 自动补 `/v1` | 一次真实对话返回文本 |
| D5-2 | `app/agent/tools.py`：8 个工具 + `WRITE_TOOLS` | 工具单测：建档/查档/建课各 1 条 |
| D5-3 | `app/agent/graph.py`：supervisor + 3 专家 + approval + tools | 图能编译；路由单测 |
| D5-4 | 检查点：Memory（测试）/ Postgres（运行） | 同一 thread 二轮对话能带上下文 |
| D5-5 | `POST /api/chat`、`POST /api/chat/resume` | curl 能拿到 confirm_required 并 resume |
| D5-6 | `scripts/demo_agent.py` 多轮演示 | 建档 → 建课 → 查课 全流程 |
| D5-7 | 20 条用例回归（`docs/dialogue-cases.md`） | 至少覆盖工具命中与确认纪律 |
| D5-8 | 文档 + 提交 | 两个提交 |

## 6. 风险与坑

| 风险 | 对策 |
|---|---|
| 模型幻觉参数（编日期/编学员 id） | 工具内强制校验；找不到学员就返回候选，不猜 |
| 写操作绕过确认 | `approval` 节点是**唯一**能进 tools 的入口，用图结构保证而不是靠 prompt |
| `interrupt()` 必须配 checkpointer | 没有 checkpointer 会直接报错；测试统一传 MemorySaver |
| DeepSeek 不支持某些 tool 参数 | 只用基础 `tools` 调用；`tool_choice` 保持默认 |
| 长对话 token 爆 | 只保留最近 N 轮 + 摘要（Day 6 再做，先记录） |
| 真实调用烧钱 | 测试全部用假模型；只有 demo 脚本走真实 API |

## 7. 完成定义

1. 一句话"帮我给李明建个档…"能走到确认卡片，确认后落库；
2. "我明天有几节课"只读，不打断，直接回答；
3. 同一 thread 第二轮能听懂"那节课""他"；
4. 服务重启后（Postgres 检查点）未完成的确认还能 continue；
5. 测试全绿（工具 + 图 + 确认纪律），demo 脚本可演示。
