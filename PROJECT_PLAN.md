# 🛬 智能接机"免焦虑"助手 — 项目总体规划与架构设计

## 一、项目概述

**目标**：构建一个纯 Python 全栈 Web 应用，通过爬虫直接从 FlightAware 网站抓取航班与天气数据，为接机人员提供实时航班动态和机场天气状况，消除接机焦虑。

**核心约束**：不使用任何第三方天气/航班 API，所有数据 100% 来源于 FlightAware 网页爬取 + XPath 解析。

---

## 二、技术栈确认

| 层级 | 技术选型 | 说明 |
|------|---------|------|
| 前端 UI | Streamlit | 纯 Python 构建交互式 Web 界面 |
| 后端逻辑 | Python 3.13 | 业务逻辑、数据处理 |
| HTTP 请求 | requests + 浏览器指纹伪装 | 轻量方案（主方案） |
| 备选渲染 | Playwright (headless Chromium) | 应对 JS 动态渲染场景 |
| HTML 解析 | lxml + XPath | 精确匹配 DOM 节点 |
| 定时刷新 | Streamlit 自动刷新 + asyncio | 周期性重新抓取 |

> **环境现状**：`lxml 6.0.2` 和 `requests 2.32.5` 已安装；`streamlit` 和 `playwright` 需要安装。

---

## 三、数据流向架构图

```
┌─────────────────────────────────────────────────────────────────┐
│                        Streamlit 前端                           │
│  ┌───────────┐    ┌──────────────┐    ┌──────────────────────┐  │
│  │ 用户输入   │───▶│ 机场代码输入框 │───▶│ 航班号输入框（可选）  │  │
│  │ IATA/ICAO │    │ 如: KPIT     │    │ 如: UA1234           │  │
│  └───────────┘    └──────┬───────┘    └──────────┬───────────┘  │
│                          │                        │              │
│                          ▼                        ▼              │
│  ┌──────────────────────────────────────────────────────────┐   │
│  │                   触发按钮 "查询"                          │   │
│  └────────────────────────┬─────────────────────────────────┘   │
└───────────────────────────┼─────────────────────────────────────┘
                            │
                            ▼
┌───────────────────────────────────────────────────────────────────┐
│                     爬虫调度层 (Spider Scheduler)                  │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ Step 1: 构造请求                                              │  │
│  │   • URL: https://www.flightaware.com/live/airport/{ICAO}     │  │
│  │   • Headers: 完整浏览器指纹 (User-Agent, Accept, Cookie...)  │  │
│  │   • Session: requests.Session() 维持 Cookie 池               │  │
│  └──────────────────────────────┬──────────────────────────────┘  │
│                                 │                                 │
│                                 ▼                                 │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ Step 2: 发送请求 & 响应判断                                   │  │
│  │   • HTTP 200 → 进入 XPath 解析流程                            │  │
│  │   • HTTP 403/429 → 切换 User-Agent / 等待退避 / 降级 Playwright│ │
│  │   • 响应内容含 Cloudflare challenge → 走 Playwright 渲染路径   │  │
│  └──────────────────────────────┬──────────────────────────────┘  │
│                                 │                                 │
│                                 ▼                                 │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ Step 3: XPath 解析引擎                                        │  │
│  │                                                               │  │
│  │  HTML Document                                               │  │
│  │       │                                                      │  │
│  │       ├──▶ [天气区] XPath → Flight Rules (MVFR/IFR/VFR)      │  │
│  │       ├──▶ [天气区] XPath → Remarks (Light rain, Fog...)     │  │
│  │       ├──▶ [到达表] XPath → 航班号 / 出发地 / 预计到达时间     │  │
│  │       ├──▶ [到达表] XPath → 实际起飞时间 / 状态               │  │
│  │       └──▶ [出发表] XPath → 航班号 / 目的地 / 状态            │  │
│  │                                                               │  │
│  │  输出: 结构化 Python dict / dataclass                         │  │
│  └──────────────────────────────┬──────────────────────────────┘  │
│                                 │                                 │
└─────────────────────────────────┼─────────────────────────────────┘
                                  │
                                  ▼
┌───────────────────────────────────────────────────────────────────┐
│                     数据处理层 (Data Processor)                     │
│                                                                   │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────────┐   │
│  │ 时间标准化    │  │ 航班匹配      │  │ 天气状态映射            │   │
│  │ UTC→本地时间  │  │ 用户航班号    │  │ MVFR→🟡 IFR→🔴        │   │
│  │ 延误计算      │  │ vs 抓取结果   │  │ VFR→🟢 LIFR→🟣        │   │
│  └──────┬───────┘  └──────┬───────┘  └───────────┬────────────┘   │
│         │                 │                       │                │
│         └─────────────────┼───────────────────────┘                │
│                           ▼                                        │
│              ┌────────────────────────┐                            │
│              │   FlightInfo 数据对象   │                            │
│              │   flight_number: str   │                            │
│              │   origin: str          │                            │
│              │   scheduled_arr: time  │                            │
│              │   estimated_arr: time  │                            │
│              │   status: str          │                            │
│              │   delay_mins: int      │                            │
│              │   weather_rules: str   │                            │
│              │   weather_remarks: str │                            │
│              └───────────┬────────────┘                            │
└──────────────────────────┼────────────────────────────────────────┘
                           │
                           ▼
┌───────────────────────────────────────────────────────────────────┐
│                     Streamlit 渲染层                                │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ 🌤️ 天气概览面板                                               │  │
│  │   [机场名]  飞行规则: 🟡 MVFR  |  备注: Light rain showers   │  │
│  └─────────────────────────────────────────────────────────────┘  │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ ✈️ 关注航班面板                                               │  │
│  │   UA1234  Chicago → Pittsburgh                               │  │
│  │   计划到达: 14:30  |  预计到达: 15:05  |  延误: +35min 🔴    │  │
│  │   状态: En Route → Pittsburgh                                │  │
│  └─────────────────────────────────────────────────────────────┘  │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────────┐  │
│  │ 📋 到达航班列表（可展开）                                      │  │
│  │   [表格展示所有到达航班]                                       │  │
│  └─────────────────────────────────────────────────────────────┘  │
│                                                                   │
│  ⏱️ 自动刷新: 每 5 分钟  |  🕐 上次更新: 2026-06-10 14:32 CST    │
└───────────────────────────────────────────────────────────────────┘
```

---

## 四、爬虫与解析方案设计（核心）

### 4.1 FlightAware 反爬分析

经过实际探测，FlightAware 存在以下防护：

| 防护层 | 表现 | 应对策略 |
|--------|------|---------|
| User-Agent 检测 | 普通 requests 返回 403 | 完整浏览器指纹伪装 |
| Cloudflare JS Challenge | 部分地区触发 JS 验证 | Playwright headless 渲染 |
| Cookie / Session 追踪 | 无 Cookie 请求被拒 | requests.Session 自动管理 |
| 请求频率限制 | 高频访问触发 429 | 指数退避 + 请求间隔 |
| 动态内容加载 | 部分表格 JS 异步渲染 | Playwright 等待元素加载 |

### 4.2 双轨爬虫架构

采用 **"轻量优先，重装兜底"** 的双轨策略：

```
请求发起
   │
   ▼
┌──────────────────────────┐     成功      ┌──────────────┐
│  轨道 A: requests + 伪装  │──────────────▶│ XPath 解析    │
│  (快速, 低资源消耗)        │              └──────────────┘
└───────────┬──────────────┘
            │ 失败 (403/CF challenge)
            ▼
┌──────────────────────────┐     成功      ┌──────────────┐
│  轨道 B: Playwright 渲染  │──────────────▶│ XPath 解析    │
│  (慢速, 真实浏览器环境)    │              └──────────────┘
└───────────┬──────────────┘
            │ 也失败
            ▼
      返回错误 & 缓存上次数据
```

### 4.3 浏览器指纹伪装包设计

```python
# 核心思路：让 requests 发出的请求与真实 Chrome 浏览器完全一致
FAKE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/125.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;"
              "q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": "https://www.flightaware.com/",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "max-age=0",
}

# 使用 requests.Session 自动维持 Cookie
session = requests.Session()
session.headers.update(FAKE_HEADERS)
# 首次访问首页获取 Cookie，再请求目标页
session.get("https://www.flightaware.com/")
resp = session.get(f"https://www.flightaware.com/live/airport/{icao}")
```

### 4.4 XPath 解析模块设计

#### 4.4.1 XPath 表达式库（集中管理）

网页结构可能变化，因此所有 XPath 表达式集中存放在一个配置文件中，便于维护更新：

```python
# xpath_expressions.py
# 注意: 以下为预估表达式，Phase 1 实际抓取后根据真实 DOM 修正

XPATH_CONFIG = {
    # ===== 天气区域 =====
    "weather_container": '//div[contains(@class, "airportWeather")]',
    "flight_rules":      '//div[contains(@class, "airportWeather")]'
                         '//span[contains(text(), "VFR") or contains(text(), "IFR") '
                         'or contains(text(), "MVFR") or contains(text(), "LIFR")]/text()',
    "weather_remarks":   '//div[contains(@class, "airportWeather")]'
                         '//div[contains(@class, "remarks")]/text()',
    "metar_raw":         '//div[contains(@class, "airportWeather")]'
                         '//pre[contains(@class, "metar")]/text()',

    # ===== 到达航班表 =====
    "arrival_table":     '//table[contains(@class, "airportArrivals")]'
                         '//tbody/tr',
    "arrival_flight":    './/td[1]//a/text()',
    "arrival_origin":    './/td[2]//text()',
    "arrival_sched":     './/td[3]//text()',
    "arrival_est":       './/td[4]//text()',
    "arrival_status":    './/td[5]//text()',

    # ===== 出发航班表 =====
    "departure_table":   '//table[contains(@class, "airportDepartures")]'
                         '//tbody/tr',
    "departure_flight":  './/td[1]//a/text()',
    "departure_dest":    './/td[2]//text()',
    "departure_status":  './/td[5]//text()',
}
```

#### 4.4.2 XPath 健壮性策略

```
┌─────────────────────────────────────────────────────────┐
│              XPath 解析健壮性保障体系                      │
│                                                          │
│  1️⃣ 多级 XPath 降级链                                    │
│     精确 XPath → 模糊 XPath → 正则兜底                    │
│     (class名变了) → (标签结构还在) → (最后防线)            │
│                                                          │
│  2️⃣ XPath 版本快照                                       │
│     每次成功解析后，记录当前 XPath 版本号                   │
│     下次解析失败时，自动回退到上一个成功版本                 │
│                                                          │
│  3️⃣ 解析结果校验                                         │
│     • 天气字段必须是 VFR/MVFR/IFR/LIFR 之一               │
│     • 时间字段必须匹配 HH:MM 格式                         │
│     • 航班号字段不能为空                                   │
│     校验失败 → 标记为 "数据异常" 而非崩溃                   │
│                                                          │
│  4️⃣ DOM 结构指纹监控                                     │
│     每次抓取计算目标区域的 DOM 指纹 (标签数/层级深度)       │
│     指纹突变 → 日志告警 → 提示开发者更新 XPath             │
│                                                          │
│  5️⃣ 抓取快照存档                                         │
│     每次成功抓取保存原始 HTML 到 ./snapshots/              │
│     XPath 失败时可人工检查 HTML 结构变化                   │
└─────────────────────────────────────────────────────────┘
```

### 4.5 Playwright 降级方案

```python
# 当 requests 轨道失败时的 Playwright 方案
async def fetch_with_playwright(url: str) -> str:
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=FAKE_HEADERS["User-Agent"],
            viewport={"width": 1920, "height": 1080},
        )
        page = await context.new_page()
        await page.goto(url, wait_until="networkidle")
        # 等待关键元素出现
        await page.wait_for_selector(
            'div.airportWeather, table.airportArrivals',
            timeout=15000
        )
        html = await page.content()
        await browser.close()
        return html
```

---

## 五、项目文件结构

```
爬虫实际运用/
├── PROJECT_PLAN.md              ← 本文档
├── requirements.txt             ← 依赖清单
├── config.py                    ← 全局配置（刷新间隔、缓存时间等）
│
├── spider/                      ← 爬虫模块
│   ├── __init__.py
│   ├── fetcher.py               ← HTTP 请求层（requests + 指纹伪装）
│   ├── playwright_fetcher.py    ← 备选 Playwright 渲染层
│   ├── parser.py                ← XPath 解析引擎
│   ├── xpath_config.py          ← XPath 表达式集中管理
│   ├── models.py                ← 数据模型（dataclass）
│   └── exceptions.py            ← 自定义异常
│
├── processor/                   ← 数据处理模块
│   ├── __init__.py
│   ├── flight_matcher.py        ← 航班匹配与筛选
│   ├── time_utils.py            ← 时间标准化工具
│   └── weather_mapper.py        ← 天气状态映射
│
├── app.py                       ← Streamlit 主应用入口
├── pages/                       ← Streamlit 多页面
│   ├── 1_🔍_航班查询.py
│   └── 2_🌤_机场天气.py
│
├── snapshots/                   ← HTML 快照存档（调试用）
├── tests/                       ← 测试
│   ├── test_parser.py
│   └── test_fetcher.py
│
└── docs/                        ← 文档
    └── xpath_maintenance.md     ← XPath 维护指南
```

---

## 六、渐进式开发计划

### Phase 1：爬虫与 XPath 解析跑通 ⏱️ 预计 2-3 天

```
目标: 从 FlightAware 成功抓取一个机场的数据并用 XPath 解析出关键字段

里程碑:
  ✅ M1.1 - requests + 伪装成功获取 FlightAware 页面 HTML (非 403)
  ✅ M1.2 - Playwright 备选方案能成功渲染页面
  ✅ M1.3 - XPath 提取出天气飞行规则 (VFR/MVFR/IFR)
  ✅ M1.4 - XPath 提取出天气 Remarks
  ✅ M1.5 - XPath 提取出到达航班列表 (航班号、时间、状态)
  ✅ M1.6 - XPath 提取出指定航班的实际起飞/预计到达时间
  ✅ M1.7 - 数据模型 dataclass 定义完成，解析结果结构化输出

交付物:
  • spider/ 模块完整可用
  • CLI 测试脚本: python -m spider.cli KPIT
  • 输出示例:
    ┌─────────────────────────────────────┐
    │ Airport: KPIT - Pittsburgh Intl     │
    │ Weather: MVFR | Light rain          │
    │ ─────────────────────────────────── │
    │ UA1234  ORD→PIT  Est: 15:05 +35min │
    │ AA5678  DFW→PIT  Est: 16:20 On Time│
    └─────────────────────────────────────┘
```

### Phase 2：Streamlit 全栈 UI 构建 ⏱️ 预计 2-3 天

```
目标: 完成可交互的 Web 界面，用户输入机场代码即可看到完整信息

里程碑:
  ✅ M2.1 - Streamlit 基础页面框架搭建
  ✅ M2.2 - 机场代码输入 + 查询触发
  ✅ M2.3 - 天气概览面板（飞行规则 + 备注 + 可视化图标）
  ✅ M2.4 - 关注航班高亮卡片（延误红色、准时绿色）
  ✅ M2.5 - 到达/出发航班可展开列表
  ✅ M2.6 - 自动定时刷新（st.rerun / 每 5 分钟）
  ✅ M2.7 - 错误处理与加载状态展示
  ✅ M2.8 - 移动端响应式布局适配

交付物:
  • app.py + pages/ 完整可用
  • 启动命令: streamlit run app.py
  • 界面包含: 侧边栏输入、天气卡片、航班列表、状态指示
```

### Phase 3：完善与增强 ⏱️ 预计 2-3 天

```
目标: 提升用户体验和系统健壮性

里程碑:
  ✅ M3.1 - 多机场同时监控（并行爬取）
  ✅ M3.2 - 历史查询记录（本地 SQLite）
  ✅ M3.3 - 航班延误预警（阈值可配置，如延误 > 30 分钟高亮）
  ✅ M3.4 - 天气恶化预警（IFR/LIFR 出现时醒目提示）
  ✅ M3.5 - 抓取异常优雅降级（显示上次缓存数据 + "数据可能过期" 提示）
  ✅ M3.6 - 快照管理界面（查看历史 HTML，辅助 XPath 维护）
  ✅ M3.7 - 使用文档编写

交付物:
  • 完整功能的 Web 应用
  • README.md 使用指南
  • xpath_maintenance.md 维护手册
```

---

## 七、关键风险与应对

| 风险 | 影响 | 概率 | 应对措施 |
|------|------|------|---------|
| FlightAware 全站启用 Cloudflare 强验证 | requests 方案失效 | 中 | Playwright 兜底；考虑使用 undetected-chromedriver |
| 页面 DOM 结构大幅改版 | XPath 全部失效 | 低 | DOM 指纹监控 + 快照存档 + XPath 版本管理 |
| 请求频率被封 IP | 短时间无法访问 | 中 | 请求间隔 ≥ 30s + 代理池（如需要）+ 缓存策略 |
| Streamlit 并发限制 | 多用户同时查询卡顿 | 低 | 缓存 + 异步爬取 + st.cache_data |
| 天气数据在 METAR 中非结构化 | 解析困难 | 中 | METAR 标准格式解析库辅助 |

---

## 八、依赖安装清单

```bash
# 核心依赖
pip install streamlit requests lxml

# Playwright 备选方案
pip install playwright
playwright install chromium

# 可选增强
pip install python-dateutil   # 时间解析
pip install beautifulsoup4    # 备选解析器（lxml 的 fallback）
```

---

## 九、确认事项

在正式进入编码阶段前，请确认以下几点：

1. **目标机场**：是否有固定的常用机场代码？（如主要接 KPIT 匹兹堡国际机场，还是需要支持任意机场？）
2. **关注航班**：是否需要用户输入具体航班号进行追踪？还是只需展示所有到达航班？
3. **刷新频率**：5 分钟自动刷新是否合适？还是需要更频繁/更慢？
4. **部署方式**：本地运行即可，还是需要部署到服务器供多人访问？
5. **界面语言**：中文界面还是中英双语？

---

> 📌 **下一步**：确认本方案后，将从 Phase 1 开始，首先编写 `spider/` 模块的核心代码，以 KPIT 为测试目标，跑通整个 XPath 解析链路。
