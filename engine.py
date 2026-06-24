"""
engine.py — 智能接机"免焦虑"助手 · 核心决策引擎

纯粹的数据处理与算法计算层，零外部依赖（不涉及网络请求、不涉及 Streamlit）。
所有方法均可接收 Mock 数据独立测试。

核心职责:
  1. 天气影响评估 — 将 VFR/MVFR/IFR/LIFR 映射为风险等级与缓冲时间
  2. 航班延误计算 — 从时间字符串中提取并计算延误分钟数
  3. 航班匹配搜索 — 在航班列表中定位用户关注的航班
  4. 通知文案生成 — 拼装可直接发送给家人的温馨提醒文本
  5. 接机建议编排 — 聚合以上能力，输出完整的接机决策

使用示例:
    from engine import FlightDecisionEngine
    from scraper import WeatherData, FlightData

    engine = FlightDecisionEngine()
    impact = engine.parse_weather_impact("IFR")
    print(impact.buffer_minutes)  # 45
"""

import re
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

from config import FLIGHT_RULES_MAP

# ============================================================
# 日志
# ============================================================

logger = logging.getLogger(__name__)

# ============================================================
# 数据模型（引擎输出专用）
# ============================================================


@dataclass
class WeatherImpact:
    """
    天气影响评估结果。

    由 parse_weather_impact() 输出，描述某种飞行规则对接机出行的影响程度。
    """
    flight_rules: str                           # 原始飞行规则: VFR/MVFR/IFR/LIFR
    risk_level: str                             # 风险等级: low / medium / high / critical
    risk_label: str                             # 中文风险标签: 天气良好 / 边缘天气 / ...
    emoji: str                                  # 可视化图标
    color: str                                  # Streamlit 渲染色值
    buffer_minutes: int                         # 建议推迟出门的分钟数
    advice_text: str                            # 天气相关的建议文字


@dataclass
class DelayInfo:
    """
    航班延误计算结果。

    由 calculate_delay_minutes() 输出。
    """
    scheduled_raw: str                          # 原始计划时间文本
    estimated_raw: str                          # 原始预估时间文本
    scheduled_dt: Optional[datetime] = None     # 解析后的计划时间
    estimated_dt: Optional[datetime] = None     # 解析后的预估时间
    delay_minutes: int = 0                      # 延误分钟数（正=延误，负=提前，0=准时）
    is_delayed: bool = False                    # 是否延误
    is_on_time: bool = True                     # 是否准时
    parse_error: Optional[str] = None           # 解析错误信息


@dataclass
class PickupAdvice:
    """
    接机决策建议（最终输出）。

    由 generate_pickup_advice() 聚合天气、航班、车程信息后输出。
    包含可直接展示给用户的所有内容。
    """
    # 航班信息
    flight_number: Optional[str] = None
    origin: Optional[str] = None
    scheduled_arrival: Optional[str] = None
    estimated_arrival: Optional[str] = None
    flight_status: Optional[str] = None

    # 延误信息
    delay_minutes: int = 0
    delay_label: str = "准时"                    # 准时 / 延误XX分钟 / 提前XX分钟 / 已取消

    # 天气信息
    flight_rules: Optional[str] = None
    weather_description: Optional[str] = None
    weather_emoji: str = "🟢"
    weather_label: str = "天气良好"

    # 决策建议
    risk_level: str = "low"
    buffer_minutes: int = 0
    recommended_departure: Optional[str] = None  # 建议出发时间
    action_advice: str = ""

    # 通知文案
    notification_text: str = ""                  # 可直接发送的温馨提醒

    # 元数据
    travel_time_minutes: int = 30                # 车程（分钟）
    fetch_timestamp: Optional[str] = None


# ============================================================
# 核心引擎
# ============================================================


class FlightDecisionEngine:
    """
    接机决策引擎 — 纯算法层。

    不依赖网络、不依赖 UI，所有方法均可传入 Mock 数据独立测试。

    典型调用链:
        impact = engine.parse_weather_impact("IFR")
        delay  = engine.calculate_delay_minutes("02:30p EDT", "03:05p EDT")
        flight = engine.find_target_flight(flight_list, "UA1234")
        advice = engine.generate_pickup_advice(...)
    """

    # ----------------------------------------------------------
    # 天气影响评估
    # ----------------------------------------------------------

    def parse_weather_impact(self, flight_category: str) -> WeatherImpact:
        """
        根据飞行规则评估天气对接机出行的影响。

        将 VFR/MVFR/IFR/LIFR 映射为:
          - risk_level:    low / medium / high / critical
          - buffer_minutes: 建议推迟出门的分钟数
          - advice_text:   人话建议

        Args:
            flight_category: 飞行规则字符串，值域 "VFR" / "MVFR" / "IFR" / "LIFR"。
                             大小写不敏感。传入 None 或无法识别的值时返回安全默认值。

        Returns:
            WeatherImpact 对象

        使用示例:
            >>> engine = FlightDecisionEngine()
            >>> impact = engine.parse_weather_impact("IFR")
            >>> impact.risk_level
            'high'
            >>> impact.buffer_minutes
            45
        """
        # 标准化输入
        category = self._normalize_flight_category(flight_category)

        # 从配置中读取基础映射，UNKNOWN 使用保守默认值
        if category == "UNKNOWN":
            rule_config = {"label": "未知", "emoji": "⚪", "color": "gray", "buffer_minutes": 15}
        else:
            rule_config = FLIGHT_RULES_MAP.get(category, FLIGHT_RULES_MAP.get("VFR"))

        # 构建风险等级映射
        risk_map: Dict[str, Dict[str, Any]] = {
            "VFR":    {"risk_level": "low",      "risk_label": "天气良好"},
            "MVFR":   {"risk_level": "medium",   "risk_label": "边缘天气"},
            "IFR":    {"risk_level": "high",      "risk_label": "仪表飞行条件"},
            "LIFR":   {"risk_level": "critical",  "risk_label": "极端低能见度"},
            "UNKNOWN": {"risk_level": "unknown",  "risk_label": "天气数据暂不可用"},
        }

        risk_info = risk_map.get(category, risk_map["UNKNOWN"])

        # 生成天气建议文本
        advice = self._build_weather_advice(category, rule_config["buffer_minutes"])

        return WeatherImpact(
            flight_rules=category,
            risk_level=risk_info["risk_level"],
            risk_label=risk_info["risk_label"],
            emoji=rule_config["emoji"],
            color=rule_config["color"],
            buffer_minutes=rule_config["buffer_minutes"],
            advice_text=advice,
        )

    # ----------------------------------------------------------
    # 航班延误计算
    # ----------------------------------------------------------

    def calculate_delay_minutes(
        self, scheduled: str, estimated: str
    ) -> DelayInfo:
        """
        计算航班延误分钟数。

        支持 FlightAware 常见时间格式:
          - "02:30p EDT" / "02:30PM EDT"
          - "14:30"
          - "2:30 PM"

        Args:
            scheduled: 计划到达时间字符串
            estimated: 预计到达时间字符串

        Returns:
            DelayInfo 对象，包含延误分钟数和解析状态

        使用示例:
            >>> engine = FlightDecisionEngine()
            >>> info = engine.calculate_delay_minutes("02:30p EDT", "03:05p EDT")
            >>> info.delay_minutes
            35
            >>> info.is_delayed
            True
        """
        result = DelayInfo(
            scheduled_raw=scheduled or "",
            estimated_raw=estimated or "",
        )

        # 输入校验
        if not scheduled or not estimated:
            result.parse_error = "计划时间或预计时间为空"
            result.is_on_time = False
            return result

        # 解析时间
        sched_dt = self._parse_time_string(scheduled)
        est_dt = self._parse_time_string(estimated)

        result.scheduled_dt = sched_dt
        result.estimated_dt = est_dt

        if sched_dt is None or est_dt is None:
            result.parse_error = (
                f"时间解析失败: scheduled='{scheduled}' estimated='{estimated}'"
            )
            result.is_on_time = False
            return result

        # 计算差值（处理跨午夜情况）
        delta = est_dt - sched_dt
        # 如果预计时间早于计划时间，可能是跨午夜（如 23:30 → 01:30）
        # 但需要排除真正提前到达的情况（如 02:15p → 02:30p 的 -15min）
        # 跨午夜的延误通常 > 12小时，而提前到达通常 < 12小时
        if delta.total_seconds() < -12 * 3600:
            est_dt = est_dt.replace(day=est_dt.day + 1)
            delta = est_dt - sched_dt
        delay_mins = int(delta.total_seconds() / 60)

        result.delay_minutes = delay_mins
        result.is_delayed = delay_mins > 0
        result.is_on_time = abs(delay_mins) <= 5  # ±5分钟视为准时

        return result

    # ----------------------------------------------------------
    # 航班匹配
    # ----------------------------------------------------------

    def find_target_flight(
        self, flights: List[Any], flight_number: str
    ) -> Optional[Any]:
        """
        在航班列表中匹配用户关注的航班。

        匹配规则（按优先级）:
          1. 精确匹配（忽略大小写）
          2. 去除空格后匹配
          3. 包含匹配（用户输入 "UA123" 可匹配 "UA0123"）

        Args:
            flights: FlightData 对象列表（来自 scraper.py）
            flight_number: 用户输入的航班号，如 "UA1234"

        Returns:
            匹配到的第一个 FlightData，未找到返回 None

        使用示例:
            >>> engine = FlightDecisionEngine()
            >>> flights = [MockFlight("UA1234"), MockFlight("AA5678")]
            >>> result = engine.find_target_flight(flights, "ua1234")
            >>> result.flight_number
            'UA1234'
        """
        if not flights or not flight_number:
            return None

        target = flight_number.strip().upper()
        if not target:
            return None

        # Pass 1: 精确匹配
        for f in flights:
            fn = getattr(f, "flight_number", None)
            if fn and fn.strip().upper() == target:
                return f

        # Pass 2: 去除空格后匹配
        for f in flights:
            fn = getattr(f, "flight_number", None)
            if fn and fn.replace(" ", "").upper() == target:
                return f

        # Pass 3: 数字部分去除前导零后匹配（处理 UA01234 vs UA1234）
        target_stripped = self._strip_flight_leading_zeros(target)
        for f in flights:
            fn = getattr(f, "flight_number", None)
            if fn:
                fn_stripped = self._strip_flight_leading_zeros(fn.strip().upper())
                if fn_stripped == target_stripped:
                    return f

        return None

    # ----------------------------------------------------------
    # 通知文案生成
    # ----------------------------------------------------------

    def generate_notification_text(
        self,
        flight_number: str,
        origin: str,
        estimated_arrival: str,
        delay_minutes: int = 0,
        flight_rules: Optional[str] = None,
        weather_description: Optional[str] = None,
        buffer_minutes: int = 0,
        travel_time_minutes: int = 30,
        recommended_departure: Optional[str] = None,
        flight_status: Optional[str] = None,
        airport_name: Optional[str] = None,
    ) -> str:
        """
        生成可直接发送给家人的接机通知文案。

        文案风格: 温馨、简洁、信息完整，适合微信/短信发送。

        Args:
            flight_number:        航班号，如 "UA1234"
            origin:               出发地，如 "Chicago (ORD)"
            estimated_arrival:    预计到达时间，如 "03:05 PM EDT"
            delay_minutes:        延误分钟数，正=延误，负=提前，0=准时
            flight_rules:         飞行规则，如 "IFR"
            weather_description:  天气描述，如 "Thunderstorms"
            buffer_minutes:       建议缓冲时间（分钟）
            travel_time_minutes:  到机场车程（分钟）
            recommended_departure: 建议出发时间（如已计算）
            flight_status:        航班状态文本
            airport_name:         机场名称

        Returns:
            格式化好的通知文案字符串

        使用示例:
            >>> engine = FlightDecisionEngine()
            >>> text = engine.generate_notification_text(
            ...     flight_number="UA1234",
            ...     origin="Chicago (ORD)",
            ...     estimated_arrival="03:05 PM EDT",
            ...     delay_minutes=35,
            ...     flight_rules="MVFR",
            ...     weather_description="Light rain",
            ... )
            >>> "UA1234" in text and "35" in text
            True
        """
        lines: List[str] = []

        # 标题
        airport_label = airport_name or "目的地机场"
        lines.append(f"接机提醒 — {airport_label}")
        lines.append("")

        # 航班信息
        lines.append(f"航班: {flight_number}")
        if origin:
            lines.append(f"路线: {origin} → {airport_label}")

        if estimated_arrival:
            lines.append(f"预计到达: {estimated_arrival}")

        # 航班状态
        if flight_status:
            lines.append(f"状态: {flight_status}")

        # 延误信息
        if delay_minutes > 5:
            lines.append(f"延误: +{delay_minutes} 分钟")
        elif delay_minutes < -5:
            lines.append(f"提前: {abs(delay_minutes)} 分钟")

        # 天气信息
        if flight_rules:
            category = self._normalize_flight_category(flight_rules)
            rule_info = FLIGHT_RULES_MAP.get(category, {})
            emoji = rule_info.get("emoji", "")
            label = rule_info.get("label", "")
            weather_line = f"机场天气: {emoji} {category}"
            if label:
                weather_line += f" ({label})"
            if weather_description:
                weather_line += f" — {weather_description}"
            lines.append(weather_line)

        lines.append("")

        # 决策建议
        advice = self._build_action_advice(
            delay_minutes=delay_minutes,
            flight_rules=flight_rules,
            buffer_minutes=buffer_minutes,
            flight_status=flight_status,
        )
        if advice:
            lines.append(f"建议: {advice}")

        # 出发时间（航班取消时不显示）
        if recommended_departure and delay_minutes >= 0 and not (
            flight_status and re.search(r'(?i)cancel', str(flight_status))
        ):
            lines.append(
                f"建议出发时间: {recommended_departure} "
                f"(按{travel_time_minutes}分钟车程)"
            )

        lines.append("")

        # 数据来源
        lines.append("数据来源: FlightAware (自动抓取)")

        return "\n".join(lines)

    # ----------------------------------------------------------
    # 综合决策编排（顶层入口）
    # ----------------------------------------------------------

    def generate_pickup_advice(
        self,
        flight: Optional[Any] = None,
        weather: Optional[Any] = None,
        travel_time_minutes: int = 30,
        fetch_timestamp: Optional[str] = None,
    ) -> PickupAdvice:
        """
        聚合天气与航班信息，输出完整的接机决策建议（顶层入口）。

        内部依次调用:
          1. parse_weather_impact()  — 评估天气风险
          2. calculate_delay_minutes() — 计算延误
          3. generate_notification_text() — 生成通知文案

        Args:
            flight:              FlightData 对象（来自 scraper.py），可为 None
            weather:             WeatherData 对象（来自 scraper.py），可为 None
            travel_time_minutes: 到机场车程，默认 30 分钟
            fetch_timestamp:     数据抓取时间戳

        Returns:
            PickupAdvice 对象，包含完整的展示内容与决策建议

        使用示例:
            >>> from scraper import WeatherData, FlightData
            >>> engine = FlightDecisionEngine()
            >>> w = WeatherData(flight_rules="IFR", weather_description="Rain")
            >>> f = FlightData(flight_number="UA1234", arrival_time="03:05p EDT")
            >>> advice = engine.generate_pickup_advice(flight=f, weather=w)
            >>> advice.risk_level
            'high'
        """
        advice = PickupAdvice(
            travel_time_minutes=travel_time_minutes,
            fetch_timestamp=fetch_timestamp,
        )

        # === 天气分析 ===
        flight_rules = getattr(weather, "flight_rules", None) if weather else None
        weather_desc = getattr(weather, "weather_description", None) if weather else None

        if flight_rules:
            impact = self.parse_weather_impact(flight_rules)
            advice.flight_rules = impact.flight_rules
            advice.weather_emoji = impact.emoji
            advice.weather_label = impact.risk_label
            advice.risk_level = impact.risk_level
            advice.buffer_minutes = impact.buffer_minutes
        else:
            # 无天气数据时的安全默认值
            advice.flight_rules = None
            advice.weather_emoji = "⚪"
            advice.weather_label = "天气数据暂不可用"
            advice.risk_level = "unknown"
            advice.buffer_minutes = 15  # 保守默认

        if weather_desc:
            advice.weather_description = weather_desc.strip()

        # === 航班分析 ===
        is_cancelled = False
        if flight:
            fn = getattr(flight, "flight_number", None)
            origin = getattr(flight, "origin", None)
            origin_code = getattr(flight, "origin_code", None)
            arr_time = getattr(flight, "arrival_time", None)
            dep_time = getattr(flight, "departure_time", None)
            status = getattr(flight, "status", None)

            advice.flight_number = fn
            advice.origin = origin or origin_code
            advice.scheduled_arrival = arr_time  # 基础表格中只有到达时间
            advice.estimated_arrival = arr_time
            advice.flight_status = status

            # 检测航班取消
            if status and re.search(r'(?i)cancel', str(status)):
                is_cancelled = True
                advice.delay_label = "已取消"
                advice.delay_minutes = 0
            else:
                # 尝试从 status 文本中提取延误信息
                delay_from_status = self._extract_delay_from_status(status)
                if delay_from_status is not None:
                    advice.delay_minutes = delay_from_status
                    advice.delay_label = (
                        f"延误 {delay_from_status} 分钟"
                        if delay_from_status > 0
                        else f"提前 {abs(delay_from_status)} 分钟"
                    )
                else:
                    advice.delay_label = "准时"

        # === 建议出发时间（航班取消时不计算） ===
        if not is_cancelled:
            total_buffer = advice.buffer_minutes + advice.delay_minutes
            if flight and getattr(flight, "arrival_time", None):
                departure = self._calculate_departure_time(
                    arrival_text=flight.arrival_time,
                    buffer_minutes=total_buffer,
                    travel_time_minutes=travel_time_minutes,
                )
                if departure:
                    advice.recommended_departure = departure

        # === 行动建议 ===
        advice.action_advice = self._build_action_advice(
            delay_minutes=advice.delay_minutes,
            flight_rules=advice.flight_rules,
            buffer_minutes=advice.buffer_minutes,
            flight_status=advice.flight_status,
        )

        # === 通知文案 ===
        advice.notification_text = self.generate_notification_text(
            flight_number=advice.flight_number or "未知航班",
            origin=advice.origin or "",
            estimated_arrival=advice.estimated_arrival or "待确认",
            delay_minutes=advice.delay_minutes,
            flight_rules=advice.flight_rules,
            weather_description=advice.weather_description,
            buffer_minutes=advice.buffer_minutes,
            travel_time_minutes=travel_time_minutes,
            recommended_departure=advice.recommended_departure,
            flight_status=advice.flight_status,
        )

        return advice

    # ==========================================================
    # 内部工具方法
    # ==========================================================

    @staticmethod
    def _strip_flight_leading_zeros(flight_number: str) -> str:
        """
        去除航班号数字部分的前导零，用于模糊匹配。

        "UA01234" → "UA1234"
        "AA0056"  → "AA56"
        "SWA100"  → "SWA100"（无前导零，不变）

        Args:
            flight_number: 大写航班号

        Returns:
            去除数字前导零后的航班号
        """
        m = re.match(r'^([A-Z]+)0*(\d+)$', flight_number)
        if m:
            return m.group(1) + m.group(2)
        return flight_number

    @staticmethod
    def _normalize_flight_category(raw: Optional[str]) -> str:
        """
        标准化飞行规则字符串。

        处理大小写、前后空格、以及常见变体（如 "I.P.R."）。

        Args:
            raw: 原始飞行规则字符串

        Returns:
            标准化后的 "VFR" / "MVFR" / "IFR" / "LIFR" / "UNKNOWN"，
            无法识别返回 "UNKNOWN"
        """
        if not raw:
            return "UNKNOWN"

        cleaned = raw.strip().upper().replace(".", "").replace(" ", "")

        # 直接匹配
        if cleaned in ("VFR", "MVFR", "IFR", "LIFR"):
            return cleaned

        # 模糊匹配（使用单词边界，避免子串误判）
        import re as _re
        if _re.search(r'\bLIFR\b', cleaned):
            return "LIFR"
        if _re.search(r'\bMVFR\b', cleaned):
            return "MVFR"
        if _re.search(r'\bIFR\b', cleaned):
            return "IFR"
        if _re.search(r'\bVFR\b', cleaned):
            return "VFR"

        return "UNKNOWN"

    @staticmethod
    def _parse_time_string(time_str: str) -> Optional[datetime]:
        """
        解析 FlightAware 风格的时间字符串。

        支持格式:
          - "02:30p EDT" / "02:30PM EDT"   → 14:30
          - "12:04a EDT" / "12:04AM EDT"   → 00:04
          - "14:30" / "14:30:00"           → 14:30
          - "2:30 PM"                      → 14:30

        Args:
            time_str: 时间字符串

        Returns:
            datetime 对象（仅含时分），解析失败返回 None
        """
        if not time_str or not time_str.strip():
            return None

        s = time_str.strip()

        # 模式 1: "02:30p EDT" 或 "02:30PM EDT"（FlightAware 最常见格式）
        m = re.match(
            r'(\d{1,2}):(\d{2})\s*([AaPp])\.?[Mm]?\.?\s*(\w{2,3})?$',
            s,
        )
        if m:
            hour = int(m.group(1))
            minute = int(m.group(2))
            ampm = m.group(3).upper()
            if ampm == "P" and hour != 12:
                hour += 12
            elif ampm == "A" and hour == 12:
                hour = 0
            return datetime(2000, 1, 1, hour, minute)

        # 模式 2: "14:30" 或 "14:30:00"（24小时制）
        m = re.match(r'(\d{1,2}):(\d{2})(?::(\d{2}))?$', s)
        if m:
            hour = int(m.group(1))
            minute = int(m.group(2))
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return datetime(2000, 1, 1, hour, minute)

        # 模式 3: "2:30 PM"（带空格的 AM/PM）
        m = re.match(
            r'(\d{1,2}):(\d{2})\s*([AaPp])[Mm]',
            s,
        )
        if m:
            hour = int(m.group(1))
            minute = int(m.group(2))
            ampm = m.group(3).upper()
            if ampm == "P" and hour != 12:
                hour += 12
            elif ampm == "A" and hour == 12:
                hour = 0
            return datetime(2000, 1, 1, hour, minute)

        return None

    @staticmethod
    def _extract_delay_from_status(status_text: Optional[str]) -> Optional[int]:
        """
        从航班状态文本中提取延误分钟数。

        能识别的格式:
          - "Delayed 35 minutes"    → 35
          - "Delayed 1h 20m"        → 80
          - "Delayed 2 hours"       → 120
          - "Arrived" / "On Time"   → 0
          - "Cancelled"             → None (特殊标记)

        Args:
            status_text: 航班状态文本

        Returns:
            延误分钟数，无法提取返回 None，取消返回 None
        """
        if not status_text:
            return None

        text = status_text.strip()

        # 取消
        if re.search(r'(?i)cancel', text):
            return None

        # "Delayed 35 minutes" 或 "Delayed 35min"
        m = re.search(r'(?i)delayed?\s+(\d+)\s*(?:min|minute)', text)
        if m:
            return int(m.group(1))

        # "Delayed 1h 20m" 或 "Delayed 2 hours"
        m = re.search(r'(?i)delayed?\s+(\d+)\s*h(?:our)?', text)
        if m:
            hours = int(m.group(1))
            mins_match = re.search(r'(\d+)\s*m(?:in)?', text)
            extra_mins = int(mins_match.group(1)) if mins_match else 0
            return hours * 60 + extra_mins

        # "Delayed" 但没有具体数字
        if re.search(r'(?i)delay', text):
            return 30  # 默认按 30 分钟估算

        # 准时/已到达
        if re.search(r'(?i)(?:on.?time|arrived|landed|scheduled)', text):
            return 0

        return None

    def _calculate_departure_time(
        self,
        arrival_text: str,
        buffer_minutes: int,
        travel_time_minutes: int,
    ) -> Optional[str]:
        """
        根据到达时间和缓冲策略计算建议出发时间。

        公式: 出发时间 = 到达时间 - 车程 - 缓冲时间

        Args:
            arrival_text:       预计到达时间文本
            buffer_minutes:     缓冲时间（天气+延误）
            travel_time_minutes: 到机场车程

        Returns:
            格式化的出发时间字符串，如 "02:05 PM"，计算失败返回 None
        """
        arr_dt = self._parse_time_string(arrival_text)
        if arr_dt is None:
            return None

        total_offset = buffer_minutes + travel_time_minutes
        depart_dt = arr_dt - timedelta(minutes=total_offset)

        # 跨日检测：如果出发时间回退到前一天，说明车程+缓冲超过到达时间距午夜的时间
        # 这种情况下时间值仍然正确，但添加提示
        if depart_dt.day < arr_dt.day:
            # 格式化为 12 小时制，附加跨日提示
            time_str = depart_dt.strftime("%I:%M %p").lstrip("0")
            return f"{time_str} (前一晚)"

        # 格式化为 12 小时制
        return depart_dt.strftime("%I:%M %p").lstrip("0")

    @staticmethod
    def _build_weather_advice(category: str, buffer_minutes: int) -> str:
        """
        生成天气相关的建议文本。

        Args:
            category:       飞行规则
            buffer_minutes: 缓冲时间

        Returns:
            建议文本字符串
        """
        advice_map = {
            "VFR":  "天气良好，按预计到达时间出发即可。",
            "MVFR": (
                f"边缘天气条件，航班可能有小幅延误，"
                f"建议推迟{buffer_minutes}分钟出发。"
            ),
            "IFR":  (
                f"仪表飞行条件，航班可能延误，"
                f"建议推迟{buffer_minutes}分钟出发，持续关注航班状态。"
            ),
            "LIFR": (
                f"极端低能见度！航班延误或取消概率较高，"
                f"建议推迟{buffer_minutes}分钟出发，并做好航班取消的备选方案。"
            ),
        }
        return advice_map.get(category, "天气数据暂时无法获取，建议保守预留缓冲时间。")

    @staticmethod
    def _build_action_advice(
        delay_minutes: int,
        flight_rules: Optional[str],
        buffer_minutes: int,
        flight_status: Optional[str],
    ) -> str:
        """
        综合延误与天气，生成一句话行动建议。

        Args:
            delay_minutes:   延误分钟数
            flight_rules:    飞行规则
            buffer_minutes:  天气缓冲时间
            flight_status:   航班状态文本

        Returns:
            一句话行动建议
        """
        # 航班取消
        if flight_status and re.search(r'(?i)cancel', str(flight_status)):
            return "航班已取消，请确认其他航班或联系航空公司。"

        # 航班延误显著
        if delay_minutes > 60:
            return (
                f"航班延误超过{delay_minutes}分钟，"
                f"建议推迟出门，并持续关注航班动态。"
            )
        if delay_minutes > 30:
            return (
                f"航班延误约{delay_minutes}分钟，"
                f"可以适当推迟出发。"
            )
        if delay_minutes > 5:
            return (
                f"航班小幅延误约{delay_minutes}分钟，"
                f"可稍作推迟出发。"
            )

        # 航班提前
        if delay_minutes < -5:
            return (
                f"航班提前{abs(delay_minutes)}分钟到达，"
                f"可适当提前出发。"
            )

        # 天气恶劣
        if flight_rules in ("IFR", "LIFR"):
            return (
                f"当前{flight_rules}天气条件，"
                f"建议比平时多预留{buffer_minutes}分钟缓冲。"
            )

        # 正常
        if delay_minutes <= 5:
            return "航班基本准时，按预计到达时间安排出发即可。"

        return ""


# ============================================================
# 便捷函数
# ============================================================

def quick_advice(
    flight: Optional[Any] = None,
    weather: Optional[Any] = None,
    travel_time_minutes: int = 30,
) -> PickupAdvice:
    """
    一行代码获取接机建议。

    Args:
        flight:              FlightData 对象
        weather:             WeatherData 对象
        travel_time_minutes: 到机场车程（分钟）

    Returns:
        PickupAdvice 对象
    """
    engine = FlightDecisionEngine()
    return engine.generate_pickup_advice(
        flight=flight,
        weather=weather,
        travel_time_minutes=travel_time_minutes,
    )
