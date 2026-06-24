"""
config.py — 智能接机"免焦虑"助手 · 全局配置中心

所有 FlightAware 爬虫相关的 URL 模板、浏览器指纹、XPath 表达式
集中管理于此文件。当 FlightAware 网页结构变更时，只需修改本文件。

使用方式:
    from config import FLIGHTAWARE_CONFIG
    url = FLIGHTAWARE_CONFIG["base_url"] + "/live/airport/KPIT"
"""

import os
from typing import Dict, Any

# ============================================================
# FlightAware 基础 URL 配置
# ============================================================

FLIGHTAWARE_BASE_URL: str = "https://www.flightaware.com"

# 航班动态页面: /live/airport/{ICAO_CODE}
AIRPORT_ACTIVITY_URL_TEMPLATE: str = FLIGHTAWARE_BASE_URL + "/live/airport/{icao}"

# 天气详情页面: /resources/airport/{ICAO_CODE}/weather
AIRPORT_WEATHER_URL_TEMPLATE: str = FLIGHTAWARE_BASE_URL + "/resources/airport/{icao}/weather"

# ============================================================
# 浏览器伪装 Headers（高仿真 Chrome 指纹）
# ============================================================

BROWSER_HEADERS: Dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;"
        "q=0.9,image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Referer": FLIGHTAWARE_BASE_URL + "/",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "max-age=0",
}

# 请求超时设置（秒）
REQUEST_TIMEOUT: int = 15

# 请求间隔（秒），防止触发频率限制
REQUEST_INTERVAL: float = 2.0

# 最大重试次数
MAX_RETRIES: int = 3

# ============================================================
# IATA → ICAO 机场代码映射（美国常用机场）
# 美国机场 ICAO = "K" + IATA，此表覆盖非标准情况
# ============================================================

IATA_TO_ICAO_MAP: Dict[str, str] = {
    # 美国主要机场（标准 K 前缀）
    "JFK": "KJFK", "LAX": "KLAX", "ORD": "KORD", "ATL": "KATL",
    "DFW": "KDFW", "DEN": "KDEN", "SFO": "KSFO", "SEA": "KSEA",
    "MIA": "KMIA", "BOS": "KBOS", "MSP": "KMSP", "DTW": "KDTW",
    "PHL": "KPHL", "LGA": "KLGA", "IAD": "KIAD", "DCA": "KDCA",
    "PIT": "KPIT", "STL": "KSTL", "BWI": "KBWI", "TPA": "KTPA",
    "SAN": "KSAN", "PDX": "KPDX", "PHX": "KPHX", "IAH": "KIAH",
    "MCO": "KMCO", "EWR": "KEWR", "CLT": "KCLT", "MEM": "KMEM",
    "SLC": "KSLC", "HNL": "PHNL", "AUS": "KAUS", "BNA": "KBNA",
    "RDU": "KRDU", "MKE": "KMKE", "OAK": "KOAK", "SJC": "KSJC",
    "SMF": "KSMF", "SNA": "KSNA", "MDW": "KMDW", "HOU": "KHOU",
    # 国际机场（非标准映射）
    "LHR": "EGLL", "CDG": "LFPG", "NRT": "RJTT", "HND": "RJTT",
    "FRA": "EDDF", "AMS": "EHAM", "ICN": "RKSI", "PEK": "ZBAA",
    "PVG": "ZSPD", "HKG": "VHHH", "SIN": "WSSS", "DXB": "OMDB",
    "SYD": "YSSY", "MEL": "YMML", "YYZ": "CYYZ", "YVR": "CYVR",
    "MEX": "MMMX", "GRU": "SBGR",
}

# ============================================================
# XPath 表达式配置（核心 · 集中管理）
# ============================================================
# 基于 2026-06-10 对 FlightAware 真实页面的 DOM 结构分析
#
# 页面结构概览:
#   /live/airport/{ICAO}    → 航班动态（4 个 airportBoard 表格）
#   /resources/airport/{ICAO}/weather → 天气数据（TAF + METAR 表格）
#
# XPath 降级链: 每个字段提供 primary → fallback 两级表达式
# ============================================================

XPATH_WEATHER: Dict[str, Dict[str, str]] = {
    # ----------------------------------------------------------
    # 天气概况（来自 /resources/airport/{ICAO}/weather 页面）
    # ----------------------------------------------------------

    # W-01: 飞行规则 (Flight Rules)
    # 来源: METAR 表格 (class="prettyTable") 第 2 个表格，第 1 行数据，第 3 列
    # 值域: VFR / MVFR / IFR / LIFR
    "flight_rules": {
        "primary": (
            '//table[contains(@class, "prettyTable")][2]'
            '//tr[contains(@class, "smallrow")][1]'
            '//td[3]//span/text()'
        ),
        "fallback": (
            '//table[contains(@class, "prettyTable")]'
            '//tr[contains(@class, "smallrow")]'
            '//td[3]//span/text()'
        ),
    },

    # W-02: 天气描述 (Weather Description)
    # 来源: 天气概况表格中 class="weatherDescription" 的 div
    "weather_description": {
        "primary": '//div[contains(@class, "weatherDescription")]//text()',
        "fallback": '//table[1]//div[contains(@class, "weatherDescription")]//text()',
    },

    # W-03: METAR 原始报文
    # 来源: METAR 表格第 1 行 <tr> 的 title 属性，包含完整 METAR 编码
    "metar_raw": {
        "primary": (
            '//table[contains(@class, "prettyTable")][2]'
            '//tr[contains(@class, "smallrow")][1]/@title'
        ),
        "fallback": (
            '//table[contains(@class, "prettyTable")]'
            '//tr[contains(@class, "smallrow")][1]/@title'
        ),
    },

    # W-04: 温度 (Temperature)
    # 来源: 天气概况表格中 class="weatherTemperature" 的 td
    "temperature": {
        "primary": '//td[contains(@class, "weatherTemperature")]//text()',
        "fallback": '//table[1]//td[contains(@class, "weatherTemperature")]//text()',
    },

    # W-05: 天气备注 (Remarks)
    # 来源: METAR 表格最后 1 列 (td[last()])
    "remarks": {
        "primary": (
            '//table[contains(@class, "prettyTable")][2]'
            '//tr[contains(@class, "smallrow")][1]/td[last()]//text()'
        ),
        "fallback": (
            '//table[contains(@class, "prettyTable")]'
            '//tr[contains(@class, "smallrow")][1]/td[last()]//text()'
        ),
    },

    # W-06: 风速风向 (Wind)
    # 来源: METAR 表格第 4、5 列
    "wind_direction": {
        "primary": (
            '//table[contains(@class, "prettyTable")][2]'
            '//tr[contains(@class, "smallrow")][1]/td[4]//text()'
        ),
        "fallback": (
            '//table[contains(@class, "prettyTable")]'
            '//tr[contains(@class, "smallrow")][1]/td[4]//text()'
        ),
    },
    "wind_speed": {
        "primary": (
            '//table[contains(@class, "prettyTable")][2]'
            '//tr[contains(@class, "smallrow")][1]/td[5]//text()'
        ),
        "fallback": (
            '//table[contains(@class, "prettyTable")]'
            '//tr[contains(@class, "smallrow")][1]/td[5]//text()'
        ),
    },

    # W-07: 能见度 (Visibility)
    "visibility": {
        "primary": (
            '//table[contains(@class, "prettyTable")][2]'
            '//tr[contains(@class, "smallrow")][1]/td[8]//text()'
        ),
        "fallback": (
            '//table[contains(@class, "prettyTable")]'
            '//tr[contains(@class, "smallrow")][1]/td[8]//text()'
        ),
    },
}

# 定位页面中所有 airportBoard 表格的 XPath（返回列表）
AIRPORT_BOARD_TABLE_XPATH: str = '//table[contains(@class, "airportBoard")]'

# 表格索引映射（Python 0-based 索引）
# FlightAware 页面包含 4 个 airportBoard 表格:
#   [0] Arrivals          — 已到达航班
#   [1] Departures        — 已出发航班
#   [2] En Route/Scheduled — 在途/计划航班（最有实时价值）
#   [3] Scheduled Departures — 计划出发航班
AIRPORT_TABLE_INDEX: Dict[str, int] = {
    "arrivals":  0,
    "departures": 1,
    "en_route":  2,
    "scheduled_departures": 3,
}

XPATH_ARRIVALS: Dict[str, Dict[str, str]] = {
    # ----------------------------------------------------------
    # 到达航班表格（来自 /live/airport/{ICAO} 主页面）
    # 表格 class="fullWidth airportBoard"，第 1 个表格 (Python index 0)
    # 列结构: Ident(1) | Type(2) | From(3) | Depart(4) | 状态(5) | Arrive(6)
    #
    # 注意: table_rows 使用相对路径 './/tr...'，由 scraper.py 先用
    # AIRPORT_BOARD_TABLE_XPATH 收集所有表格，再按 table_index 选取后
    # 在该表格元素上执行 XPath。
    # ----------------------------------------------------------

    # 定位数据行（相对路径，在已选中的表格元素上执行）
    "table_rows": {
        "primary": './/tr[contains(@class, "smallrow")]',
        "fallback": './/tr[td[contains(@class, "flight-ident")]]',
    },

    # A-01: 航班号 (Flight Number)
    # 来源: td.flight-ident 内的 <a> 标签文本
    "flight_number": {
        "primary": './/td[contains(@class, "flight-ident")]//a/text()',
        "fallback": './/td[1]//a/text()',
    },

    # A-02: 出发地 (Origin)
    # 来源: 第 3 列 <span class="hint" title="全名"> + <a>ICAO</a>
    "origin": {
        "primary": './/td[3]//span[contains(@class, "hint")]/@title',
        "fallback": './/td[3]//text()',
    },

    # A-03: 出发地机场代码 (Origin Code)
    "origin_code": {
        "primary": './/td[3]//a/text()',
        "fallback": './/td[3]//text()',
    },

    # A-04: 计划到达时间 (Scheduled Arrival)
    # 来源: 第 6 列
    "arrival_time": {
        "primary": './/td[6]//text()',
        "fallback": './/td[last()]//text()',
    },

    # A-05: 出发时间 (Departure Time)
    # 来源: 第 4 列
    "departure_time": {
        "primary": './/td[4]//text()',
        "fallback": './/td[4]',
    },

    # A-06: 航班状态指示 (Status Indicator)
    # 来源: 第 5 列（通常为空，En Route 表格中可能有状态图标）
    "status": {
        "primary": './/td[5]//text()',
        "fallback": './/td[5]//img/@alt',
    },
}

XPATH_DEPARTURES: Dict[str, Dict[str, str]] = {
    # ----------------------------------------------------------
    # 出发航班表格（来自 /live/airport/{ICAO} 主页面）
    # 表格 class="fullWidth airportBoard"，第 2 个表格 (Python index 1)
    # 列结构: Ident(1) | Type(2) | To(3) | Depart(4) | 状态(5) | Arrive(6)
    # ----------------------------------------------------------

    "table_rows": {
        "primary": './/tr[contains(@class, "smallrow")]',
        "fallback": './/tr[td[contains(@class, "flight-ident")]]',
    },

    "flight_number": {
        "primary": './/td[contains(@class, "flight-ident")]//a/text()',
        "fallback": './/td[1]//a/text()',
    },

    "destination": {
        "primary": './/td[3]//span[contains(@class, "hint")]/@title',
        "fallback": './/td[3]//text()',
    },

    "destination_code": {
        "primary": './/td[3]//a/text()',
        "fallback": './/td[3]//text()',
    },

    "departure_time": {
        "primary": './/td[4]//text()',
        "fallback": './/td[4]',
    },

    "arrival_time": {
        "primary": './/td[6]//text()',
        "fallback": './/td[last()]//text()',
    },

    "status": {
        "primary": './/td[5]//text()',
        "fallback": './/td[5]//img/@alt',
    },
}

XPATH_EN_ROUTE: Dict[str, Dict[str, str]] = {
    # ----------------------------------------------------------
    # 在途航班表格（来自 /live/airport/{ICAO} 主页面）
    # 表格 class="fullWidth airportBoard"，第 3 个表格 (Python index 2)
    # 这个表格的航班处于 "En Route" 或 "Scheduled" 状态，更接近实时状态
    # ----------------------------------------------------------

    "table_rows": {
        "primary": './/tr[contains(@class, "smallrow")]',
        "fallback": './/tr[td[contains(@class, "flight-ident")]]',
    },

    "flight_number": {
        "primary": './/td[contains(@class, "flight-ident")]//a/text()',
        "fallback": './/td[1]//a/text()',
    },

    "origin": {
        "primary": './/td[3]//span[contains(@class, "hint")]/@title',
        "fallback": './/td[3]//text()',
    },

    "origin_code": {
        "primary": './/td[3]//a/text()',
        "fallback": './/td[3]//text()',
    },

    "departure_time": {
        "primary": './/td[4]//text()',
        "fallback": './/td[4]',
    },

    "arrival_time": {
        "primary": './/td[6]//text()',
        "fallback": './/td[last()]//text()',
    },

    "status": {
        "primary": './/td[5]//text()',
        "fallback": './/td[5]//img/@alt',
    },
}

# ============================================================
# XPath 版本号（修改任何 XPath 表达式后递增）
# ============================================================

XPATH_VERSION: str = "1.0.0"

# ============================================================
# 天气飞行规则映射（颜色 + 缓冲时间）
# ============================================================

FLIGHT_RULES_MAP: Dict[str, Dict[str, Any]] = {
    "VFR":  {"label": "目视飞行",  "color": "green",  "emoji": "🟢", "buffer_minutes": 0},
    "MVFR": {"label": "边缘天气",  "color": "blue",   "emoji": "🟡", "buffer_minutes": 20},
    "IFR":  {"label": "仪表飞行",  "color": "orange", "emoji": "🔴", "buffer_minutes": 45},
    "LIFR": {"label": "低能见度",  "color": "red",    "emoji": "🟣", "buffer_minutes": 60},
}

# ============================================================
# 大模型 LLM 配置（Airport Agent 智能客服）
# ============================================================
# 支持 OpenAI 兼容接口（OpenAI / DeepSeek / 通义千问 / Ollama 等）
# 只需修改下面三项即可切换底座模型

LLM_API_KEY: str = os.environ.get("DASHSCOPE_API_KEY", "")
                                               # 从环境变量 DASHSCOPE_API_KEY 读取阿里云 Key
                                               # 获取地址: https://dashscope.console.aliyun.com/apiKey
LLM_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
                                               # 阿里云百炼 OpenAI 兼容接口
LLM_MODEL_NAME: str = "qwen-plus"             # 通义千问模型 (qwen-plus / qwen-turbo / qwen-max)
LLM_TEMPERATURE: float = 0.7                   # 生成温度（0-1，越高越发散）
LLM_MAX_TOKENS: int = 2048                     # 单次最大生成 token 数

# ============================================================
# 全局配置汇总
# ============================================================

FLIGHTAWARE_CONFIG: Dict[str, Any] = {
    "base_url": FLIGHTAWARE_BASE_URL,
    "activity_url_template": AIRPORT_ACTIVITY_URL_TEMPLATE,
    "weather_url_template": AIRPORT_WEATHER_URL_TEMPLATE,
    "headers": BROWSER_HEADERS,
    "timeout": REQUEST_TIMEOUT,
    "request_interval": REQUEST_INTERVAL,
    "max_retries": MAX_RETRIES,
    "xpath_version": XPATH_VERSION,
}
