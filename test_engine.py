"""
test_engine.py — FlightDecisionEngine 单元测试

所有测试使用 Mock 数据，不依赖网络和外部服务。
运行: python test_engine.py
"""

import sys
from dataclasses import dataclass
from typing import Optional

# 简易测试框架（无 pytest 依赖）
_passed = 0
_failed = 0
_errors = []


def assert_eq(actual, expected, msg=""):
    global _passed, _failed, _errors
    if actual == expected:
        _passed += 1
    else:
        _failed += 1
        _errors.append(f"FAIL: {msg} — expected {expected!r}, got {actual!r}")


def assert_true(value, msg=""):
    global _passed, _failed, _errors
    if value:
        _passed += 1
    else:
        _failed += 1
        _errors.append(f"FAIL: {msg} — expected truthy, got {value!r}")


def assert_none(value, msg=""):
    global _passed, _failed, _errors
    if value is None:
        _passed += 1
    else:
        _failed += 1
        _errors.append(f"FAIL: {msg} — expected None, got {value!r}")


def assert_not_none(value, msg=""):
    global _passed, _failed, _errors
    if value is not None:
        _passed += 1
    else:
        _failed += 1
        _errors.append(f"FAIL: {msg} — expected not None")


def section(name):
    print(f"\n{'='*60}")
    print(f"  {name}")
    print(f"{'='*60}")


# ============================================================
# Mock 数据
# ============================================================

@dataclass
class MockWeather:
    flight_rules: Optional[str] = None
    weather_description: Optional[str] = None
    temperature: Optional[str] = None
    wind_direction: Optional[str] = None
    wind_speed: Optional[str] = None
    visibility: Optional[str] = None
    remarks: Optional[str] = None
    metar_raw: Optional[str] = None


@dataclass
class MockFlight:
    flight_number: Optional[str] = None
    origin: Optional[str] = None
    origin_code: Optional[str] = None
    destination: Optional[str] = None
    destination_code: Optional[str] = None
    departure_time: Optional[str] = None
    arrival_time: Optional[str] = None
    status: Optional[str] = None


# ============================================================
# 导入引擎
# ============================================================

from engine import FlightDecisionEngine, WeatherImpact, DelayInfo, PickupAdvice

engine = FlightDecisionEngine()


# ============================================================
# 测试 1: parse_weather_impact
# ============================================================

section("1. parse_weather_impact — 天气影响评估")

# VFR → 低风险
impact = engine.parse_weather_impact("VFR")
assert_eq(impact.flight_rules, "VFR", "VFR.flight_rules")
assert_eq(impact.risk_level, "low", "VFR.risk_level")
assert_eq(impact.buffer_minutes, 0, "VFR.buffer_minutes")
assert_eq(impact.emoji, "🟢", "VFR.emoji")
assert_true("天气良好" in impact.risk_label, "VFR.risk_label")

# MVFR → 中等风险
impact = engine.parse_weather_impact("MVFR")
assert_eq(impact.flight_rules, "MVFR", "MVFR.flight_rules")
assert_eq(impact.risk_level, "medium", "MVFR.risk_level")
assert_eq(impact.buffer_minutes, 20, "MVFR.buffer_minutes")
assert_eq(impact.emoji, "🟡", "MVFR.emoji")

# IFR → 高风险
impact = engine.parse_weather_impact("IFR")
assert_eq(impact.flight_rules, "IFR", "IFR.flight_rules")
assert_eq(impact.risk_level, "high", "IFR.risk_level")
assert_eq(impact.buffer_minutes, 45, "IFR.buffer_minutes")
assert_eq(impact.emoji, "🔴", "IFR.emoji")

# LIFR → 极端风险
impact = engine.parse_weather_impact("LIFR")
assert_eq(impact.flight_rules, "LIFR", "LIFR.flight_rules")
assert_eq(impact.risk_level, "critical", "LIFR.risk_level")
assert_eq(impact.buffer_minutes, 60, "LIFR.buffer_minutes")
assert_eq(impact.emoji, "🟣", "LIFR.emoji")

# 小写输入
impact = engine.parse_weather_impact("ifr")
assert_eq(impact.flight_rules, "IFR", "lowercase 'ifr'")

# 带空格输入
impact = engine.parse_weather_impact("  MVFR  ")
assert_eq(impact.flight_rules, "MVFR", "padded '  MVFR  '")

# None 输入 → 安全默认
impact = engine.parse_weather_impact(None)
assert_eq(impact.flight_rules, "UNKNOWN", "None → UNKNOWN default")
assert_eq(impact.risk_level, "unknown", "None → unknown risk")

# 无法识别的输入 → 安全默认
impact = engine.parse_weather_impact("UNKNOWN")
assert_eq(impact.flight_rules, "UNKNOWN", "UNKNOWN → UNKNOWN")
assert_eq(impact.risk_level, "unknown", "UNKNOWN → unknown risk")
assert_eq(impact.buffer_minutes, 15, "UNKNOWN → 15min buffer")


# ============================================================
# 测试 2: calculate_delay_minutes
# ============================================================

section("2. calculate_delay_minutes — 延误计算")

# 正常延误: 02:30p → 03:05p = +35min
info = engine.calculate_delay_minutes("02:30p EDT", "03:05p EDT")
assert_eq(info.delay_minutes, 35, "delay 02:30p→03:05p")
assert_true(info.is_delayed, "is_delayed True")
assert_true(not info.is_on_time, "is_on_time False")

# 准时: 02:30p → 02:33p = +3min (within ±5 tolerance)
info = engine.calculate_delay_minutes("02:30p EDT", "02:33p EDT")
assert_eq(info.delay_minutes, 3, "on-time +3min")
assert_true(info.is_on_time, "is_on_time True (within 5min)")

# 提前: 02:30p → 02:15p = -15min
info = engine.calculate_delay_minutes("02:30p EDT", "02:15p EDT")
assert_eq(info.delay_minutes, -15, "early -15min")
assert_true(not info.is_delayed, "not is_delayed")
assert_true(not info.is_on_time, "not is_on_time for -15")

# 24小时制: 14:30 → 15:05 = +35min
info = engine.calculate_delay_minutes("14:30", "15:05")
assert_eq(info.delay_minutes, 35, "24h format delay")

# 大延误: 12:00p → 01:45p = +105min
info = engine.calculate_delay_minutes("12:00p EDT", "01:45p EDT")
assert_eq(info.delay_minutes, 105, "big delay 105min")

# 跨午夜: 11:30p → 01:30a = +120min
info = engine.calculate_delay_minutes("11:30p EDT", "01:30a EDT")
assert_eq(info.delay_minutes, 120, "cross-midnight delay 120min")

# 空输入
info = engine.calculate_delay_minutes("", "03:05p EDT")
assert_not_none(info.parse_error, "empty scheduled")
assert_eq(info.delay_minutes, 0, "empty → 0")

info = engine.calculate_delay_minutes("02:30p EDT", "")
assert_not_none(info.parse_error, "empty estimated")

# None 输入
info = engine.calculate_delay_minutes(None, None)
assert_not_none(info.parse_error, "None inputs")

# 无法解析的格式
info = engine.calculate_delay_minutes("Landed 2h ago", "03:05p EDT")
assert_not_none(info.parse_error, "unparseable format")


# ============================================================
# 测试 3: find_target_flight
# ============================================================

section("3. find_target_flight — 航班匹配")

flights = [
    MockFlight(flight_number="UA1234", origin="Chicago"),
    MockFlight(flight_number="AA5678", origin="Dallas"),
    MockFlight(flight_number="SWA100", origin="Denver"),
]

# 精确匹配
f = engine.find_target_flight(flights, "UA1234")
assert_not_none(f, "exact match")
assert_eq(f.flight_number, "UA1234", "exact match number")

# 大小写不敏感
f = engine.find_target_flight(flights, "ua1234")
assert_not_none(f, "case insensitive")
assert_eq(f.flight_number, "UA1234", "case insensitive number")

# 带空格
f = engine.find_target_flight(flights, " AA5678 ")
assert_not_none(f, "padded match")

# 不存在的航班
f = engine.find_target_flight(flights, "DL9999")
assert_none(f, "not found")

# 空列表
f = engine.find_target_flight([], "UA1234")
assert_none(f, "empty list")

# 空航班号
f = engine.find_target_flight(flights, "")
assert_none(f, "empty flight_number")

# None 输入
f = engine.find_target_flight(None, "UA1234")
assert_none(f, "None flights list")

# 包含匹配（前缀零）
flights2 = [MockFlight(flight_number="UA01234", origin="Test")]
f = engine.find_target_flight(flights2, "UA1234")
assert_not_none(f, "prefix zero match")


# ============================================================
# 测试 4: generate_notification_text
# ============================================================

section("4. generate_notification_text — 通知文案生成")

# 基本文案
text = engine.generate_notification_text(
    flight_number="UA1234",
    origin="Chicago (ORD)",
    estimated_arrival="03:05 PM EDT",
)
assert_true("UA1234" in text, "text contains flight number")
assert_true("Chicago" in text, "text contains origin")
assert_true("03:05 PM" in text, "text contains arrival time")
assert_true("FlightAware" in text, "text contains source")

# 含延误
text = engine.generate_notification_text(
    flight_number="UA1234",
    origin="Chicago (ORD)",
    estimated_arrival="03:05 PM EDT",
    delay_minutes=35,
)
assert_true("+35" in text, "text contains delay")

# 含天气
text = engine.generate_notification_text(
    flight_number="UA1234",
    origin="Chicago (ORD)",
    estimated_arrival="03:05 PM EDT",
    flight_rules="IFR",
    weather_description="Thunderstorms",
)
assert_true("IFR" in text, "text contains flight rules")
assert_true("Thunderstorms" in text, "text contains weather desc")

# 含建议出发时间
text = engine.generate_notification_text(
    flight_number="UA1234",
    origin="Chicago (ORD)",
    estimated_arrival="03:05 PM EDT",
    recommended_departure="02:00 PM",
    travel_time_minutes=30,
)
assert_true("02:00 PM" in text, "text contains departure time")
assert_true("30" in text, "text contains travel time")

# 含航班取消
text = engine.generate_notification_text(
    flight_number="UA1234",
    origin="Chicago (ORD)",
    estimated_arrival="03:05 PM EDT",
    flight_status="Cancelled",
)
assert_true("Cancelled" in text, "text contains cancelled status")


# ============================================================
# 测试 5: generate_pickup_advice — 综合决策
# ============================================================

section("5. generate_pickup_advice — 综合决策编排")

# 场景 1: IFR 天气 + 正常航班
weather = MockWeather(flight_rules="IFR", weather_description="Thunderstorms")
flight = MockFlight(
    flight_number="UA1234",
    origin="Chicago (ORD)",
    origin_code="ORD",
    arrival_time="03:05p EDT",
)
advice = engine.generate_pickup_advice(
    flight=flight, weather=weather, travel_time_minutes=30
)
assert_eq(advice.flight_rules, "IFR", "advice.flight_rules")
assert_eq(advice.risk_level, "high", "advice.risk_level")
assert_eq(advice.buffer_minutes, 45, "advice.buffer_minutes")
assert_eq(advice.flight_number, "UA1234", "advice.flight_number")
assert_true(len(advice.notification_text) > 50, "notification_text not empty")
assert_true("IFR" in advice.notification_text, "notification has IFR")

# 场景 2: VFR 天气 + 准时航班
weather = MockWeather(flight_rules="VFR", weather_description="Clear skies")
flight = MockFlight(
    flight_number="AA5678",
    arrival_time="02:30p EDT",
)
advice = engine.generate_pickup_advice(
    flight=flight, weather=weather, travel_time_minutes=20
)
assert_eq(advice.risk_level, "low", "VFR risk low")
assert_eq(advice.buffer_minutes, 0, "VFR buffer 0")

# 场景 3: 无天气数据
flight = MockFlight(flight_number="SWA100", arrival_time="05:00p EDT")
advice = engine.generate_pickup_advice(flight=flight, weather=None)
assert_eq(advice.risk_level, "unknown", "no weather → unknown")
assert_eq(advice.buffer_minutes, 15, "no weather → 15min default")

# 场景 4: 无航班数据
weather = MockWeather(flight_rules="MVFR")
advice = engine.generate_pickup_advice(flight=None, weather=weather)
assert_none(advice.flight_number, "no flight → None number")
assert_eq(advice.risk_level, "medium", "MVFR medium")

# 场景 5: 全空
advice = engine.generate_pickup_advice(flight=None, weather=None)
assert_true(len(advice.notification_text) > 0, "empty still produces text")

# 场景 6: 航班取消
weather = MockWeather(flight_rules="IFR")
flight = MockFlight(
    flight_number="UA9999",
    arrival_time="03:00p EDT",
    status="Cancelled",
)
advice = engine.generate_pickup_advice(flight=flight, weather=weather)
assert_true("取消" in advice.action_advice, "cancelled in advice")
assert_eq(advice.delay_label, "已取消", "cancelled delay_label")
assert_none(advice.recommended_departure, "cancelled no departure time")

# 场景 7: 中等延误 (6-30分钟)
weather = MockWeather(flight_rules="VFR")
flight = MockFlight(
    flight_number="AA1234",
    arrival_time="03:00p EDT",
    status="Delayed 15 minutes",
)
advice = engine.generate_pickup_advice(flight=flight, weather=weather)
assert_true(len(advice.action_advice) > 0, "medium delay has advice")


# ============================================================
# 测试 6: 内部工具方法
# ============================================================

section("6. 内部工具方法")

# _normalize_flight_category
assert_eq(engine._normalize_flight_category("VFR"), "VFR", "norm VFR")
assert_eq(engine._normalize_flight_category("ifr"), "IFR", "norm ifr")
assert_eq(engine._normalize_flight_category("  MVFR  "), "MVFR", "norm padded")
assert_eq(engine._normalize_flight_category("I.F.R."), "IFR", "norm dotted")
assert_eq(engine._normalize_flight_category(None), "UNKNOWN", "norm None")
assert_eq(engine._normalize_flight_category(""), "UNKNOWN", "norm empty")
assert_eq(engine._normalize_flight_category("GARBAGE"), "UNKNOWN", "norm garbage")

# _parse_time_string
dt = engine._parse_time_string("02:30p EDT")
assert_not_none(dt, "parse 02:30p")
assert_eq(dt.hour, 14, "parse 02:30p hour")
assert_eq(dt.minute, 30, "parse 02:30p minute")

dt = engine._parse_time_string("12:04a EDT")
assert_not_none(dt, "parse 12:04a")
assert_eq(dt.hour, 0, "parse 12:04a hour")
assert_eq(dt.minute, 4, "parse 12:04a minute")

dt = engine._parse_time_string("14:30")
assert_not_none(dt, "parse 14:30")
assert_eq(dt.hour, 14, "parse 14:30 hour")

dt = engine._parse_time_string("2:30 PM")
assert_not_none(dt, "parse 2:30 PM")
assert_eq(dt.hour, 14, "parse 2:30 PM hour")

dt = engine._parse_time_string("")
assert_none(dt, "parse empty")

dt = engine._parse_time_string(None)
assert_none(dt, "parse None")

# _extract_delay_from_status
assert_eq(engine._extract_delay_from_status("Delayed 35 minutes"), 35, "extract 35min")
assert_eq(engine._extract_delay_from_status("Delayed 1h 20m"), 80, "extract 1h20m")
assert_eq(engine._extract_delay_from_status("Delayed 2 hours"), 120, "extract 2h")
assert_eq(engine._extract_delay_from_status("Delayed"), 30, "extract generic delay")
assert_eq(engine._extract_delay_from_status("On Time"), 0, "extract on time")
assert_eq(engine._extract_delay_from_status("Arrived"), 0, "extract arrived")
assert_none(engine._extract_delay_from_status("Cancelled"), "extract cancelled")
assert_none(engine._extract_delay_from_status(None), "extract None")
assert_none(engine._extract_delay_from_status("En Route"), "extract en route")


# ============================================================
# 测试 7: scraper 模块 — 机场代码转换与数据清洗
# ============================================================

section("7. scraper 模块 — 机场代码转换与数据清洗")

from scraper import FlightAwareScraper

scraper = FlightAwareScraper()

# _resolve_airport_code
assert_eq(scraper._resolve_airport_code("KPIT"), "KPIT", "ICAO 4-letter")
assert_eq(scraper._resolve_airport_code("PIT"), "KPIT", "IATA 3-letter → ICAO")
assert_eq(scraper._resolve_airport_code("LHR"), "EGLL", "IATA international LHR")
assert_eq(scraper._resolve_airport_code("jfk"), "KJFK", "lowercase jfk")
assert_eq(scraper._resolve_airport_code("  ord  "), "KORD", "padded ord")

# 无效代码
try:
    scraper._resolve_airport_code("")
    assert_true(False, "empty code should raise")
except Exception:
    assert_true(True, "empty code raises")

try:
    scraper._resolve_airport_code("AB")
    assert_true(False, "2-letter code should raise")
except Exception:
    assert_true(True, "2-letter code raises")

try:
    scraper._resolve_airport_code("1234")
    assert_true(False, "numeric code should raise")
except Exception:
    assert_true(True, "numeric code raises")

# _clean_time_string
assert_eq(scraper._clean_time_string("06:27a EDT"), "06:27a EDT", "clean normal")
assert_eq(scraper._clean_time_string("07:02a\n\tEDT"), "07:02a EDT", "clean whitespace")
assert_eq(scraper._clean_time_string("12:30p &nbsp;CDT"), "12:30p CDT", "clean nbsp")
assert_eq(scraper._clean_time_string("03:05p &amp; rain"), "03:05p & rain", "clean amp")

# _is_cloudflare_challenge
assert_true(scraper._is_cloudflare_challenge("<html>Just a moment...</html>"), "cf detect 1")
assert_true(scraper._is_cloudflare_challenge('<html>cf-challenge-running</html>'), "cf detect 2")
assert_true(not scraper._is_cloudflare_challenge("<html>Normal page</html>"), "cf detect normal")


# ============================================================
# 测试报告
# ============================================================

print(f"\n{'='*60}")
print(f"  测试结果")
print(f"{'='*60}")
print(f"  通过: {_passed}")
print(f"  失败: {_failed}")
print(f"  总计: {_passed + _failed}")

if _errors:
    print(f"\n  失败详情:")
    for e in _errors:
        print(f"    {e}")

print()
sys.exit(1 if _failed else 0)
