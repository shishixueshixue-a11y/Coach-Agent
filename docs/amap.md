# 高德地图在本项目里怎么用

> 结论先说：**只用到 4 个必用接口 + 2 个可选接口**。
> 核心就两件事：**地址 → 经纬度**（地理编码），**经纬度对 → 驾车分钟数**（距离测量/路径规划）。
> 排课求解器本身**绝不调用高德**——它只吃预先算好并缓存的矩阵。

---

## 1. 业务环节 → 接口映射

| 业务环节 | 用哪个接口 | 什么时候调 | 要不要缓存 |
|---|---|---|---|
| 建档 / 改地址：文字地址转坐标 | **地理编码** `v3/geocode/geo` | 新增学员、修改地址、图片识别出地址后 | 要，按地址缓存（基本不变） |
| 排课：算任意两点驾车时间 | **距离测量** `v3/distance`（type=1 驾车） | 求解前批量预热矩阵 | 要，按坐标对缓存 30 天 |
| 日历/课表：显示某天路线、每段多久 | **驾车路径规划** `v3/direction/driving` | 打开某天详情时，只算当天相邻的 2–3 段 | 要，按坐标对缓存 |
| 学员确认页/通知：展示地图缩略图 | 静态地图 `v3/staticmap`（可选） | 生成确认页或通知配图 | 可缓存图片 |
| 前端地址输入联想 | 输入提示 `v3/assistant/inputtips`（可选） | 教练在表单里敲地址时 | 短缓存或不缓存 |
| 手机 GPS 坐标入库 | 坐标转换 `v3/assistant/coordinate/convert`（可选） | 拿到 WGS-84 坐标时 | 不缓存 |
| 只有坐标、要反查文字地址 | 逆地理编码 `v3/geocode/regeo`（可选） | 图片/定位只给了坐标 | 要 |

**不需要**：公交/步行/骑行路径、天气、行政区划、路况订阅。陪练是驾车场景，别把接口铺开。

---

## 2. 申请与配置（一步错，后面全白搭）

1. 注册 https://lbs.amap.com ，完成**个人实名认证**（不认证配额极低）。
2. 控制台 → 应用管理 → 创建应用 → 添加 Key。
3. **服务平台必须选「Web服务」**。这是给后端 HTTP 调用的；「Web端(JS API)」是给浏览器地图用的，两者不通。
4. 可选但建议：给 Key 配 **IP 白名单**（填服务器公网 IP），防止 Key 被抄走后刷爆配额。
5. 写进 `.env`：`AMAP_KEY=xxxx`，代码里只读 `settings.amap_key`。

> 免费配额仅限非商业用途；上线商用要买授权。学习项目不用管，但简历里别写"商用"。

---

## 3. 四个必用接口

### 3.1 地理编码：地址 → 坐标

```http
GET https://restapi.amap.com/v3/geocode/geo
    ?key=你的Key
    &address=北京市朝阳区望京SOHO
    &city=北京
```

返回（节选）：

```json
{
  "status": "1",
  "info": "OK",
  "infocode": "10000",
  "count": "1",
  "geocodes": [
    {
      "formatted_address": "北京市朝阳区望京街道望京SOHO",
      "province": "北京市",
      "city": "北京市",
      "district": "朝阳区",
      "adcode": "110105",
      "location": "116.480881,39.989410",
      "level": "兴趣点"
    }
  ]
}
```

要点：

- `location` 是 **`经度,纬度`**（先 lng 后 lat），别写反，写反了会定位到南极附近。
- `city` 建议必传（城市名或 adcode），能显著提高命中率；跨城学员靠它区分。
- `level` 表示精确到什么级别（`门牌号` > `兴趣点` > `道路` > `区县`）。如果只到 `区县`，说明地址太模糊，**必须让教练确认**，不要直接拿去排课。
- `status` 为 `"1"` 才是成功；`count` 为 `"0"` 表示没找到，不是网络错误。
- 一个地址一次请求，没有可靠的批量接口；靠缓存摊薄。

### 3.2 距离测量：批量算驾车时间（排课主力）

```http
GET https://restapi.amap.com/v3/distance
    ?key=你的Key
    &origins=116.480881,39.989410|116.434446,39.908160
    &destination=116.310316,39.992650
    &type=1
```

返回：

```json
{
  "status": "1",
  "info": "OK",
  "count": "2",
  "results": [
    { "origin_id": "1", "dest_id": "1", "distance": "8231", "duration": "1560" },
    { "origin_id": "2", "dest_id": "1", "distance": "12044", "duration": "2100" }
  ]
}
```

- `type=1` 是驾车；`distance` 单位米，`duration` 单位秒。
- `origins` 支持多个（用 `|` 分隔），`destination` 只有一个 —— 所以 **N 个点要发 N 次请求**，每次带 N−1 个起点。
- `origin_id` 是"你在 origins 里排第几"，从 1 开始，**不是学员 id**。映射回矩阵时容易错，代码里要单独维护下标表（见 §7）。

**一次排课要多少调用？**（教练出发地 + N 名学员，共 P = N+1 个点）

| 学员数 N | 点数 P | 地理编码 | 矩阵请求 | 矩阵内坐标对 |
|---|---|---|---|---|
| 6 | 7 | 7 | 7 | 42 |
| 10 | 11 | 11 | 11 | 110 |
| 20 | 21 | 21 | 21 | 420 |

7 天排课 + 每天路线展示，总共约 30–50 次调用，离配额很远；**但如果不缓存、每改一次课就重算全矩阵，很快会撞日限额**。

### 3.3 驾车路径规划：要折线（画路线）时用

```http
GET https://restapi.amap.com/v3/direction/driving
    ?key=你的Key
    &origin=116.480881,39.989410
    &destination=116.310316,39.992650
    &extensions=all
    &strategy=0
```

返回（节选）：

```json
{
  "status": "1",
  "route": {
    "paths": [
      {
        "distance": "8231",
        "duration": "1560",
        "steps": [
          { "instruction": "向东行驶 200 米", "polyline": "116.4808,39.9894;116.4812,39.9895", "duration": "30" }
        ]
      }
    ]
  }
}
```

- 折线就在 `steps[].polyline`，格式是 `lng,lat;lng,lat`，**不需要解码**（不像 Google 的 encoded polyline），前端直接 split 成数组即可。
- 只要时间、不要线，用 3.2 更便宜；要在地图上画线才用这个。
- 新项目也可以用 v5：`/v5/direction/driving`，但必须带 `show_fields=cost,polyline` 才会返回耗时和折线。v3 老但稳定，教程多，先 v3。

### 3.4 逆地理编码（可选，但很容易用到）

```http
GET https://restapi.amap.com/v3/geocode/regeo
    ?key=你的Key
    &location=116.480881,39.989410
    &extensions=base
```

返回 `regeocode.formatted_address` 和 `addressComponent`。用于：图片里只有坐标、日志排查、确认页展示"XX 附近"。

---

## 4. 两个可选接口

### 4.1 静态地图（演示加分）

```http
GET https://restapi.amap.com/v3/staticmap
    ?key=你的Key
    &location=116.480881,39.989410
    &zoom=15
    &size=600*300
    &markers=mid,0xFF0000,A:116.480881,39.989410
```

返回一张 PNG。适合放进"学员确认页"或 README 截图。参数细节多，做的时候查官方文档即可，别在 P0 卡住。

### 4.2 输入提示（提升表单体验）

```http
GET https://restapi.amap.com/v3/assistant/inputtips
    ?key=你的Key
    &keywords=望京SOHO
    &city=北京
```

返回 `tips[]`，字段 `name`、`district`、`address`、`location`（可能为空字符串，要判空）。前端做地址联想时用；选中的地点再走一次 3.1 拿准确坐标。

### 4.3 浏览器地图（JS API，P1）

如果要在页面里显示可拖动的地图，需要**另一个 Key**（Web端 JS API）+ 安全密钥 `securityJsCode`。它和 Web 服务 Key 不能混用。P0 用静态地图或直接展示文字地址就够了。

---

## 5. 坐标系：只认 GCJ-02

- 高德全系用 **GCJ-02（火星坐标）**；GPS 设备给的是 WGS-84，百度是 BD-09。
- 混用的后果：偏移 50–500 米，通勤时间算出来偏差几分钟，排课结果看起来"怪但不报错"，极难查。
- 约定：`students.lng/lat`、`coaches.depot_lng/lat` **一律存 GCJ-02**，字段注释写清楚；收到 GPS 坐标先调坐标转换。
- 数据库用 `numeric(10,6)` 或 `double precision`；缓存键保留 **5 位小数**（约 1 米精度），再细就是浪费缓存命中率。

---

## 6. 配额、计费与成本

### 6.1 怎么算钱

- **按 HTTP 请求次数计**：一次请求算一次调用，不按坐标对数、不按公里数。距离测量即使一次带 20 个起点，也只算 **1 次请求**（以控制台「用量详情」为准：调一次看是 +1 还是 +20）。
- **按服务组共享月配额**：地理编码、逆地理编码、距离测量、驾车路径规划、静态地图、坐标转换，全都从「基础 LBS 服务」这**一个池子**里扣。
- **QPS 单独限制**：配额是"一个月能用多少次"，QPS 是"每秒能发几次"。个人认证是 3 次/秒。
- **2025-05-20 起取消日配额，只保留月配额**：一天之内把月配额用完，就只能买流量包或扣余额，不会等到第二天。
- 月配额内免费；超出部分按 §6.3 阶梯价从流量包 / 账户余额扣，每月 1 号结算上月。

### 6.2 免费额度（个人认证开发者，2026-11 查询）

| 服务组 | 本项目会用到的接口 | 月配额 | QPS |
|---|---|---|---|
| 基础 LBS 服务 | 地理编码、逆地理编码、**距离测量**、驾车路径规划、静态地图、坐标转换 | **150,000 次/月** | 3 次/秒 |
| 基础搜索服务 | 输入提示、关键字搜索 | **5,000 次/月** | 3 次/秒 |
| 基础地图定位服务 | JS API 地图初始化（浏览器地图） | 1,500,000 次/月 | 10 次/秒 |
| 未认证开发者 | — | **0** | 0 |

两个容易误解的点：

1. **不实名认证 = 0 配额**，Key 能建但一调就报 `INSUFFICIENT_PRIVILEGES` / 配额为 0。
2. **15 万是"组"共享**，不是每个接口各 15 万。地理编码用掉 10 万，距离测量就只剩 5 万。

### 6.3 超量价格（官方基础服务计费）

| 服务组 | 月调用量档位 | 单价 |
|---|---|---|
| 基础 LBS 服务 | 0–30 万次 | 30 元/万次 |
|  | 30–100 万次 | 24 元/万次 |
|  | 100 万次以上 | 18 元/万次 |
| 基础搜索服务 | 无阶梯 | 30 元/万次 |
| 基础地图定位服务 | 0–30 万次 | 3 元/万次 |

企业认证开发者（乘风计划）是 300 万次/月、QPS 30；技术服务许可是 900 万次/月、QPS 100，需要买商用授权。学生项目用个人认证即可。

### 6.4 这个项目大概花多少

| 场景 | 调用次数（估算） |
|---|---|
| 一次完整排课（6 学员 + 教练出发地，7 天） | 地理编码 7 + 距离测量 7 + 路线展示约 14 ≈ **28 次** |
| 改一次课重排（有缓存，只补新坐标对） | **10 次以内** |
| 整个开发期（8 天，反复调试） | **1,000–3,000 次** |
| 每次现场 Demo（建档→排课→通知→确认→改课） | **30–50 次** |
| 公网演示，每月 100 次完整 Demo | **约 5,000 次** |

结论：**全部落在 15 万/月免费额度内，高德这部分花费 = 0 元。**
哪怕某个月真超了，超 1 万次也就 **30 元**；这个项目的量级离"要付钱"还很远。

### 6.5 什么时候会意外花钱

| 坑 | 为什么会爆 | 对策 |
|---|---|---|
| 静态地图放在学员确认页 | 学员每打开一次链接 = 1 次调用，转发到群里就不可控 | 按 `lesson_id` 缓存图片，或用文字地址代替 |
| 输入提示绑在 `keyup` 上 | 输入"望京SOHO"8 个字符 = 8 次调用，而搜索组每月只有 5,000 次 | 300ms 防抖 + 至少 2 个字符才查 |
| 每次改课重算全矩阵 | 没有缓存时，6 学员一轮就是 7 次，反复调 ×10 | 矩阵落 `map_cache`，只补缺失坐标对 |
| Key 泄露被刷 | 配额几小时清零，`10010` 封 IP 后**不会自动恢复** | Key 绑服务器 IP 白名单；`.env` 不进仓库 |
| 无脑重试 | 超时/限流时立刻重试，QPS 3 直接触发 `10004` | 指数退避，最多 3 次 |

### 6.6 省钱四条纪律

1. **先查缓存再发请求**：地理编码基本永久，路线 30 天。
2. **批量用 `origins`**：N 个点 N 次请求，而不是 N² 次。
3. **全局限流** `asyncio.Semaphore(3)`，`10004`/`10021` 退避重试。
4. **Mock 兜底**：单测、CI、离线 Demo 全走 Mock，不烧配额；高德挂了用直线估算并标 `estimated=true`。

> 配额、QPS、当日用量都在控制台「流量分析 → 配额管理 / 用量详情」里看。第一次调完接口，去那里确认"一次请求到底记几次"，比任何文档都准。

---

## 7. 在本项目里的落地位置

```text
app/providers/map/
├─ base.py     # GeoPoint / GeocodeResult / MapProvider Protocol
├─ amap.py     # 真实实现：httpx.AsyncClient + 信号量 + 重试
└─ mock.py     # 假实现：内置北京 8 个地标 + 直线估算（单测/离线 Demo 用）

app/services/map_service.py   # 缓存读写 + 矩阵预热 + 降级（业务只调这一层）
app/models/map_cache.py       # kind/cache_key/payload/expires_at
```

### 7.1 接口定义（先定契约，再写实现）

```python
# app/providers/map/base.py
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GeoPoint:
    lng: float
    lat: float


@dataclass(frozen=True)
class GeocodeResult:
    point: GeoPoint
    formatted_address: str
    level: str
    adcode: str


class MapProvider(Protocol):
    async def geocode(self, address: str, city: str) -> GeocodeResult: ...

    async def travel_matrix(self, points: list[GeoPoint]) -> list[list[int]]:
        """返回 N×N 分钟矩阵，matrix[i][j] = i 到 j 的驾车分钟（不含缓冲）。"""
        ...

    async def driving_route(self, origin: GeoPoint, dest: GeoPoint) -> dict:
        """返回 {distance_m, duration_s, polyline}，用于画线。"""
        ...
```

### 7.2 高德实现的关键片段

```python
# app/providers/map/amap.py（示意）
import asyncio
import math

import httpx

from app.providers.map.base import GeoPoint, GeocodeResult

API = "https://restapi.amap.com"


class AmapError(RuntimeError):
    def __init__(self, infocode: str, info: str):
        super().__init__(f"amap {infocode}: {info}")
        self.infocode = infocode


class AmapProvider:
    def __init__(self, key: str, client: httpx.AsyncClient, qps: int = 3):
        self._key = key
        self._client = client
        self._sem = asyncio.Semaphore(qps)  # 个人 Key 并发只有个位数

    async def _get(self, path: str, params: dict) -> dict:
        params = {**params, "key": self._key}
        for attempt in range(3):
            async with self._sem:
                resp = await self._client.get(API + path, params=params, timeout=5.0)
            data = resp.json()
            if data.get("status") == "1":
                return data
            code = str(data.get("infocode"))
            # 10004/10021：QPS 超限，退避后重试
            if code in {"10004", "10021"} and attempt < 2:
                await asyncio.sleep(1.5 ** attempt)
                continue
            raise AmapError(code, data.get("info", "unknown"))
        raise AmapError("10004", "retry exhausted")

    async def geocode(self, address: str, city: str) -> GeocodeResult:
        data = await self._get("/v3/geocode/geo", {"address": address, "city": city})
        if not data.get("geocodes"):
            raise AmapError("NO_RESULT", f"地址无法解析：{address}")
        g = data["geocodes"][0]
        lng, lat = (float(x) for x in g["location"].split(","))
        return GeocodeResult(GeoPoint(lng, lat), g["formatted_address"], g["level"], g["adcode"])

    async def travel_matrix(self, points: list[GeoPoint]) -> list[list[int]]:
        n = len(points)
        matrix = [[0] * n for _ in range(n)]
        for j in range(n):
            # origin_id 是 origins 里的序号，所以先记住"这一轮都传了谁"
            idx = [i for i in range(n) if i != j]
            origins = "|".join(f"{points[i].lng:.6f},{points[i].lat:.6f}" for i in idx)
            data = await self._get(
                "/v3/distance",
                {"origins": origins, "destination": f"{points[j].lng:.6f},{points[j].lat:.6f}", "type": 1},
            )
            for pos, r in enumerate(data["results"]):
                matrix[idx[pos]][j] = math.ceil(int(r["duration"]) / 60)
        return matrix
```

### 7.3 缓存放在 service 层，不放在 provider

```python
# app/services/map_service.py（示意）
async def matrix(cls, points: list[GeoPoint]) -> list[list[int]]:
    # 1) 先把所有点两两组合，查 map_cache
    # 2) 缺失的按 destination 分组，调用 provider.travel_matrix 只算缺失部分
    # 3) 写回缓存，TTL 30 天
    # 4) 任何一段失败 -> 直线估算，标记 estimated
```

缓存键（建议）：

```text
geo:v1:{city}:{md5(规范化地址)}                     # 永久，地址变了才失效
route:v1:{lng1:.5f},{lat1:.5f}->{lng2:.5f},{lat2:.5f}:drive   # 30 天，有向
```

**有向**很重要：单行道、高架匝道会导致 A→B ≠ B→A，别用对称键。

### 7.4 排课只吃矩阵

```text
M4 预热矩阵 → map_cache 表 → M5 CP-SAT 读矩阵 → 求解
```

求解器里不 import httpx、不读 Key、不发请求。这样单测能离线跑，求解时间也可控（全部是内存里的整数运算）。

---

## 8. 验收清单（复制即用）

把 `你的Key` 换掉，逐条跑；每条都要看到 `"status":"1"`：

```powershell
# 1) 地理编码
curl "https://restapi.amap.com/v3/geocode/geo?key=你的Key&address=北京市朝阳区望京SOHO&city=北京"

# 2) 距离测量（两点，驾车）
curl "https://restapi.amap.com/v3/distance?key=你的Key&origins=116.480881,39.989410&destination=116.310316,39.992650&type=1"

# 3) 驾车路径（要折线）
curl "https://restapi.amap.com/v3/direction/driving?key=你的Key&origin=116.480881,39.989410&destination=116.310316,39.992650&extensions=all"

# 4) 逆地理编码
curl "https://restapi.amap.com/v3/geocode/regeo?key=你的Key&location=116.480881,39.989410&extensions=base"

# 5) 输入提示
curl "https://restapi.amap.com/v3/assistant/inputtips?key=你的Key&keywords=望京SOHO&city=北京"
```

通过标准：

- [ ] 5 条都返回 `status=1`
- [ ] 地理编码的 `level` 至少是 `兴趣点`，不是 `区县`
- [ ] 距离测量的 `duration` 除以 60 后，和你在高德 App 里看到的驾车时间接近（±20%）
- [ ] 把 `origin` 和 `destination` 对调，时间可能不同（说明有向缓存是对的）

---

## 9. 常见错误与排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `INVALID_USER_KEY` (10001) | Key 错/过期/复制带了空格 | 重新复制，注意别带换行 |
| `USERKEY_PLAT_NOMATCH` (10009) | Key 是 JS API/小程序类型 | 重建「Web服务」Key |
| `DAILY_QUERY_OVER_LIMIT` (10003) | 当日配额用完 | 加缓存、减少重算；次日恢复 |
| `ACCESS_TOO_FREQUENT` (10004) | 并发超 QPS | 信号量限流 + 退避重试 |
| `status=1` 但 `count=0` | 地址太模糊/城市不对 | 补 `city`，让教练确认门牌 |
| 坐标偏移几百米 | 混用了 WGS-84/BD-09 | 统一 GCJ-02，GPS 坐标先转换 |
| 返回 HTML 而不是 JSON | 请求被拦截/Key 失效跳转 | 看 `resp.text` 前 100 字符，别直接 `resp.json()` |
| 中文地址报错 | 没做 URL 编码 | `httpx` 的 `params=` 会自动编码，别手拼 URL |

---

## 10. 和你的一周计划怎么对上

| 时间 | 做什么 |
|---|---|
| Day 0 | 申请 Key、跑通 §8 的 5 条 curl |
| Day 4（M4） | 写 `base.py` → `mock.py` → `amap.py` → `map_service` 缓存 → `warm_matrix.py` |
| Day 5（M5） | 求解器只读矩阵，用 Mock 也能跑测试 |
| Day 6+ | 日历页按需调 `driving_route` 画折线；确认页可选静态地图 |

> 先把 Mock 写出来再写高德实现：这样 Day 4 之前的所有单测都不依赖网络，也不会因为配额把演示卡住。
