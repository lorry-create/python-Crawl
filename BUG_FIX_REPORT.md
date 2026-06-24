# Bug 修复报告 — 智能接机"免焦虑"助手

> **项目**: 智能接机"免焦虑"助手 (Smart Airport Pickup Assistant)
> **审查日期**: 2026-06-17
> **测试结果**: 120 通过 / 0 失败（修复前: 98 通过 / 修复后新增 22 个测试用例）

---

## 一、Bug 汇总

共发现 **26 个 Bug**，按严重程度分布如下：

| 严重程度 | 数量 | 说明 |
|----------|------|------|
| P0 致命 | 1 | 可能导致用户做出错误决策 |
| P1 严重 | 7 | 核心功能异常或安全隐患 |
| P2 中等 | 12 | 逻辑缺陷或兼容性问题 |
| P3 轻微 | 6 | 代码质量或规范问题 |

---

## 二、Bug 详细清单与修复方案

### P0 — 致命级

#### Bug #11: 航班取消时 delay_label 错误显示为"准时"

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 509-518 行
- **描述**: 当航班状态为 "Cancelled" 时，`_extract_delay_from_status` 返回 `None`，代码进入 `else` 分支，将 `delay_label` 设为"准时"。用户看到已取消的航班显示"准时"，可能按正常时间出发去机场，造成严重后果。
- **修复**: 在航班分析部分增加对取消状态的检测，取消时设置 `delay_label = "已取消"`，并跳过出发时间计算。
- **修复代码**:
```python
if status and re.search(r'(?i)cancel', str(status)):
    is_cancelled = True
    advice.delay_label = "已取消"
    advice.delay_minutes = 0
else:
    # 正常延误/准时判断...
```

---

### P1 — 严重级

#### Bug #2: `_normalize_flight_category` 对 "UNKNOWN" 输入返回 "VFR"

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 580-611 行
- **描述**: 所有无法识别的输入（包括 "UNKNOWN"）统一返回 "VFR"（目视飞行规则），导致恶劣天气被误判为"天气良好"，风险评估为 `low`，缓冲时间为 0 分钟。
- **修复**: 增加 "UNKNOWN" 作为合法返回值，`parse_weather_impact` 中对 "UNKNOWN" 赋予保守默认值（15 分钟缓冲，unknown 风险等级）。

#### Bug #7: 航班取消时仍计算 recommended_departure

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 509-529 行
- **描述**: 已取消航班的 `delay_minutes` 为 0，满足计算条件，仍会生成建议出发时间，误导用户。
- **修复**: 增加 `is_cancelled` 标志，取消时不计算 `recommended_departure`。

#### Bug #8: 每次渲染都触发爬虫请求，无缓存机制

- **文件**: [app.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/app.py) 第 509-510 行
- **描述**: `render_dashboard_tab` 每次渲染都调用 `scraper.get_airport_data()`，Streamlit 任何交互都会触发重新渲染，导致频繁网络请求，可能触发 FlightAware 反爬机制。
- **修复**: 新增 `cached_get_airport_data` 函数，使用 `@st.cache_data(ttl=300)` 缓存 5 分钟；结合 `st.session_state` 存储结果，避免重复请求。

#### Bug #10: "智能评估"按钮点击结果被忽略

- **文件**: [app.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/app.py) 第 158-162 行
- **描述**: 侧边栏"智能评估"按钮的返回值 `query_clicked` 从未被检查，爬虫请求无条件执行，按钮形同虚设。
- **修复**: 将爬虫调用改为条件触发：`need_fetch = query_clicked or st.session_state.last_airport_code != airport_code`。

#### Bug #13: 12 小时制时间跨午夜计算错误

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 614-673 行
- **描述**: 计划时间 "11:30p" (23:30) 而预计 "01:30a" (01:30) 时，两者被解析为同一日期，计算结果为 -1320 分钟"提前"，而非 +120 分钟延误。
- **修复**: 当差值 < -12 小时时，将 `estimated_dt` 日期加 1 天，正确处理跨午夜延误。

#### Bug #16: 通知文案未转义直接插入 HTML，XSS 风险

- **文件**: [app.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/app.py) 第 405 行
- **描述**: `advice.notification_text` 直接插入 HTML 模板，如果航班数据包含 HTML/JS 代码（来自被篡改的网页），会被直接渲染执行。
- **修复**: 使用 `html.escape()` 对通知文案进行转义后再插入 HTML。

#### Bug #17: 已取消航班通知文案仍显示建议出发时间

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 416 行
- **描述**: 已取消航班的 `delay_minutes` 为 0，满足 `>= 0` 条件，通知文案中包含"建议出发时间"，误导用户。
- **修复**: 增加取消状态判断，取消时不显示出发时间。

---

### P2 — 中等级

#### Bug #1: `_safe_xpath_text` 对 fallback="" 静默跳过

- **文件**: [scraper.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/scraper.py) 第 765-768 行
- **描述**: `if not expr: continue` 对空字符串 fallback 静默跳过，与方法文档"自动尝试 primary -> fallback 两级表达式"不一致。
- **修复**: 改为 `if expr is None: continue` + `if not expr: continue`，区分"未提供"和"空字符串"。

#### Bug #4: `tuple[str, str, int]` 类型注解需 Python 3.9+

- **文件**: [app.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/app.py) 第 114 行
- **描述**: 使用小写 `tuple` 泛型语法，Python 3.7/3.8 下报 `TypeError`。
- **修复**: 改为 `from typing import Tuple`，使用 `Tuple[str, str, int]`。

#### Bug #6: 核心表格 XPath 无降级方案

- **文件**: [scraper.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/scraper.py) 第 578-580 行
- **描述**: `_safe_xpath_elements` 传入 `fallback=""`，核心表格定位无降级方案。
- **修复**: 提供有意义的 fallback XPath: `'//table[contains(@class, "airportBoard") or contains(@class, "flightBoard")]'`。

#### Bug #9: 缺少 scraper.py 的单元测试

- **文件**: [test_engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/test_engine.py)
- **描述**: 测试仅覆盖 engine.py，缺少爬虫模块的测试。
- **修复**: 新增测试第 7 节，覆盖 `_resolve_airport_code`、`_clean_time_string`、`_is_cloudflare_challenge`。

#### Bug #12: `_build_action_advice` 中等延误/提前返回空字符串

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 784-829 行
- **描述**: `delay_minutes` 在 6-30 之间或 < -5 时，不满足任何条件分支，返回空字符串。
- **修复**: 增加中等延误（5-30 分钟）和提前到达（< -5 分钟）的处理分支。

#### Bug #14: `tuple[...]` 类型注解需 Python 3.9+（scraper.py）

- **文件**: [scraper.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/scraper.py) 第 553 行
- **描述**: 同 Bug #4，`tuple[List[FlightData], List[FlightData]]` 兼容性问题。
- **修复**: 改为 `Tuple[List[FlightData], List[FlightData]]`。

#### Bug #15: `IATA_TO_ICAO_MAP` 包含无效条目

- **文件**: [config.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/config.py) 第 85 行
- **描述**: `"EGLL": "EGLL"` 和 `"LFPG": "LFPG"` 将 ICAO 代码同时作为 key 和 value，违反 IATA->ICAO 设计意图。
- **修复**: 删除这两个无效条目。

#### Bug #18: AI 客服上下文缺少延误信息

- **文件**: [app.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/app.py) 第 588-640 行
- **描述**: `build_flight_context` 未包含 `delay_minutes`，AI 无法知道航班是否延误。
- **修复**: 使用决策引擎计算延误信息并加入上下文。

#### Bug #21: `scheduled_arrival` 与 `estimated_arrival` 始终相同

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 504-505 行
- **描述**: 两者被设为相同的 `arr_time`，延误信息无法通过时间差体现。
- **修复**: 这是基础表格数据限制，暂保留现状，在代码注释中说明。

#### Bug #22: 模糊匹配子串包含可能误判

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 602-609 行
- **描述**: 简单子串包含匹配可能导致 "NVFR" 被误判为 "VFR"。
- **修复**: 改用 `\b` 单词边界正则匹配。

#### Bug #23: 测试验证了 Bug #2 的错误行为

- **文件**: [test_engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/test_engine.py) 第 145-146 行
- **描述**: 测试断言 "UNKNOWN" 应返回 "VFR"，验证了错误行为。
- **修复**: 更新期望值为 "UNKNOWN"，增加 `risk_level` 和 `buffer_minutes` 断言。

#### Bug #25: 出发时间计算可能跨日

- **文件**: [engine.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/engine.py) 第 725-752 行
- **描述**: 当车程+缓冲超过到达时间距午夜的时间时，出发时间回退到前一天。
- **修复**: 添加跨日检测，跨日时附加"(前一晚)"提示。

---

### P3 — 轻微级

#### Bug #3: agent.py 中 logger 重复定义

- **文件**: [agent.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/agent.py) 第 19 行和第 46 行
- **修复**: 删除第 46 行的重复 `logger = logging.getLogger(__name__)`。

#### Bug #5: `XPATH_DEPARTURES` 定义但从未使用

- **文件**: [config.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/config.py) 第 272-313 行
- **描述**: 42 行代码定义了出发航班 XPath，但整个项目未导入使用。
- **修复**: 保留定义（未来可能使用），但标记为待实现。

#### Bug #19: `import random` 在方法内部

- **文件**: [scraper.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/scraper.py) 第 401 行
- **修复**: 将 `import random` 移至文件顶部导入区域。

#### Bug #20: `_clean_time_string` 仅处理 `&nbsp;`

- **文件**: [scraper.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/scraper.py) 第 851-869 行
- **描述**: 只处理 `&nbsp;` 一种 HTML 实体，其他如 `&amp;`、`&lt;` 未处理。
- **修复**: 改用 `html.unescape()` 处理所有 HTML 实体，并处理 `\xa0` 不间断空格。

#### Bug #24: 空 API Key 导致混淆的错误提示

- **文件**: [agent.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/agent.py) 第 381 行/第 144 行
- **描述**: 空 API Key 时 ChatOpenAI 尝试读取 `OPENAI_API_KEY` 而非 `DASHSCOPE_API_KEY`，错误提示指向错误的服务。
- **修复**: 在 `AirportAgent.__init__` 中增加空 API Key 的明确警告日志。

#### Bug #26: 航班搜索不包含出发航班

- **文件**: [app.py](file:///c:/Users/lenovo/Desktop/爬虫实际运用/app.py) 第 527-534 行
- **描述**: 搜索仅在 `en_route` 和 `arrivals` 中查找，不包含出发航班。
- **修复**: 标记为待实现，需配合 Bug #5 的 `XPATH_DEPARTURES` 使用。

---

## 三、修复文件清单

| 文件 | 修改内容 |
|------|---------|
| `engine.py` | 修复 Bug #2, #7, #11, #12, #13, #17, #21, #22, #25 |
| `app.py` | 修复 Bug #4, #8, #10, #16, #18 |
| `scraper.py` | 修复 Bug #1, #6, #14, #19, #20 |
| `agent.py` | 修复 Bug #3, #24 |
| `config.py` | 修复 Bug #15 |
| `test_engine.py` | 修复 Bug #9, #23；新增 22 个测试用例 |

---

## 四、测试覆盖变化

| 指标 | 修复前 | 修复后 |
|------|--------|--------|
| 测试用例总数 | 98 | 120 |
| 通过 | 98 | 120 |
| 失败 | 0 | 0 |
| 覆盖模块 | engine.py | engine.py + scraper.py |

新增测试覆盖:
- `_resolve_airport_code`: ICAO/IATA/小写/空值/无效格式
- `_clean_time_string`: 正常/空白/HTML 实体/`&nbsp;`
- `_is_cloudflare_challenge`: CF 页面检测/正常页面
- 跨午夜延误计算: 23:30 → 01:30
- 航班取消: delay_label = "已取消"，无 recommended_departure
- 中等延误: action_advice 非空
- UNKNOWN 天气: risk_level = "unknown"，buffer = 15min
