# 📋 智能接机"免焦虑"助手 — 产品需求文档 (PRD)

> **文档版本**：v1.0
> **创建日期**：2026-06-10
> **文档性质**：本 PRD 是后续所有模块编码的最高指导准则，任何代码实现不得偏离本文档定义的功能逻辑与异常处理规范。

---

## 一、产品概述与数据源定义

### 1.1 产品定位

**产品名称**：智能接机"免焦虑"助手 (Smart Airport Pickup Assistant)

**核心价值主张**：为前往机场接人的用户提供一站式实时航班动态与机场天气信息，通过自动化爬虫从 FlightAware 抓取数据，消除"航班到了没有？天气会不会延误？我该几点出门？"的接机焦虑。

**目标用户画像**：

| 用户角色 | 典型场景 | 核心痛点 |
|---------|---------|---------|
| 接机人（主） | 去机场接家人/朋友/客户 | 不确定航班是否延误，早到浪费时间，晚到让人等 |
| 出行者本人 | 自己乘机前想了解目的地天气 | 担心天气导致航班延误影响行程 |
| 接机司机 | 网约车/专车司机接单 | 需精准把控到达时间，减少空等 |

### 1.2 数据源严格定义

**数据源唯一性约束**：本产品 **不使用任何第三方天气 API 或航班 API**。所有数据 100% 来源于 FlightAware 网站的公开页面，通过 Python 爬虫 + XPath 表达式抓取。

**目标 URL 模式**：

```
https://www.flightaware.com/live/airport/{ICAO_CODE}
```

其中 `{ICAO_CODE}` 为 ICAO 机场代码（如 `KPIT`、`KJFK`、`KLAX`）。系统同时兼容 IATA 代码输入（如 `PIT`），后端自动映射为 ICAO 格式。

### 1.3 XPath 提取目标字段清单

以下是从 FlightAware Airport Activity 页面必须通过 XPath 精确提取的全部字段：

#### 1.3.1 天气数据字段

| 字段编号 | 字段名 | XPath 提取目标 | 数据类型 | 示例值 | 业务用途 |
|---------|--------|--------------|---------|--------|---------|
| W-01 | 飞行规则 (Flight Rules) | 页面天气区域中包含 VFR/MVFR/IFR/LIFR 的文本节点 | `str` 枚举 | `MVFR` | 决定接机缓冲时间 |
| W-02 | 天气备注 (Remarks) | 天气区域中描述性文本（如 Light rain, Fog） | `str` | `Light rain showers` | 展示给用户 |
| W-03 | METAR 原始报文 | 天气区域中的 METAR 编码字符串 | `str` | `KPIT 101351Z 24008KT ...` | 备用解析源 |
| W-04 | 温度 (Temperature) | METAR 报文中解析或页面直接展示 | `str` | `72°F` | 辅助展示 |
| W-05 | 风速风向 (Wind) | METAR 报文中解析或页面直接展示 | `str` | `SW 12mph` | 辅助展示 |

#### 1.3.2 到达航班数据字段

| 字段编号 | 字段名 | XPath 提取目标 | 数据类型 | 示例值 | 业务用途 |
|---------|--------|--------------|---------|--------|---------|
| A-01 | 航班号 (Flight Number) | 到达航班表格第1列 | `str` | `UA1234` | 用户关注航班匹配 |
| A-02 | 出发地 (Origin) | 到达航班表格第2列 | `str` | `Chicago (ORD)` | 展示航班来源 |
| A-03 | 计划到达时间 (Scheduled Arrival) | 到达航班表格时间列 | `str` → `datetime` | `02:30PM EDT` | 基准时间 |
| A-04 | 预计到达时间 (Estimated Arrival) | 到达航班表格预估时间列 | `str` → `datetime` | `03:05PM EDT` | 计算延误 |
| A-05 | 航班状态 (Status) | 到达航班表格状态列 | `str` | `En Route / Scheduled / Arrived / Delayed` | 核心展示 |
| A-06 | 实际起飞时间 (Actual Departure) | 到达航班表格中（如有） | `str` → `datetime` | `12:45PM CDT` | 辅助推算到达 |

#### 1.3.3 出发航班数据字段（辅助）

| 字段编号 | 字段名 | XPath 提取目标 | 数据类型 | 示例值 | 业务用途 |
|---------|--------|--------------|---------|--------|---------|
| D-01 | 航班号 (Flight Number) | 出发航班表格第1列 | `str` | `AA5678` | 展示 |
| D-02 | 目的地 (Destination) | 出发航班表格第2列 | `str` | `Dallas (DFW)` | 展示 |
| D-03 | 航班状态 (Status) | 出发航班表格状态列 | `str` | `Departed / Scheduled` | 展示 |

---

## 二、核心功能需求与技术逻辑

### 2.1 用户输入规范

#### 2.1.1 输入字段定义

| 输入项 | 必填/可选 | 输入格式 | 校验规则 | 错误提示文案 |
|--------|----------|---------|---------|------------|
| 目的地机场代码 | **必填** | IATA (3位) 或 ICAO (4位) | 正则：`^[A-Z]{3,4}$`；必须在已知机场代码库中 | "请输入有效的机场代码（如 PIT 或 KPIT）" |
| 关注航班号 | 可选 | 航空公司代码 + 数字 | 正则：`^[A-Z]{2}\d{1,4}$` | "航班号格式不正确，示例：UA1234" |

#### 2.1.2 输入交互流程

```
用户打开页面
    │
    ▼
┌─────────────────────────────────────┐
│  侧边栏 (Sidebar)                    │
│                                     │
│  ✈️ 机场代码: [KPIT          ]      │  ← 必填，回车或点击按钮触发
│  📋 航班号(可选): [UA1234      ]     │  ← 可选，用于精确追踪
│                                     │
│  [🔍 查询]  按钮                     │  ← 点击后触发爬虫
│                                     │
│  ⚙️ 高级设置 (可展开):               │
│    自动刷新间隔: [5] 分钟             │
│    延误预警阈值: [30] 分钟            │
└─────────────────────────────────────┘
```

### 2.2 后端 XPath 爬虫引擎逻辑

#### 2.2.1 URL 动态拼接规则

```python
# URL 拼接逻辑伪代码
def build_url(airport_code: str) -> str:
    """
    输入: 用户输入的机场代码 (IATA 或 ICAO)
    输出: FlightAware 完整 URL

    规则:
      - 4位且全字母 → 视为 ICAO，直接使用
      - 3位且全字母 → 视为 IATA，自动加 'K' 前缀转 ICAO (仅限美国机场)
      - 其他情况 → 报错
    """
    code = airport_code.strip().upper()

    if len(code) == 4 and code.isalpha():
        icao = code
    elif len(code) == 3 and code.isalpha():
        icao = "K" + code  # 美国机场默认前缀
    else:
        raise InvalidAirportCodeError(f"无效的机场代码: {code}")

    return f"https://www.flightaware.com/live/airport/{icao}"
```

> **重要说明**：IATA → ICAO 的 `K` 前缀规则仅适用于美国机场。国际机场映射复杂（如 LHR → EGLL），Phase 1 先用 `K` 前缀覆盖美国场景，Phase 3 引入完整映射表。

#### 2.2.2 数据清洗管线 (Data Cleaning Pipeline)

XPath 提取的原始文本通常包含多余空白、HTML 残留或格式不一致，必须经过清洗：

```
XPath 原始提取结果
       │
       ▼
┌──────────────────────────────────┐
│ Step 1: 基础清洗                   │
│   • strip() 去除首尾空白           │
│   • 替换 \n \t 为空格              │
│   • 合并连续空格为单个空格          │
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│ Step 2: HTML 残留清理              │
│   • 移除残留的 <span> <div> 标签   │
│   • 解码 HTML 实体 (&amp; → &)    │
│   • 使用 lxml.html.fromstring()   │
│     再 .text_content() 提取纯文本  │
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│ Step 3: 格式标准化                 │
│   • 航班号: 统一大写               │
│   • 时间: 统一为 "HH:MM AM/PM TZ" │
│   • 天气规则: 提取关键词            │
│     (从 "IFR (Low)" 中提取 "IFR") │
└──────────────┬───────────────────┘
               │
               ▼
┌──────────────────────────────────┐
│ Step 4: 字段校验                   │
│   • 天气规则 ∈ {VFR, MVFR, IFR,  │
│     LIFR, "Unknown"}              │
│   • 时间格式匹配 HH:MM            │
│   • 航班号非空且长度合理            │
│   校验失败 → 标记字段为 None       │
└──────────────────────────────────┘
```

#### 2.2.3 XPath 表达式管理规范

所有 XPath 表达式 **必须** 集中存放在 `spider/xpath_config.py` 文件中，严禁散落在业务代码里。

**命名规范**：

```python
# xpath_config.py 结构
XPATH_VERSION = "1.0.0"  # 每次修改 XPath 表达式时递增

XPATH_WEATHER = {
    "flight_rules":    "...",  # W-01
    "remarks":         "...",  # W-02
    "metar_raw":       "...",  # W-03
    "temperature":     "...",  # W-04
    "wind":            "...",  # W-05
}

XPATH_ARRIVALS = {
    "table_rows":      "...",  # 定位所有行
    "flight_number":   "...",  # A-01 (相对于单行)
    "origin":          "...",  # A-02
    "scheduled_arr":   "...",  # A-03
    "estimated_arr":   "...",  # A-04
    "status":          "...",  # A-05
    "actual_depart":   "...",  # A-06
}

XPATH_DEPARTURES = {
    "table_rows":      "...",
    "flight_number":   "...",  # D-01
    "destination":     "...",  # D-02
    "status":          "...",  # D-03
}
```

**降级链规范**：每个字段必须定义至少 2 级 XPath 降级表达式：

```python
XPATH_ARRIVALS = {
    "flight_number": {
        "primary":   './/td[contains(@class, "flight-number")]//a/text()',
        "fallback1": './/td[1]//a/text()',
        "fallback2": './/td[1]//text()',
        "regex":     r'([A-Z]{2}\d{1,4})',
    },
    # ... 其他字段同理
}
```

### 2.3 智能决策算法 — 接机缓冲时间计算

#### 2.3.1 核心算法：基于天气的缓冲时间推荐

根据 XPath 抓取到的飞行规则 (Flight Rules)，自动计算建议的接机出门缓冲时间：

```
输入: flight_rules (抓取的天气飞行规则)
      estimated_arrival (XPath 抓取的预计到达时间)
      actual_status (航班当前状态)

输出: recommended_buffer_minutes (建议提前出门的缓冲分钟数)
      action_advice (文字建议)

算法逻辑:
┌─────────────────────────────────────────────────────────────┐
│                                                             │
│  IF flight_rules == "LIFR":                                 │
│      buffer = 60 分钟                                       │
│      advice = "⚠️ 极端低能见度！建议推迟1小时出发，           │
│               持续关注航班是否取消。"                         │
│                                                             │
│  ELIF flight_rules == "IFR":                                │
│      buffer = 45 分钟                                       │
│      advice = "🔴 仪表飞行条件，航班可能延误，               │
│               建议推迟45分钟出发。"                          │
│                                                             │
│  ELIF flight_rules == "MVFR":                               │
│      buffer = 20 分钟                                       │
│      advice = "🟡 边缘天气条件，航班可能有小幅延误，          │
│               建议推迟20分钟出发。"                          │
│                                                             │
│  ELIF flight_rules == "VFR":                                │
│      buffer = 0 分钟                                        │
│      advice = "🟢 天气良好，按预计到达时间出发即可。"         │
│                                                             │
│  ELSE (未知):                                               │
│      buffer = 15 分钟                                       │
│      advice = "⚪ 天气数据暂时无法获取，                      │
│               建议保守预留15分钟缓冲。"                      │
│                                                             │
│  # 叠加航班状态修正                                          │
│  IF actual_status 含 "Delayed":                             │
│      buffer += 延误分钟数                                    │
│      advice += f"\n航班已延误 {delay_minutes} 分钟。"        │
│                                                             │
│  IF actual_status 含 "Cancelled":                           │
│      buffer = None  (特殊标记)                               │
│      advice = "❌ 该航班已取消，请确认其他航班。"              │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

#### 2.3.2 建议出发时间计算

```
recommended_departure = estimated_arrival - buffer_minutes - travel_time_to_airport

其中 travel_time_to_airport 由用户在高级设置中自行输入（默认 30 分钟）
```

### 2.4 通知文案渲染

#### 2.4.1 温馨提醒文案模板

根据抓取数据动态生成一段适合发送到微信/短信的接机提醒文案：

**模板结构**：

```
┌──────────────────────────────────────────────────┐
│  ✈️ 接机提醒 — {airport_name}                    │
│                                                  │
│  📋 航班: {flight_number}                        │
│  📍 路线: {origin} → {destination}               │
│  🕐 计划到达: {scheduled_arrival}                │
│  🕐 预计到达: {estimated_arrival}                │
│  📊 状态: {status}                               │
│  {delay_notice_if_any}                           │
│                                                  │
│  🌤️ 机场天气: {flight_rules} — {remarks}         │
│  💡 建议: {action_advice}                        │
│                                                  │
│  ⏰ 建议出发时间: {recommended_departure}         │
│  (按 {travel_time} 分钟车程计算)                  │
│                                                  │
│  🔄 数据更新时间: {fetch_timestamp}               │
│  📌 数据来源: FlightAware (爬虫抓取)             │
└──────────────────────────────────────────────────┘
```

**实际渲染示例**：

```
✈️ 接机提醒 — Pittsburgh Intl (KPIT)

📋 航班: UA1234
📍 路线: Chicago (ORD) → Pittsburgh (PIT)
🕐 计划到达: 02:30 PM EDT
🕐 预计到达: 03:05 PM EDT
📊 状态: En Route → Pittsburgh
⚠️ 延误: +35 分钟

🌤️ 机场天气: MVFR — Light rain showers
💡 建议: 🟡 边缘天气条件，航班可能有小幅延误，建议推迟20分钟出发。

⏰ 建议出发时间: 02:15 PM
(按 30 分钟车程计算)

🔄 数据更新时间: 2026-06-10 14:32 CST
📌 数据来源: FlightAware (爬虫抓取)
```

#### 2.4.2 文案渲染规则

| 条件 | 渲染逻辑 |
|------|---------|
| 航班延误 > 0 分钟 | 显示 "⚠️ 延误: +N 分钟" 行 |
| 航班已取消 | 显示 "❌ 航班已取消"，隐藏建议出发时间 |
| 天气为 IFR/LIFR | 使用红色警告色系文案 |
| 天气数据不可用 | 显示 "⚪ 天气数据暂不可用" |
| 无关注航班号 | 跳过航班详情，仅展示天气和全部到达航班列表 |

---

## 三、异常处理与边缘情况（Edge Cases）

> **设计原则**：爬虫方案天然不稳定。系统 **永远不能向用户展示空白页面或程序崩溃**。任何异常都必须被捕获，并转化为用户可理解的友好提示。

### 3.1 异常分类与处理策略总览

```
异常全景图
│
├── 🌐 网络层异常
│   ├── E-01: HTTP 403 Forbidden (反爬拦截)
│   ├── E-02: HTTP 429 Too Many Requests (频率限制)
│   ├── E-03: HTTP 5xx (FlightAware 服务端故障)
│   ├── E-04: 连接超时 / DNS 解析失败
│   └── E-05: Cloudflare JS Challenge 页面
│
├── 🔍 解析层异常
│   ├── E-06: XPath 表达式匹配失败 (网页改版)
│   ├── E-07: XPath 返回空值 / None
│   ├── E-08: 数据格式不符合预期 (时间解析失败)
│   └── E-09: DOM 结构指纹突变
│
├── 👤 用户输入异常
│   ├── E-10: 无效机场代码
│   ├── E-11: 航班号格式错误
│   └── E-12: 查询航班在页面中不存在
│
└── ⚙️ 系统层异常
    ├── E-13: Playwright 浏览器启动失败
    ├── E-14: 内存溢出 (大量数据处理)
    └── E-15: 并发请求冲突
```

### 3.2 各异常详细处理规范

#### E-01: HTTP 403 Forbidden — 反爬拦截

**触发条件**：`requests` 库发出的请求被 FlightAware 拒绝，返回 403 状态码。

**后端处理流程**：

```
收到 403 响应
    │
    ▼
自动切换 User-Agent 池中的下一个指纹（最多重试 3 次）
    │
    ├── 重试成功 → 正常解析
    │
    └── 3 次均 403 → 降级到 Playwright 轨道
         │
         ├── Playwright 成功 → 正常解析
         │
         └── Playwright 也失败 → 返回 CachedResult 或 ErrorResult
```

**前端展示**：

```
┌──────────────────────────────────────────────────────┐
│  ⚠️ 数据获取受限                                      │
│                                                      │
│  FlightAware 暂时拒绝了我们的数据请求。               │
│  系统正在自动重试中...                                │
│                                                      │
│  ┌──────────────────────────────────────────────┐    │
│  │ 📦 显示上次缓存数据（如有）                    │    │
│  │    ⏰ 缓存时间: 2026-06-10 14:15 CST         │    │
│  │    ⚠️ 数据可能不是最新的，请注意辨别           │    │
│  └──────────────────────────────────────────────┘    │
│                                                      │
│  💡 提示: 您也可以直接访问 FlightAware 查看最新信息:  │
│     https://www.flightaware.com/live/airport/KPIT    │
└──────────────────────────────────────────────────────┘
```

#### E-02: HTTP 429 Too Many Requests — 频率限制

**触发条件**：短时间内请求过多，FlightAware 返回 429。

**后端处理**：

```python
# 伪代码
if response.status_code == 429:
    retry_after = int(response.headers.get("Retry-After", 60))
    log.warning(f"触发频率限制，等待 {retry_after} 秒后重试")
    await asyncio.sleep(retry_after)
    # 重试一次，仍失败则返回缓存
```

**前端展示**：

```
┌──────────────────────────────────────────────────┐
│  ⏳ 请求过于频繁                                  │
│                                                  │
│  FlightAware 的访问频率限制已触发。               │
│  系统将在 {N} 秒后自动重试。                      │
│                                                  │
│  当前展示的是上次查询的缓存数据。                  │
│  💡 建议将自动刷新间隔调大（如 10 分钟）以避免此问题。│
└──────────────────────────────────────────────────┘
```

#### E-03: HTTP 5xx — FlightAware 服务端故障

**前端展示**：

```
┌──────────────────────────────────────────────────┐
│  🔴 FlightAware 服务暂时不可用                    │
│                                                  │
│  FlightAware 目前返回服务器错误 (HTTP 500)。      │
│  这不是我们系统的问题，请稍后再试。               │
│                                                  │
│  📦 以下是上次缓存的数据供参考。                   │
└──────────────────────────────────────────────────┘
```

#### E-04: 连接超时 / DNS 解析失败

**后端处理**：设置 15 秒超时，超时后返回缓存数据。

**前端展示**：

```
┌──────────────────────────────────────────────────┐
│  🌐 网络连接超时                                  │
│                                                  │
│  无法在 15 秒内连接到 FlightAware。               │
│  请检查您的网络连接。                             │
│                                                  │
│  [🔄 重试]                                       │
└──────────────────────────────────────────────────┘
```

#### E-05: Cloudflare JS Challenge 页面

**触发条件**：响应 HTML 包含 Cloudflare 验证页面特征（如 `cf-challenge-running`、`Just a moment...`）。

**后端处理**：

```python
def is_cloudflare_challenge(html: str) -> bool:
    """检测响应是否为 Cloudflare 验证页面"""
    indicators = [
        "cf-challenge-running",
        "cf_chl_opt",
        "Just a moment...",
        "Checking your browser",
        "DDoS protection by Cloudflare",
    ]
    return any(indicator in html for indicator in indicators)
```

**处理流程**：自动降级到 Playwright（可绕过大部分 CF challenge）→ 成功则正常解析 → 失败则返回缓存。

**前端展示**：与 E-01 相同的 "数据获取受限" 提示。

#### E-06: XPath 表达式匹配失败 — 网页改版 ⚠️ 关键

**触发条件**：XPath 表达式在当前 HTML 上返回空结果，但 HTML 本身已成功获取（非网络问题）。

**这是爬虫方案最核心的风险**。处理必须同时面向 **用户** 和 **开发者** 两个角色：

**后端处理**：

```python
# 伪代码
def parse_with_fallback(html, xpath_chain):
    """
    xpath_chain: {"primary": "...", "fallback1": "...", "fallback2": "...", "regex": "..."}
    """
    for level, xpath_expr in xpath_chain.items():
        result = tree.xpath(xpath_expr)
        if result:
            return result, level  # 返回结果和命中级别

    # 所有 XPath 均失败
    raise XPathMatchFailure(
        field_name="flight_number",
        xpath_version=XPATH_VERSION,
        html_snapshot_path=save_snapshot(html),  # 保存 HTML 快照
    )
```

**开发者告警（日志/控制台）**：

```
╔══════════════════════════════════════════════════════════════╗
║  ⚠️  XPATH MATCH FAILURE ALERT                              ║
║                                                              ║
║  Field:        flight_number (A-01)                          ║
║  XPath Version: 1.0.0                                        ║
║  Tried:        primary → fallback1 → fallback2 → regex       ║
║  All returned:  empty result                                 ║
║                                                              ║
║  HTML Snapshot saved to: ./snapshots/2026-06-10_143215.html  ║
║                                                              ║
║  🔧 ACTION REQUIRED:                                         ║
║     1. 打开快照文件检查 FlightAware 页面结构是否变更          ║
║     2. 更新 xpath_config.py 中对应字段的 XPath 表达式        ║
║     3. 递增 XPATH_VERSION                                    ║
╚══════════════════════════════════════════════════════════════╝
```

**前端展示**：

```
┌──────────────────────────────────────────────────┐
│  ⚠️ 部分数据解析异常                              │
│                                                  │
│  以下字段未能从 FlightAware 页面中提取:           │
│  • 航班号                                        │
│  • 预计到达时间                                   │
│                                                  │
│  可能原因: FlightAware 更新了页面结构。           │
│  已自动通知开发团队处理。                         │
│                                                  │
│  📦 以下是可正常解析的部分数据:                    │
│  • 天气: MVFR — Light rain                       │
│  • 到达航班状态: 正常                             │
└──────────────────────────────────────────────────┘
```

#### E-07: XPath 返回空值 / None

**处理策略**：该字段标记为 `None`，在前端显示为 "暂无数据" 而非空白或崩溃。

```python
# 数据模型中的字段定义
@dataclass
class FlightInfo:
    flight_number: Optional[str] = None
    origin: Optional[str] = None
    scheduled_arr: Optional[str] = None
    estimated_arr: Optional[str] = None
    status: Optional[str] = None
    delay_minutes: Optional[int] = None
```

#### E-08: 数据格式不符合预期

**触发条件**：XPath 提取到文本但无法解析（如时间字段出现 "Landed 2h ago" 而非 "03:05 PM"）。

**处理**：使用正则表达式尝试提取可用信息，失败则保留原始文本并标记为 `raw_text`。

```python
def parse_time(time_str: str) -> Optional[datetime]:
    """多模式时间解析"""
    patterns = [
        (r'(\d{1,2}:\d{2}[AP]M)\s*(\w{2,3})', "%I:%M%p %Z"),   # "03:05PM EDT"
        (r'(\d{1,2}:\d{2})', "%H:%M"),                           # "15:05"
        (r'Landed\s*(\d+)h\s*ago', None),                        # "Landed 2h ago" → 特殊处理
    ]
    for pattern, fmt in patterns:
        match = re.search(pattern, time_str)
        if match and fmt:
            return datetime.strptime(match.group(0), fmt)
        elif match and not fmt:
            return None  # 标记为特殊状态，不作为时间使用
    return None  # 无法解析
```

#### E-09: DOM 结构指纹突变

**触发条件**：每次解析成功后计算目标区域的结构指纹（标签数量、嵌套深度），本次指纹与上次差异超过阈值。

**处理**：即使 XPath 仍然能匹配到结果，也发出预警（可能匹配到了错误的元素）。

```python
def compute_dom_fingerprint(element) -> str:
    """计算 DOM 子树的结构指纹"""
    tag_count = len(element.xpath('.//*'))
    depth = max(len(ancestor) for ancestor in element.xpath('.//ancestor::*'))
    return f"tags={tag_count}:depth={depth}"

# 指纹变化阈值
FINGERPRINT_DRIFT_THRESHOLD = 0.3  # 30% 变化视为突变
```

#### E-10: 无效机场代码

**前端校验（实时）**：

```python
# Streamlit 输入框实时校验
airport_code = st.text_input("机场代码", max_chars=4).upper()

if airport_code and not re.match(r'^[A-Z]{3,4}$', airport_code):
    st.error("❌ 机场代码应为 3-4 位英文字母（如 PIT 或 KPIT）")
elif airport_code and airport_code not in KNOWN_AIRPORTS:
    st.warning(f"⚠️ 未识别的机场代码 '{airport_code}'，仍将尝试查询...")
```

#### E-12: 查询航班不存在

**触发条件**：用户输入了航班号，但 XPath 抓取的所有到达航班中没有匹配项。

**前端展示**：

```
┌──────────────────────────────────────────────────┐
│  🔍 未找到航班 UA9999                             │
│                                                  │
│  在 KPIT 的当前到达航班列表中未找到 UA9999。      │
│                                                  │
│  可能原因:                                       │
│  • 航班号输入有误，请检查后重试                   │
│  • 该航班尚未被列入（可能还未起飞）               │
│  • 该航班已降落并从列表中移除                     │
│                                                  │
│  📋 以下是当前所有到达航班，供您参考:             │
│  [展示完整到达航班表格]                           │
└──────────────────────────────────────────────────┘
```

### 3.3 异常处理优先级矩阵

| 优先级 | 异常编号 | 处理原则 | 用户感知 |
|--------|---------|---------|---------|
| P0 致命 | E-06, E-13 | 阻断主流程，展示缓存 + 告警开发者 | "部分数据解析异常" |
| P1 严重 | E-01, E-02, E-05 | 自动重试 + 降级 + 展示缓存 | "数据获取受限" |
| P2 中等 | E-03, E-04 | 展示缓存 + 提供外部链接 | "服务暂时不可用" |
| P3 轻微 | E-07, E-08, E-12 | 该字段标为 "暂无数据" | 仅该字段缺失 |
| P4 提示 | E-09, E-10, E-11 | 日志告警 / 输入校验提示 | 输入框下方红字 |

---

## 四、界面非功能性需求

### 4.1 Loading 状态设计

**核心原则**：爬虫抓取通常需要 3-15 秒，期间用户必须看到明确的进度反馈，绝不能出现"点了没反应"的情况。

#### 4.1.1 主 Loading 动画

```python
# Streamlit 实现
with st.spinner("🔍 正在前往 FlightAware 深度扫描实时数据..."):
    # 爬虫执行期间，此 spinner 会持续旋转
    result = spider_engine.fetch(airport_code)
```

#### 4.1.2 分阶段进度提示

```
┌──────────────────────────────────────────────────────┐
│                                                      │
│  🔍 正在前往 FlightAware 深度扫描实时数据...          │
│                                                      │
│  ✅ 已连接 FlightAware (1.2s)                        │
│  ✅ 页面加载完成 (3.4s)                               │
│  🔄 正在解析天气数据...                               │
│  ⬜ 正在解析到达航班...                               │
│  ⬜ 正在匹配关注航班...                               │
│                                                      │
│  ████████████░░░░░░░░░  60%                          │
│                                                      │
└──────────────────────────────────────────────────────┘
```

#### 4.1.3 各阶段耗时预期与超时设置

| 阶段 | 预期耗时 | 超时阈值 | 超时处理 |
|------|---------|---------|---------|
| 建立连接 | 0.5-2s | 15s | 网络超时提示 |
| 页面下载 | 1-5s | 15s | 同上 |
| XPath 天气解析 | <0.1s | 5s | 天气字段标为暂无 |
| XPath 航班解析 | 0.1-1s | 5s | 航班字段标为暂无 |
| 数据清洗与匹配 | <0.5s | 5s | 展示原始数据 |
| **端到端总耗时** | **2-10s** | **30s** | 整体超时提示 |

### 4.2 自动刷新机制

```python
# Streamlit 自动刷新实现
import time

REFRESH_INTERVAL = st.session_state.get("refresh_interval", 300)  # 默认 5 分钟

# 页面底部显示
st.caption(f"🔄 自动刷新间隔: {REFRESH_INTERVAL // 60} 分钟 | "
           f"🕐 上次更新: {last_fetch_time}")

# 自动刷新触发
time.sleep(REFRESH_INTERVAL)
st.rerun()
```

**刷新策略约束**：

| 规则 | 说明 |
|------|------|
| 最小间隔 | 60 秒（防止触发频率限制） |
| 默认间隔 | 300 秒（5 分钟） |
| 最大间隔 | 1800 秒（30 分钟） |
| 失败后退避 | 连续失败时自动翻倍间隔，最长 30 分钟 |
| 页面不可见时 | 浏览器标签页非激活时暂停刷新（节省资源） |

### 4.3 数据缓存策略

```python
# 缓存设计
@st.cache_data(ttl=300)  # Streamlit 内置缓存，5 分钟过期
def fetch_airport_data(airport_code: str) -> AirportData:
    """带缓存的机场数据获取"""
    return spider_engine.fetch(airport_code)

# 缓存层级:
# L1: Streamlit session_state (单次会话)
# L2: st.cache_data (跨会话，带 TTL)
# L3: HTML 快照文件 (./snapshots/，持久化)
```

### 4.4 响应式布局要求

| 视口宽度 | 布局策略 |
|---------|---------|
| ≥ 768px (桌面) | 双栏布局：左侧输入面板，右侧数据展示 |
| < 768px (移动端) | 单栏布局：输入面板折叠到顶部，数据纵向排列 |

### 4.5 可访问性要求

| 要求 | 实现方式 |
|------|---------|
| 颜色不是唯一信息载体 | 除颜色外，同时使用 emoji 图标和文字标签 |
| 关键操作有确认 | "查询" 按钮点击后有明确的视觉反馈 |
| 错误信息可读 | 所有错误提示使用中文，避免显示技术性堆栈信息 |

---

## 五、数据模型定义

### 5.1 核心数据结构

```python
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List
from enum import Enum

class FlightRule(Enum):
    VFR = "VFR"
    MVFR = "MVFR"
    IFR = "IFR"
    LIFR = "LIFR"
    UNKNOWN = "Unknown"

class FetchStatus(Enum):
    SUCCESS = "success"                    # 完全成功
    PARTIAL = "partial"                    # 部分字段缺失
    CACHED = "cached"                      # 使用缓存数据
    FAILED = "failed"                      # 完全失败

@dataclass
class WeatherInfo:
    """天气信息 — 对应字段 W-01 ~ W-05"""
    flight_rules: Optional[FlightRule] = None      # W-01
    remarks: Optional[str] = None                   # W-02
    metar_raw: Optional[str] = None                 # W-03
    temperature: Optional[str] = None               # W-04
    wind: Optional[str] = None                      # W-05
    fetch_time: Optional[datetime] = None           # 抓取时间

@dataclass
class FlightInfo:
    """航班信息 — 对应字段 A-01 ~ A-06 或 D-01 ~ D-03"""
    flight_number: Optional[str] = None             # A-01 / D-01
    origin: Optional[str] = None                    # A-02
    destination: Optional[str] = None               # D-02
    scheduled_arrival: Optional[str] = None         # A-03
    estimated_arrival: Optional[str] = None         # A-04
    actual_departure: Optional[str] = None          # A-06
    status: Optional[str] = None                    # A-05 / D-03
    delay_minutes: Optional[int] = None             # 计算得出
    is_highlighted: bool = False                    # 是否为用户关注航班

@dataclass
class AirportData:
    """机场完整数据 — 聚合根"""
    icao_code: str                                  # 机场 ICAO 代码
    airport_name: Optional[str] = None              # 机场全名
    weather: WeatherInfo = field(default_factory=WeatherInfo)
    arrivals: List[FlightInfo] = field(default_factory=list)
    departures: List[FlightInfo] = field(default_factory=list)
    fetch_status: FetchStatus = FetchStatus.SUCCESS
    error_messages: List[str] = field(default_factory=list)
    xpath_version: str = ""                         # 使用的 XPath 版本
    fetch_timestamp: Optional[datetime] = None      # 抓取时间戳
    html_snapshot_path: Optional[str] = None        # HTML 快照路径

@dataclass
class PickupAdvice:
    """接机建议 — 智能决策输出"""
    recommended_buffer_minutes: int = 0             # 建议缓冲时间
    recommended_departure_time: Optional[str] = None # 建议出发时间
    action_advice: str = ""                         # 文字建议
    weather_alert_level: str = "normal"             # normal / warning / danger
    notification_text: str = ""                     # 渲染好的通知文案
```

### 5.2 数据流向与类型转换

```
XPath 提取 (str) → 清洗 (str) → 类型转换 (typed) → 校验 (validated) → 存储 (dataclass)

示例链路:
  "03:05PM EDT"  →  strip()  →  datetime(15:05)  →  ✓ 合法时间  →  FlightInfo.estimated_arrival
  "MVFR"         →  strip()  →  FlightRule.MVFR  →  ✓ 合法枚举  →  WeatherInfo.flight_rules
  ""             →  strip()  →  None             →  ⚠ 空值      →  FlightInfo.origin = None
  "garbage!!!"   →  strip()  →  None             →  ✗ 无法解析  →  标记为 raw_text
```

---

## 六、模块接口契约

### 6.1 爬虫引擎接口

```python
class SpiderEngine:
    """爬虫引擎 — 对外唯一接口"""

    def fetch(self, airport_code: str, flight_number: Optional[str] = None) -> AirportData:
        """
        抓取指定机场的航班与天气数据。

        Args:
            airport_code: 机场代码 (IATA 3位 或 ICAO 4位)
            flight_number: 可选，关注的航班号

        Returns:
            AirportData: 包含天气、到达航班、出发航班的完整数据

        Raises:
            Never raises — 所有异常内部捕获，通过 AirportData.fetch_status 和
            AirportData.error_messages 向上调用方报告
        """
        pass
```

### 6.2 数据处理层接口

```python
class DataProcessor:
    """数据处理 — 航班匹配、时间计算、建议生成"""

    def match_flight(self, flights: List[FlightInfo], flight_number: str) -> Optional[FlightInfo]:
        """在航班列表中匹配用户关注的航班"""
        pass

    def calculate_delay(self, scheduled: str, estimated: str) -> int:
        """计算延误分钟数"""
        pass

    def generate_advice(self, weather: WeatherInfo, flight: Optional[FlightInfo],
                        travel_time_minutes: int) -> PickupAdvice:
        """生成接机建议（缓冲时间 + 通知文案）"""
        pass
```

### 6.3 模块间调用关系

```
Streamlit UI (app.py)
       │
       │  调用 fetch()
       ▼
SpiderEngine (spider/)
       │
       │  内部调用
       ├──▶ Fetcher.fetch_html()          → 原始 HTML
       │       ├── requests 轨道
       │       └── playwright 轨道
       │
       ├──▶ Parser.parse_weather()        → WeatherInfo
       ├──▶ Parser.parse_arrivals()       → List[FlightInfo]
       └──▶ Parser.parse_departures()     → List[FlightInfo]
       │
       │  返回 AirportData
       ▼
DataProcessor (processor/)
       │
       ├──▶ match_flight()                → 关注航班
       ├──▶ calculate_delay()             → 延误分钟数
       └──▶ generate_advice()             → PickupAdvice
       │
       │  返回渲染数据
       ▼
Streamlit UI (app.py) → 渲染展示
```

---

## 七、版本演进路线

| 版本 | 范围 | 核心交付 |
|------|------|---------|
| v0.1 | Phase 1 | 爬虫 + XPath 跑通，CLI 输出 |
| v0.5 | Phase 2 | Streamlit UI 可用，完整交互 |
| v1.0 | Phase 3 | 多机场、缓存、预警、文档 |
| v1.1 | 迭代 | IATA→ICAO 完整映射表、代理池、更多机场 |

---

## 八、验收标准 (Acceptance Criteria)

### 8.1 Phase 1 验收标准

- [ ] 以 KPIT 为测试目标，`requests + 伪装` 成功获取 HTML（非 403）
- [ ] 成功用 XPath 提取出飞行规则字段（值为 VFR/MVFR/IFR/LIFR 之一）
- [ ] 成功用 XPath 提取出天气备注字段
- [ ] 成功用 XPath 提取出至少 3 条到达航班记录（含航班号、时间、状态）
- [ ] Playwright 备选方案可独立运行并返回相同结构数据
- [ ] 所有 XPath 表达式集中在 `xpath_config.py` 中
- [ ] 自定义异常类可正确捕获并携带诊断信息

### 8.2 Phase 2 验收标准

- [ ] 用户输入机场代码后 30 秒内看到结果或友好错误提示
- [ ] Loading 动画在爬虫执行期间持续可见
- [ ] 天气飞行规则以颜色编码展示（绿/黄/红/紫）
- [ ] 延误航班以醒目方式高亮
- [ ] 未找到航班时展示 "未找到" 提示 + 全部航班列表
- [ ] 自动刷新功能正常工作

### 8.3 Phase 3 验收标准

- [ ] 可同时监控 2 个以上机场
- [ ] 使用缓存数据时展示 "数据可能过期" 提示
- [ ] 通知文案可一键复制
- [ ] XPath 失败时日志中包含快照路径和诊断信息

---

> **📌 本文档为后续编码的最高准则。任何代码实现必须严格遵循本 PRD 定义的数据模型、接口契约和异常处理规范。**
