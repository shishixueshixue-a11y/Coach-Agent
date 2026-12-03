# Day 3 · 地图服务接入 开发文档（M4）

> **For agentic workers:** 按任务顺序执行，每项勾掉 `- [ ]`。任务粒度 = 一个可独立验收的提交。
> 上游依据：[实施计划 M4](2026-11-30-coach-agent-project-plan.md) · 前置：[Day 1–2 清单](2026-12-01-day1-day2-checklist.md)

**Goal:** 把通勤时间从「直线估算」换成**高德真实驾车时间**，并用两级缓存把配额消耗与延迟压下去，让"任意两地址可查、重复调用命中缓存"成立。

**手册 Day 3 目标：** 地图服务接入（地理编码、驾车时间矩阵、缓存层）
**手册 Day 3 自检问题：**「任意两地址能否查到驾车时间？重复调用是否走缓存？」——本文件所有验收都围绕这一句。

**Architecture:** `services → get_map_provider() → CachedMapProvider(AmapProvider)`；缓存 = 进程内 dict（快）+ `map_cache` 表（持久、跨进程）。业务层只认 `MapProvider` Protocol，Day 2 的冲突校验代码一行不改。

**Tech Stack:** httpx（同步 Client）· 高德 Web 服务 v3（geocode / distance）· PostgreSQL JSONB 缓存表 · pytest + `httpx.MockTransport`。

**Spec:** `F:\Agent 项目实战｜陪练教练智能助手.md` · [design.md](../../design.md) §8 · [api.md](../../api.md)

## Global Constraints

- **缓冲只加一次**：`travel_minutes` 返回值已含 10 分钟冗余，`lesson_service` 与 `scheduling` 都不许再加。
- **不静默降级**：`MAP_PROVIDER=amap` 但 Key 缺失/实现缺失 → 抛带操作指引的异常，绝不悄悄用 Mock 的数字。
- **缓存键带版本**：`{provider}:v1:{kind}:...`；改公式或换供应商必须 bump `v1`。
- **测试永不联网**：所有 provider 测试用 `httpx.MockTransport`；`tests/conftest.py` 已把 `MAP_PROVIDER` 钉成 `mock`。
- **坐标统一 GCJ-02**：与高德一致；不要混入 WGS-84。

---

## 1. 进度快照（2026-12-03）

| 任务 | 状态 | 说明 |
|---|---|---|
| D3-1 Key 就位 | ✅ | 实测 `status=1`，望京SOHO → `116.470293,39.996171` |
| D3-2 `AmapProvider` | ✅ | geocode + distance，5s 超时 / 2 次重试，8 条契约测试 |
| D3-3 错误映射 | ✅ | `infocode` → 中文原因；API 层兜底成 503 `MAP_SERVICE_UNAVAILABLE` |
| D3-4 两级缓存 | ✅ | `kind` 约束经迁移 `0002` 修正；store 不再吞 IntegrityError |
| D3-5 `warm_matrix` 预热 | ✅ | 21 对：首次 42.4s / 二次 0.17s、21 全命中 |
| D3-6 provider 单元测试 | ✅ | MockTransport，8 条，不联网 |
| D3-7 缓存单元测试 | ✅ | 6 条（含 DB 往返 + 非法 kind 回归） |
| D3-8 真实 Key 端到端验证 | ✅ | `demo_crud` 分钟数来自高德（58 → 41），13 项全过 |
| D3-9 坐标回填 | ✅ | 7 个点全回填；发现并修正通州地址解析错误（偏 14.5 km） |
| D3-10 运维脚本 + 文档 | ✅ | `clear_map_cache`、notes.md、design §8、api.md、README |

**当前测试：62 passed, 0 failed**（Day 2 的 47 条 + 地图/缓存 15 条）。

---

## 2. 任务清单

### Task D3-1：验证 Key 真实可用（10min）

**Files:** 无（手工验证）

- [ ] 地理编码（「Web 服务」类型 Key 才能用）：

```powershell
curl "https://restapi.amap.com/v3/geocode/geo?address=北京市朝阳区望京SOHO&city=北京&key=你的Key"
```
期望：`"status":"1"`，`geocodes[0].location` 形如 `116.4815,39.9964`。

- [ ] 驾车距离：

```powershell
curl "https://restapi.amap.com/v3/distance?origins=116.4815,39.9964&destination=116.3168,39.9836&type=1&key=你的Key"
```
期望：`"status":"1"`，`results[0].duration` 是**秒**（望京→中关村约 1200–2400）。

**失败对照：**
| infocode | 含义 | 处理 |
|---|---|---|
| 10009 | Key 平台类型不对（建成了 JS API） | 重建「Web 服务」Key |
| 10003 / 10004 | 配额超限 / 限流 | 等下一天，或减少预热节点 |
| 10001 | Key 无效 | 检查是否带空格、是否复制完整 |
| 20003 | 地址解析不出 | 补城市或门牌号 |

### Task D3-2：`AmapProvider`（已完成，待真实回归）

**Files:** `app/providers/map/amap.py`、`app/providers/map/errors.py`

- [x] `geocode(address, city)` → `GeoPoint`，处理 `geocodes=[{"location": ""}]` 的空壳
- [x] `travel_minutes(a, b)` → 分钟（`ceil(duration/60) + 10`）
- [x] 同点短路：`a == b` 直接返回 0，不发请求
- [x] 5s 超时；网络类错误重试 2 次（0.5s / 1.0s 退避）；5xx 重试；4xx 不重试
- [x] `status != "1"` → `MapServiceError(infocode=...)`，**不**把原始 JSON 丢给用户

**验收：** `pytest tests/unit/test_amap_provider.py -v` → 6 passed。

### Task D3-3：修复 `map_cache` 表往返失败（当前红色测试）

**Files:** `app/repositories/map_cache_repo.py`、`tests/unit/test_map_cache.py`

现状：`put()` 之后 `get()` 返回 `None`，且表里查不到行。测试与手工脚本表现一致，说明不是测试夹具的问题。

排查顺序（按成本从低到高）：

- [ ] **第一步：看异常是否被吞。** `put()` 里 `db.commit()` 只在 `except IntegrityError` 分支处理，其他异常会抛出——但手工脚本没有任何输出，怀疑 commit 前就 return 了。在 `put()` 的两个分支各加一行 `logger.debug`，确认走的是哪个分支。
- [ ] **第二步：确认 payload 类型。** `MapCache.payload` 是 JSONB，传 `dict` 应被 psycopg 自动适配；若报 `can't adapt type`，需显式 `json.dumps` 或 `cast(..., JSONB)`。
- [ ] **第三步：确认会话没被提前关闭。** `with self.session_factory() as db:` 对 `Session` 是 `close` 语义；store 里 commit 后再 close 没问题，但**测试里的 `_SharedSession` 包装器**如果 `__exit__` 触发 flush 失败，会掩盖真实错误。
- [ ] **第四步：直接用 SQL 验证写入。** `select * from map_cache;`（psql）看行是否存在、`expires_at` 是否为 NULL 或已过期。
- [ ] 修好后跑：`pytest tests/unit/test_map_cache.py -v` → 6 passed

**验收：** 该测试从 FAILED 变 PASSED，且 `select count(*) from map_cache` 在测试结束后仍为 0（事务回滚生效）。

### Task D3-4：`warm_matrix` 预热矩阵（已写，待跑）

**Files:** `scripts/warm_matrix.py`

- [x] 取该教练 + 全部 active 学员（跳过无坐标的，并提示）
- [x] 算 `N(N-1)/2` 对（对称键，省一半调用），打印矩阵表 + 耗时 + 缓存命中统计
- [ ] `python -m scripts.warm_matrix` 跑通，输出形如：

```text
[warm] provider = amap，节点数 = 7
       A     B     C ...
  A    -    33    58 ...
[warm] 共 21 对节点，耗时 8.42s
[warm] 缓存命中：内存 0 / 数据库 0 / 未命中 21
```

- [ ] **再跑一次**，期望 `耗时 < 1s` 且 `命中：数据库 21`（这是"重复调用是否走缓存"的直接证据）

**配额预算：** 首次 7 次 geocode + 21 次 distance = **28 次调用**，免费额度完全够。

### Task D3-5：坐标回填（必做，否则真实地图白接）

**Files:** `scripts/seed.py`（小改）或一次性脚本

问题：现有 6 名学员的经纬度是 **Mock 的**（望京/中关村等来自内置地标表），换成高德后，如果不回填，"真实驾车时间"算的还是旧坐标 → 数据自相矛盾。

- [ ] 用高德重新 geocode 6 个地址 + 教练出发地，覆盖 `students.lng/lat`、`coaches.depot_lng/lat`
- [ ] 打印新旧坐标对比（差异应为几十米到几百米，若差出几公里说明地址解析错了，要人工核对）
- [ ] 回填后清空 `map_cache`（旧坐标算出的时间不能再命中）：`delete from map_cache;`
- [ ] 重新 `warm_matrix`，对比 Mock 时代的通勤时间，记录到 `docs/notes.md`（面试素材：估算 vs 真实的偏差）

### Task D3-6：真实链路端到端验证（30min）

**Files:** 无（验证）

- [ ] `MAP_PROVIDER=amap` 下，建一节与已有课"间隔过近"的课，确认被拒且**原因里的分钟数来自高德**：

```powershell
python -m scripts.demo_crud   # 里面的"通勤不足被拒绝"应显示真实分钟数
```

- [ ] 新建学员（地址写真实门牌）→ 建档后 `lng/lat` 非空且与高德网页版一致
- [ ] 把 `MAP_PROVIDER` 临时改回 `mock`，同一操作应得到不同的分钟数——证明开关真的生效
- [ ] 断网（或把 Key 改成错的）跑一次建课：应返回 `MapServiceError` 转成的明确提示，**不是 500 裸抛**

### Task D3-7：缓存失效与运维脚本

**Files:** `scripts/clear_map_cache.py`（新建）

- [ ] `--kind geocode|travel|all`、`--older-than 30d` 两种清理方式
- [ ] 说明何时该清：换了 provider、修了坐标、高德改了路网策略、发现数值异常
- [ ] 在 `design.md` §8 补一句"缓存生命周期"，避免后人以为缓存永不过期

### Task D3-8：文档同步（30min）

**Files:** `docs/design.md`、`docs/api.md`、`README.md`

- [ ] design.md §8：把地图行改成"高德已接入 + 两级缓存 + 失效策略"
- [ ] api.md：新增错误码 `MAP_SERVICE_UNAVAILABLE`（503），说明何时出现
- [ ] README：补一段"地图配额与缓存"（预热 28 次调用、mock 与 amap 切换方法）

### Task D3-9：提交

```powershell
git add backend/app/providers backend/app/repositories/map_cache_repo.py backend/scripts/warm_matrix.py backend/tests
git commit -m "feat(map): amap provider, travel matrix, two-level cache"

git add docs
git commit -m "docs: map integration notes, cache lifecycle"
```

---

## 3. 验收对照（对齐实施计划 M4）

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.warm_matrix --coach 1
.\.venv\Scripts\python.exe -m pytest tests/unit/test_map_cache.py -v
.\.venv\Scripts\python.exe -m pytest tests/unit/test_amap_provider.py -v
```

- [ ] 任意两名学员地址能返回驾车分钟与距离，误差可接受（对照高德网页版 ±20%）
- [ ] 同一对地址第二次调用 < 100ms，统计里出现 `hit_store`（或 DB 命中 21）
- [ ] 无 Key / 断网时返回明确业务异常，不 500 裸抛
- [ ] 清空缓存后批量预热 6 名学员（21 对）耗时 < 30s，配额消耗可统计（28 次）

## 4. 风险与坑（Day 3 特有）

| 风险 | 症状 | 对策 |
|---|---|---|
| Key 建成 JS API 类型 | `infocode=10009 USERKEY_PLAT_NOMATCH` | 重建「Web 服务」Key，别用 Web 端(JS API) |
| 配额被测试吃光 | 第二天全红 | 测试强制 `MAP_PROVIDER=mock`（已做）；预热只跑一次 |
| 缓冲加两次 | 6 人排课无解，且课表稀疏得离谱 | provider 返回已含缓冲；业务层 grep 一遍 `+ 10` |
| 缓存键没版本 | 换实现后数值诡异对不上 | 键里带 `v1`，改算法必须 bump |
| Mock 坐标残留 | 真实地图算出的时间和现实差很远 | D3-5 坐标回填 + 清缓存 |
| `map_cache` 无主键冲突 | 并发预热报 IntegrityError | store 已有回退更新分支，需补并发测试（P1） |
| 高德距离是"推荐路线" | 与逐段路线规划的结果略有差异 | 在文档里声明口径，验收容差 ±20% |

## 5. 完成定义（DoD）

1. `MAP_PROVIDER=amap` 下，`warm_matrix` 首次 28 次调用、二次全命中，耗时 < 1s；
2. 冲突校验的分钟数来自高德（`demo_crud` 输出可佐证）；
3. 全部测试绿（预计 54 条：48 + 6 缓存）；
4. 断网/错 Key 有明确异常，不 500；
5. design.md §8 / api.md / README 三处同步；
6. 两个提交（code + docs）。
