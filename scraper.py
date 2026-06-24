"""
scraper.py — 智能接机"免焦虑"助手 · FlightAware 爬虫引擎

封装 FlightAwareScraper 类，通过 requests + lxml 实现:
  1. fetch_html()         — 高仿真浏览器请求，带重试与超时
  2. get_airport_data()   — XPath 解析天气 + 航班数据，返回结构化结果

防崩设计: 所有异常内部捕获，永远不向外抛出异常。
"""

import re
import time
import random
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Any, Tuple

import requests
from lxml import html as lh

from config import (
    FLIGHTAWARE_BASE_URL,
    AIRPORT_ACTIVITY_URL_TEMPLATE,
    AIRPORT_WEATHER_URL_TEMPLATE,
    BROWSER_HEADERS,
    REQUEST_TIMEOUT,
    REQUEST_INTERVAL,
    MAX_RETRIES,
    IATA_TO_ICAO_MAP,
    XPATH_WEATHER,
    XPATH_ARRIVALS,
    XPATH_EN_ROUTE,
    XPATH_VERSION,
    AIRPORT_BOARD_TABLE_XPATH,
    AIRPORT_TABLE_INDEX,
)

# ============================================================
# 日志配置
# ============================================================

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

# 控制台输出（仅在未配置 handler 时添加）
if not logger.handlers:
    _console = logging.StreamHandler()
    _console.setLevel(logging.INFO)
    _console.setFormatter(logging.Formatter(
        "[%(asctime)s] %(levelname)s %(message)s", datefmt="%H:%M:%S"
    ))
    logger.addHandler(_console)


# ============================================================
# 数据模型
# ============================================================

@dataclass
class WeatherData:
    """机场天气数据容器"""
    flight_rules: Optional[str] = None          # VFR / MVFR / IFR / LIFR
    flight_rules_label: Optional[str] = None    # 中文标签
    weather_description: Optional[str] = None   # 天气描述
    metar_raw: Optional[str] = None             # METAR 原始报文
    temperature: Optional[str] = None           # 温度
    wind_direction: Optional[str] = None        # 风向
    wind_speed: Optional[str] = None            # 风速
    visibility: Optional[str] = None            # 能见度
    remarks: Optional[str] = None               # 天气备注


@dataclass
class FlightData:
    """单条航班数据容器"""
    flight_number: Optional[str] = None         # 航班号
    origin: Optional[str] = None                # 出发地全名
    origin_code: Optional[str] = None           # 出发地代码
    destination: Optional[str] = None           # 目的地全名（出发表格）
    destination_code: Optional[str] = None      # 目的地代码（出发表格）
    departure_time: Optional[str] = None        # 出发时间
    arrival_time: Optional[str] = None          # 到达时间
    status: Optional[str] = None                # 航班状态


@dataclass
class AirportData:
    """机场完整数据聚合容器"""
    icao_code: str                              # ICAO 机场代码
    airport_name: Optional[str] = None          # 机场名称
    weather: WeatherData = field(default_factory=WeatherData)
    arrivals: List[FlightData] = field(default_factory=list)
    en_route: List[FlightData] = field(default_factory=list)
    fetch_status: str = "success"               # success / partial / cached / failed
    error_messages: List[str] = field(default_factory=list)
    xpath_version: str = XPATH_VERSION
    fetch_timestamp: Optional[str] = None


# ============================================================
# 自定义异常
# ============================================================

class AirportCodeError(ValueError):
    """无效的机场代码"""
    pass


class PageFetchError(Exception):
    """页面请求失败"""
    pass


class XPathParseError(Exception):
    """XPath 解析失败"""
    def __init__(self, field_name: str, detail: str = ""):
        self.field_name = field_name
        self.detail = detail
        super().__init__(f"XPath 解析失败: {field_name} — {detail}")


# ============================================================
# 核心爬虫类
# ============================================================

class FlightAwareScraper:
    """
    FlightAware 数据爬虫引擎

    使用 requests + lxml (XPath) 从 FlightAware 抓取并解析
    机场天气与航班动态数据。

    设计原则:
        - 所有异常内部捕获，永不向调用方抛出未处理异常
        - 返回 AirportData 对象，通过 fetch_status / error_messages 报告问题
        - XPath 表达式集中在 config.py 中管理

    使用示例:
        scraper = FlightAwareScraper()
        data = scraper.get_airport_data("KPIT")
        print(data.weather.flight_rules)  # "IFR"
        print(len(data.arrivals))          # 20
    """

    def __init__(self, timeout: int = REQUEST_TIMEOUT) -> None:
        """
        初始化爬虫引擎。

        Args:
            timeout: HTTP 请求超时时间（秒）
        """
        self._timeout: int = timeout
        self._session: requests.Session = self._create_session()
        self._last_request_time: float = 0.0

    def _create_session(self) -> requests.Session:
        """
        创建带伪装 Headers 的 requests.Session。

        Returns:
            配置好浏览器指纹的 Session 对象
        """
        session = requests.Session()
        session.headers.update(BROWSER_HEADERS)
        return session

    # ----------------------------------------------------------
    # 公开 API
    # ----------------------------------------------------------

    def get_airport_data(self, airport_code: str) -> AirportData:
        """
        获取指定机场的天气与航班动态数据（主入口方法）。

        完整流程:
            1. 校验并转换机场代码
            2. 抓取天气页面 → XPath 解析天气数据
            3. 抓取航班页面 → XPath 解析到达 + 在途航班
            4. 聚合为 AirportData 返回

        Args:
            airport_code: 机场代码，支持 IATA (3位, 如 "PIT") 或 ICAO (4位, 如 "KPIT")

        Returns:
            AirportData: 包含天气、到达航班、在途航班的完整数据对象。
                         失败时 fetch_status 为 "failed" 或 "partial"，
                         详细错误信息见 error_messages 列表。
        """
        # Step 0: 校验并转换机场代码
        try:
            icao = self._resolve_airport_code(airport_code)
        except AirportCodeError as exc:
            logger.error("机场代码校验失败: %s", exc)
            return self._build_empty_result(
                airport_code, "failed", [str(exc)]
            )

        logger.info("开始抓取机场 %s 的数据...", icao)

        errors: List[str] = []
        weather = WeatherData()
        arrivals: List[FlightData] = []
        en_route: List[FlightData] = []

        # Step 1: 抓取并解析天气数据
        try:
            weather = self._fetch_and_parse_weather(icao)
            logger.info("天气数据解析完成: flight_rules=%s", weather.flight_rules)
        except Exception as exc:
            msg = f"天气数据抓取失败: {exc}"
            logger.warning(msg)
            errors.append(msg)

        # Step 2: 抓取并解析航班数据
        try:
            arrivals, en_route = self._fetch_and_parse_flights(icao)
            logger.info("航班数据解析完成: 到达=%d, 在途=%d",
                        len(arrivals), len(en_route))
        except Exception as exc:
            msg = f"航班数据抓取失败: {exc}"
            logger.warning(msg)
            errors.append(msg)

        # Step 3: 判断整体状态
        if not errors:
            status = "success"
        elif weather.flight_rules or arrivals or en_route:
            status = "partial"
        else:
            status = "failed"

        result = AirportData(
            icao_code=icao,
            airport_name=f"{icao}",
            weather=weather,
            arrivals=arrivals,
            en_route=en_route,
            fetch_status=status,
            error_messages=errors,
            xpath_version=XPATH_VERSION,
            fetch_timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        logger.info("数据抓取完成: icao=%s status=%s errors=%d",
                     icao, status, len(errors))
        return result

    def fetch_html(self, url: str) -> Optional[str]:
        """
        使用 requests 获取目标 URL 的 HTML 内容（公开方法）。

        自动附加浏览器伪装 Headers，带超时与重试机制。

        Args:
            url: 完整的目标 URL

        Returns:
            成功时返回 HTML 字符串；失败时返回 None（绝不抛出异常）
        """
        try:
            return self._fetch_with_retry(url)
        except Exception as exc:
            logger.error("fetch_html 失败 [%s]: %s", url, exc)
            return None

    # ----------------------------------------------------------
    # 内部方法 — 请求层
    # ----------------------------------------------------------

    def _fetch_with_retry(self, url: str) -> str:
        """
        带重试和请求间隔控制的 HTTP GET。

        Args:
            url: 目标 URL

        Returns:
            响应 HTML 文本

        Raises:
            PageFetchError: 所有重试均失败时抛出
        """
        last_error: Optional[Exception] = None

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                # 请求间隔控制（防止触发频率限制）
                self._enforce_request_interval()

                logger.debug("请求 [%d/%d]: %s", attempt, MAX_RETRIES, url)
                response = self._session.get(url, timeout=self._timeout)
                self._last_request_time = time.time()

                # 成功响应
                if response.status_code == 200:
                    html_text = response.text

                    # 检测 Cloudflare 验证页面
                    if self._is_cloudflare_challenge(html_text):
                        logger.warning("检测到 Cloudflare 验证页面，等待后重试...")
                        time.sleep(5 * attempt)
                        continue

                    return html_text

                # 403 Forbidden — 反爬拦截
                elif response.status_code == 403:
                    logger.warning("HTTP 403 反爬拦截，切换 UA 后重试...")
                    self._rotate_user_agent()
                    time.sleep(3 * attempt)
                    continue

                # 429 Too Many Requests — 频率限制
                elif response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 30))
                    logger.warning("HTTP 429 频率限制，等待 %d 秒...", retry_after)
                    time.sleep(retry_after)
                    continue

                # 5xx 服务端错误
                elif response.status_code >= 500:
                    logger.warning("HTTP %d 服务端错误", response.status_code)
                    time.sleep(5 * attempt)
                    continue

                else:
                    raise PageFetchError(
                        f"HTTP {response.status_code}: 非预期状态码"
                    )

            except requests.exceptions.Timeout:
                last_error = PageFetchError(f"请求超时 ({self._timeout}s)")
                logger.warning("请求超时 [%d/%d]", attempt, MAX_RETRIES)
                time.sleep(2 * attempt)

            except requests.exceptions.ConnectionError as exc:
                last_error = PageFetchError(f"连接失败: {exc}")
                logger.warning("连接失败 [%d/%d]: %s", attempt, MAX_RETRIES, exc)
                time.sleep(3 * attempt)

            except requests.exceptions.RequestException as exc:
                last_error = PageFetchError(f"请求异常: {exc}")
                logger.warning("请求异常 [%d/%d]: %s", attempt, MAX_RETRIES, exc)
                time.sleep(2 * attempt)

        # 所有重试均失败
        raise PageFetchError(
            f"经过 {MAX_RETRIES} 次重试后仍然失败: {last_error}"
        )

    def _enforce_request_interval(self) -> None:
        """确保两次请求之间有足够间隔，防止触发频率限制。"""
        elapsed = time.time() - self._last_request_time
        if elapsed < REQUEST_INTERVAL:
            wait = REQUEST_INTERVAL - elapsed
            logger.debug("请求间隔等待 %.1f 秒", wait)
            time.sleep(wait)

    def _is_cloudflare_challenge(self, html_text: str) -> bool:
        """
        检测 HTML 是否为 Cloudflare JS 验证页面。

        Args:
            html_text: 响应 HTML 文本

        Returns:
            True 表示是 CF 验证页面，需要特殊处理
        """
        indicators = [
            "cf-challenge-running",
            "cf_chl_opt",
            "Just a moment...",
            "Checking your browser",
            "DDoS protection by Cloudflare",
        ]
        return any(indicator in html_text for indicator in indicators)

    def _rotate_user_agent(self) -> None:
        """轮换 User-Agent，增加反爬成功率。"""
        agents = [
            (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
            (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Version/17.4 Safari/605.1.15"
            ),
            (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) "
                "Gecko/20100101 Firefox/126.0"
            ),
            (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/125.0.0.0 Safari/537.36"
            ),
        ]
        new_ua = random.choice(agents)
        self._session.headers["User-Agent"] = new_ua
        logger.debug("已切换 User-Agent: %s...", new_ua[:50])

    # ----------------------------------------------------------
    # 内部方法 — 机场代码处理
    # ----------------------------------------------------------

    @staticmethod
    def _resolve_airport_code(code: str) -> str:
        """
        校验并转换机场代码为 ICAO 格式。

        转换规则:
            - 4 位纯字母 → 视为 ICAO，直接使用
            - 3 位纯字母 → 查映射表，未命中则加 'K' 前缀（美国默认）
            - 其他格式 → 抛出 AirportCodeError

        Args:
            code: 用户输入的机场代码

        Returns:
            4 位 ICAO 机场代码（大写）

        Raises:
            AirportCodeError: 代码格式无效
        """
        code = code.strip().upper()

        if not code:
            raise AirportCodeError("机场代码不能为空")

        if not code.isalpha():
            raise AirportCodeError(
                f"机场代码应为纯字母，收到: '{code}'"
            )

        # 4 位 → 已是 ICAO 格式
        if len(code) == 4:
            return code

        # 3 位 → IATA，需转换为 ICAO
        if len(code) == 3:
            if code in IATA_TO_ICAO_MAP:
                return IATA_TO_ICAO_MAP[code]
            # 默认规则: 美国机场 = "K" + IATA
            return "K" + code

        raise AirportCodeError(
            f"机场代码长度应为 3（IATA）或 4（ICAO），收到: '{code}'"
        )

    # ----------------------------------------------------------
    # 内部方法 — 天气数据抓取与解析
    # ----------------------------------------------------------

    def _fetch_and_parse_weather(self, icao: str) -> WeatherData:
        """
        抓取天气页面并用 XPath 解析天气数据。

        天气数据位于独立页面: /resources/airport/{ICAO}/weather

        Args:
            icao: ICAO 机场代码

        Returns:
            WeatherData 对象，字段可能为 None（解析失败时）

        Raises:
            PageFetchError: 页面请求失败（所有重试均失败）
        """
        url = AIRPORT_WEATHER_URL_TEMPLATE.format(icao=icao)
        logger.debug("抓取天气页面: %s", url)

        html_text = self._fetch_with_retry(url)
        tree = lh.fromstring(html_text)

        weather = WeatherData()

        # 解析飞行规则
        weather.flight_rules = self._safe_xpath_text(
            tree, XPATH_WEATHER["flight_rules"], "weather.flight_rules"
        )
        if weather.flight_rules:
            weather.flight_rules = weather.flight_rules.strip()
            # 验证是合法的飞行规则值
            valid_rules = {"VFR", "MVFR", "IFR", "LIFR"}
            if weather.flight_rules not in valid_rules:
                # 尝试从文本中提取
                for rule in valid_rules:
                    if rule in weather.flight_rules:
                        weather.flight_rules = rule
                        break

        # 解析天气描述
        description_parts = self._safe_xpath_all_text(
            tree, XPATH_WEATHER["weather_description"], "weather.description"
        )
        if description_parts:
            weather.weather_description = " ".join(description_parts).strip()

        # 解析 METAR 原始报文
        weather.metar_raw = self._safe_xpath_text(
            tree, XPATH_WEATHER["metar_raw"], "weather.metar_raw"
        )
        if weather.metar_raw:
            weather.metar_raw = weather.metar_raw.strip()

        # 解析温度
        temperature = self._safe_xpath_text(
            tree, XPATH_WEATHER["temperature"], "weather.temperature"
        )
        if temperature:
            weather.temperature = temperature.strip()

        # 解析风向
        weather.wind_direction = self._safe_xpath_text(
            tree, XPATH_WEATHER["wind_direction"], "weather.wind_direction"
        )
        if weather.wind_direction:
            weather.wind_direction = weather.wind_direction.strip()

        # 解析风速
        weather.wind_speed = self._safe_xpath_text(
            tree, XPATH_WEATHER["wind_speed"], "weather.wind_speed"
        )
        if weather.wind_speed:
            weather.wind_speed = weather.wind_speed.strip()

        # 解析能见度
        weather.visibility = self._safe_xpath_text(
            tree, XPATH_WEATHER["visibility"], "weather.visibility"
        )
        if weather.visibility:
            weather.visibility = weather.visibility.strip()

        # 解析天气备注
        remarks_parts = self._safe_xpath_all_text(
            tree, XPATH_WEATHER["remarks"], "weather.remarks"
        )
        if remarks_parts:
            weather.remarks = " ".join(remarks_parts).strip() or None

        return weather

    # ----------------------------------------------------------
    # 内部方法 — 航班数据抓取与解析
    # ----------------------------------------------------------

    def _fetch_and_parse_flights(
        self, icao: str
    ) -> Tuple[List[FlightData], List[FlightData]]:
        """
        抓取航班动态页面并用 XPath 解析到达和在途航班。

        航班数据位于主页面: /live/airport/{ICAO}
        包含 4 个 airportBoard 表格，通过 Python 索引选取:
            - [0] Arrivals（已到达航班）
            - [2] En Route/Scheduled（在途/计划航班，含实时状态）

        Args:
            icao: ICAO 机场代码

        Returns:
            (arrivals, en_route) 航班列表元组

        Raises:
            PageFetchError: 页面请求失败
        """
        url = AIRPORT_ACTIVITY_URL_TEMPLATE.format(icao=icao)
        logger.debug("抓取航班页面: %s", url)

        html_text = self._fetch_with_retry(url)
        tree = lh.fromstring(html_text)

        # 先用单一 XPath 收集所有 airportBoard 表格
        all_tables = self._safe_xpath_elements(
            tree,
            {
                "primary": AIRPORT_BOARD_TABLE_XPATH,
                "fallback": '//table[contains(@class, "airportBoard") or contains(@class, "flightBoard")]',
            },
            "tables",
        )
        logger.debug("找到 %d 个 airportBoard 表格", len(all_tables))

        # 用 Python 索引选取目标表格，再在其上执行行级 XPath
        arrivals = self._parse_flight_table(
            all_tables, XPATH_ARRIVALS, "arrivals",
            AIRPORT_TABLE_INDEX["arrivals"]
        )

        en_route = self._parse_flight_table(
            all_tables, XPATH_EN_ROUTE, "en_route",
            AIRPORT_TABLE_INDEX["en_route"]
        )

        return arrivals, en_route

    def _parse_flight_table(
        self,
        all_tables: list,
        xpath_config: Dict[str, Dict[str, str]],
        table_name: str,
        table_index: int,
    ) -> List[FlightData]:
        """
        通用航班表格解析器。

        从 all_tables 列表中按 table_index 选取目标表格，
        然后用 xpath_config 中的相对 XPath 表达式提取航班数据。

        Args:
            all_tables: 所有 airportBoard 表格元素列表
            xpath_config: 该表格的行级 XPath 配置字典
            table_name: 表格名称（用于日志）
            table_index: 目标表格在列表中的 0-based 索引

        Returns:
            FlightData 列表，解析失败的字段标记为 None
        """
        flights: List[FlightData] = []

        # 按索引选取目标表格
        if table_index >= len(all_tables):
            logger.warning(
                "表格 '%s' 索引 %d 超出范围（共 %d 个表格）",
                table_name, table_index, len(all_tables)
            )
            return flights

        table_element = all_tables[table_index]

        # 在选中的表格上执行行级 XPath
        rows = self._safe_xpath_elements(
            table_element, xpath_config["table_rows"], f"{table_name}.rows"
        )

        if not rows:
            logger.warning("表格 '%s' 未找到数据行", table_name)
            return flights

        logger.debug("表格 '%s' 找到 %d 行数据", table_name, len(rows))

        for row in rows:
            try:
                flight = self._parse_single_flight_row(row, xpath_config, table_name)
                # 仅添加有效行（至少有航班号）
                if flight.flight_number:
                    flights.append(flight)
            except Exception as exc:
                # 单行解析失败不影响其他行
                logger.debug("单行解析异常 [%s]: %s", table_name, exc)
                continue

        return flights

    def _parse_single_flight_row(
        self,
        row: lh.HtmlElement,
        xpath_config: Dict[str, Dict[str, str]],
        table_name: str,
    ) -> FlightData:
        """
        解析单个航班行。

        Args:
            row: <tr> 元素
            xpath_config: XPath 配置
            table_name: 表格名称（日志用）

        Returns:
            单条 FlightData
        """
        flight = FlightData()

        # 航班号
        flight.flight_number = self._safe_xpath_text(
            row, xpath_config["flight_number"], f"{table_name}.flight_number"
        )
        if flight.flight_number:
            flight.flight_number = flight.flight_number.strip()

        # 出发地（到达表格）
        if "origin" in xpath_config:
            flight.origin = self._safe_xpath_text(
                row, xpath_config["origin"], f"{table_name}.origin"
            )
            if flight.origin:
                flight.origin = flight.origin.strip()
                # 清理格式: "Pittsburgh Intl (Pittsburgh, PA) - KPIT" → 去掉引号
                flight.origin = flight.origin.strip("'\"")

        # 出发地代码
        if "origin_code" in xpath_config:
            flight.origin_code = self._safe_xpath_text(
                row, xpath_config["origin_code"], f"{table_name}.origin_code"
            )
            if flight.origin_code:
                flight.origin_code = flight.origin_code.strip()

        # 目的地（出发表格）
        if "destination" in xpath_config:
            flight.destination = self._safe_xpath_text(
                row, xpath_config["destination"], f"{table_name}.destination"
            )
            if flight.destination:
                flight.destination = flight.destination.strip().strip("'\"")

        # 目的地代码
        if "destination_code" in xpath_config:
            flight.destination_code = self._safe_xpath_text(
                row, xpath_config["destination_code"], f"{table_name}.dest_code"
            )
            if flight.destination_code:
                flight.destination_code = flight.destination_code.strip()

        # 出发时间
        flight.departure_time = self._safe_xpath_text(
            row, xpath_config["departure_time"], f"{table_name}.depart_time"
        )
        if flight.departure_time:
            flight.departure_time = self._clean_time_string(flight.departure_time)

        # 到达时间
        flight.arrival_time = self._safe_xpath_text(
            row, xpath_config["arrival_time"], f"{table_name}.arrive_time"
        )
        if flight.arrival_time:
            flight.arrival_time = self._clean_time_string(flight.arrival_time)

        # 状态（仅在 en_route 表格中可能存在，Arrivals/Departures 无此列）
        if "status" in xpath_config:
            flight.status = self._safe_xpath_text(
                row, xpath_config["status"], f"{table_name}.status",
                suppress_log=True
            )
            if flight.status:
                flight.status = flight.status.strip()

        return flight

    # ----------------------------------------------------------
    # 内部方法 — XPath 安全执行器（防崩核心）
    # ----------------------------------------------------------

    def _safe_xpath_text(
        self,
        element: lh.HtmlElement,
        xpath_config: Dict[str, str],
        field_name: str,
        suppress_log: bool = False,
    ) -> Optional[str]:
        """
        安全执行 XPath 并返回第一个匹配的文本内容。

        自动尝试 primary → fallback 两级表达式，全部失败返回 None。

        Args:
            element: 要搜索的 HTML 元素
            xpath_config: {"primary": "...", "fallback": "..."}
            field_name: 字段名（用于日志和调试）
            suppress_log: 为 True 时抑制 "全部失败" 的 DEBUG 日志
                         （用于已知可能为空的可选字段）

        Returns:
            匹配到的文本字符串，或 None
        """
        for level in ("primary", "fallback"):
            expr = xpath_config.get(level)
            if expr is None:
                continue
            if not expr:
                continue
            try:
                results = element.xpath(expr)
                if results:
                    # 取第一个非空结果
                    for r in results:
                        text = str(r).strip()
                        if text:
                            return text
            except Exception as exc:
                if not suppress_log:
                    logger.debug("XPath [%s] %s 执行异常: %s", level, field_name, exc)

        if not suppress_log:
            logger.debug("XPath 全部失败: %s", field_name)
        return None

    def _safe_xpath_all_text(
        self,
        element: lh.HtmlElement,
        xpath_config: Dict[str, str],
        field_name: str,
    ) -> List[str]:
        """
        安全执行 XPath 并返回所有匹配的文本内容列表。

        Args:
            element: 要搜索的 HTML 元素
            xpath_config: {"primary": "...", "fallback": "..."}
            field_name: 字段名

        Returns:
            文本列表，无匹配时返回空列表
        """
        for level in ("primary", "fallback"):
            expr = xpath_config.get(level)
            if expr is None or not expr:
                continue
            try:
                results = element.xpath(expr)
                if results:
                    texts = [str(r).strip() for r in results if str(r).strip()]
                    if texts:
                        return texts
            except Exception as exc:
                logger.debug("XPath [%s] %s 执行异常: %s", level, field_name, exc)

        return []

    def _safe_xpath_elements(
        self,
        element: lh.HtmlElement,
        xpath_config: Dict[str, str],
        field_name: str,
    ) -> list:
        """
        安全执行 XPath 并返回匹配的元素列表。

        Args:
            element: 要搜索的 HTML 元素
            xpath_config: {"primary": "...", "fallback": "..."}
            field_name: 字段名

        Returns:
            HtmlElement 列表，无匹配时返回空列表
        """
        for level in ("primary", "fallback"):
            expr = xpath_config.get(level)
            if expr is None or not expr:
                continue
            try:
                results = element.xpath(expr)
                if results:
                    return results
            except Exception as exc:
                logger.debug("XPath [%s] %s 执行异常: %s", level, field_name, exc)

        return []

    # ----------------------------------------------------------
    # 内部方法 — 数据清洗
    # ----------------------------------------------------------

    @staticmethod
    def _clean_time_string(time_str: str) -> str:
        """
        清洗时间字符串，去除多余空白和 HTML 残留。

        输入示例: "06:27a EDT" 或 "07:02a\\n\\tEDT"
        输出示例: "06:27a EDT"

        Args:
            time_str: 原始时间字符串

        Returns:
            清洗后的时间字符串
        """
        # 合并连续空白为单个空格
        cleaned = re.sub(r'\s+', ' ', time_str).strip()
        # 处理所有 HTML 实体
        import html as _html
        cleaned = _html.unescape(cleaned)
        # 将不间断空格替换为普通空格
        cleaned = cleaned.replace('\xa0', ' ')
        # 再次合并空白
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        return cleaned

    # ----------------------------------------------------------
    # 内部方法 — 构建空结果
    # ----------------------------------------------------------

    @staticmethod
    def _build_empty_result(
        code: str, status: str, errors: List[str]
    ) -> AirportData:
        """
        构建一个空的 AirportData 对象（用于异常情况下的优雅降级）。

        Args:
            code: 机场代码
            status: 失败状态
            errors: 错误信息列表

        Returns:
            空的 AirportData 对象
        """
        return AirportData(
            icao_code=code,
            airport_name=code,
            weather=WeatherData(),
            arrivals=[],
            en_route=[],
            fetch_status=status,
            error_messages=errors,
            xpath_version=XPATH_VERSION,
            fetch_timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )


# ============================================================
# 便捷函数（模块级快捷入口）
# ============================================================

def scrape_airport(airport_code: str) -> AirportData:
    """
    便捷函数: 一行代码获取机场数据。

    Args:
        airport_code: 机场代码（IATA 或 ICAO）

    Returns:
        AirportData 对象

    使用示例:
        from scraper import scrape_airport
        data = scrape_airport("KPIT")
        print(data.weather.flight_rules)
    """
    scraper = FlightAwareScraper()
    return scraper.get_airport_data(airport_code)


# ============================================================
# CLI 入口（独立运行测试）
# ============================================================

if __name__ == "__main__":
    import sys
    import io

    # Windows 终端 UTF-8 输出兼容
    if sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

    # 设置日志级别（仅 WARNING 以上，减少 status 字段的 DEBUG 噪音）
    logging.basicConfig(level=logging.WARNING, format="[%(levelname)s] %(message)s")

    # 从命令行获取机场代码
    code = sys.argv[1] if len(sys.argv) > 1 else "KPIT"

    print(f"{'='*60}")
    print(f"  FlightAware Scraper -- test: {code}")
    print(f"{'='*60}")
    print()

    result = scrape_airport(code)

    # 状态
    print(f"Fetch Status : {result.fetch_status}")
    print(f"XPath Version: {result.xpath_version}")
    print(f"Timestamp    : {result.fetch_timestamp}")
    if result.error_messages:
        print(f"Errors:")
        for err in result.error_messages:
            print(f"  ! {err}")
    print()

    # 天气
    w = result.weather
    print(f"{'-'*50}")
    print(f"[Weather]")
    print(f"{'-'*50}")
    print(f"  Flight Rules : {w.flight_rules or 'N/A'}")
    print(f"  Description  : {w.weather_description or 'N/A'}")
    print(f"  Temperature  : {w.temperature or 'N/A'}")
    print(f"  Wind         : {w.wind_direction or '?'} / {w.wind_speed or '?'}")
    print(f"  Visibility   : {w.visibility or 'N/A'}")
    print(f"  Remarks      : {w.remarks or 'None'}")
    print(f"  METAR        : {(w.metar_raw or 'N/A')[:80]}")
    print()

    # 到达航班
    print(f"{'-'*50}")
    print(f"[Arrivals] ({len(result.arrivals)} flights)")
    print(f"{'-'*50}")
    for f in result.arrivals[:10]:
        origin = f.origin_code or f.origin or "?"
        dep = f.departure_time or "?"
        arr = f.arrival_time or "?"
        print(f"  {f.flight_number or '?':8s}  {origin:5s}  Dep:{dep:10s}  Arr:{arr:10s}")
    if len(result.arrivals) > 10:
        print(f"  ... total {len(result.arrivals)} flights")
    print()

    # 在途航班
    print(f"{'-'*50}")
    print(f"[En Route/Scheduled] ({len(result.en_route)} flights)")
    print(f"{'-'*50}")
    for f in result.en_route[:10]:
        origin = f.origin_code or f.origin or "?"
        dep = f.departure_time or "?"
        arr = f.arrival_time or "?"
        print(f"  {f.flight_number or '?':8s}  {origin:5s}  Dep:{dep:10s}  Arr:{arr:10s}")
    if len(result.en_route) > 10:
        print(f"  ... total {len(result.en_route)} flights")
