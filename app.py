"""
app.py — 智能接机"免焦虑"助手 · Streamlit 主入口

启动方式:
    streamlit run app.py

架构:
    用户交互 → scraper.py (爬虫) → engine.py (决策) → agent.py (AI) → 本文件 (渲染)
"""

import html as html_module
import logging
from typing import Optional, List, Dict, Any, Tuple

import streamlit as st

from scraper import FlightAwareScraper, AirportData, WeatherData, FlightData
from engine import FlightDecisionEngine, PickupAdvice
from agent import AirportAgent

# ============================================================
# 全局配置
# ============================================================

st.set_page_config(
    page_title="智能接机助手",
    page_icon="✈️",
    layout="centered",
    initial_sidebar_state="expanded",
)

# 抑制第三方库日志噪音
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("requests").setLevel(logging.WARNING)

# ============================================================
# 自定义 CSS 样式
# ============================================================

st.markdown("""
<style>
    /* 全局字体优化 */
    .main .block-container {
        padding-top: 2rem;
        max-width: 800px;
    }

    /* 天气卡片 */
    .weather-card {
        padding: 1.2rem;
        border-radius: 0.8rem;
        margin-bottom: 1rem;
    }

    /* 航班信息卡片 */
    .flight-card {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        padding: 1.5rem;
        border-radius: 0.8rem;
        margin-bottom: 1rem;
    }
    .flight-card h3 {
        color: white;
        margin-top: 0;
    }

    /* 通知文案区域 */
    .notification-box {
        background-color: #f0f2f6;
        border-left: 4px solid #667eea;
        padding: 1rem 1.2rem;
        border-radius: 0 0.5rem 0.5rem 0;
        font-size: 0.95rem;
        line-height: 1.6;
        white-space: pre-wrap;
    }

    /* 风险指示条 */
    .risk-bar {
        height: 6px;
        border-radius: 3px;
        margin: 0.5rem 0;
    }
</style>
""", unsafe_allow_html=True)


# ============================================================
# 初始化（缓存实例，避免重复创建）
# ============================================================

@st.cache_resource
def get_scraper() -> FlightAwareScraper:
    """获取爬虫单例（跨会话复用 Session）"""
    return FlightAwareScraper()


@st.cache_resource
def get_engine() -> FlightDecisionEngine:
    """获取决策引擎单例"""
    return FlightDecisionEngine()


@st.cache_resource
def get_agent() -> AirportAgent:
    """获取 AI 客服代理单例"""
    return AirportAgent()


@st.cache_data(ttl=300, show_spinner=False)
def cached_get_airport_data(airport_code: str) -> AirportData:
    """带 5 分钟缓存的机场数据获取，避免每次渲染都触发爬虫请求。"""
    scraper = get_scraper()
    return scraper.get_airport_data(airport_code)


# ============================================================
# 侧边栏 — 输入面板
# ============================================================

def render_sidebar() -> Tuple[str, str, int, bool]:
    """
    渲染侧边栏输入面板。

    Returns:
        (airport_code, flight_number, travel_time_minutes, query_clicked)
    """
    with st.sidebar:
        st.markdown("## ✈️ 查询参数")
        st.markdown("---")

        # 机场代码输入
        airport_code = st.text_input(
            "机场代码",
            value="KPIT",
            max_chars=4,
            help="输入 IATA (3位, 如 PIT) 或 ICAO (4位, 如 KPIT) 机场代码",
            placeholder="KPIT",
        ).strip().upper()

        # 航班号输入（可选）
        flight_number = st.text_input(
            "航班号（可选）",
            value="",
            max_chars=8,
            help="输入航班号以追踪特定航班，如 UA1234。留空则显示全部到达航班。",
            placeholder="UA1234",
        ).strip().upper()

        st.markdown("---")

        # 车程设置
        travel_time = st.slider(
            "到机场车程（分钟）",
            min_value=10,
            max_value=120,
            value=30,
            step=5,
            help="从当前位置驾车到机场的预估时间",
        )

        st.markdown("---")

        # 查询按钮
        query_clicked = st.button(
            "🔍 智能评估",
            type="primary",
            use_container_width=True,
        )

        st.markdown("---")

        # 使用说明
        with st.expander("📖 使用说明", expanded=False):
            st.markdown("""
            **操作步骤:**
            1. 输入机场代码（如 `KPIT` 或 `PIT`）
            2. 可选填航班号精确追踪
            3. 设置到机场的车程
            4. 点击「智能评估」

            **数据来源:**
            所有数据通过爬虫从 FlightAware 实时抓取，使用 XPath 精确解析。

            **天气指标:**
            - 🟢 VFR — 目视飞行，天气良好
            - 🟡 MVFR — 边缘天气，可能小幅延误
            - 🔴 IFR — 仪表飞行，航班可能延误
            - 🟣 LIFR — 极端低能见度，高延误风险
            """)

        # 底部信息
        st.markdown(
            "<div style='text-align:center; color:#888; font-size:0.8rem; margin-top:2rem;'>"
            "数据来源: FlightAware (XPath 爬虫抓取)<br>"
            "仅供出行参考，请以航空公司官方信息为准"
            "</div>",
            unsafe_allow_html=True,
        )

    return airport_code, flight_number, travel_time, query_clicked


# ============================================================
# 主区域 — 天气面板
# ============================================================

def render_weather_panel(weather: WeatherData, advice: PickupAdvice) -> None:
    """
    渲染天气概览面板。

    Args:
        weather: 爬虫抓取的天气原始数据
        advice:  引擎决策结果
    """
    st.markdown("### 🌤️ 机场天气")

    # 风险色值映射
    risk_colors = {
        "low":      "#28a745",
        "medium":   "#ffc107",
        "high":     "#fd7e14",
        "critical": "#dc3545",
        "unknown":  "#6c757d",
    }
    color = risk_colors.get(advice.risk_level, "#6c757d")

    # 天气指标行
    col1, col2, col3 = st.columns(3)

    with col1:
        rules_display = advice.flight_rules or "N/A"
        st.metric(
            label="飞行规则",
            value=f"{advice.weather_emoji} {rules_display}",
            help=f"风险等级: {advice.weather_label}",
        )

    with col2:
        temp = getattr(weather, "temperature", None) or "N/A"
        st.metric(label="温度", value=temp)

    with col3:
        vis = getattr(weather, "visibility", None) or "N/A"
        st.metric(label="能见度", value=vis)

    # 天气描述
    desc = advice.weather_description or getattr(weather, "weather_description", None)
    if desc:
        wind_dir = getattr(weather, "wind_direction", None) or ""
        wind_spd = getattr(weather, "wind_speed", None) or ""
        wind_text = f"{wind_dir} {wind_spd}".strip()

        info_parts = [f"**天气状况:** {desc}"]
        if wind_text:
            info_parts.append(f"**风况:** {wind_text}")
        remarks = getattr(weather, "remarks", None)
        if remarks:
            info_parts.append(f"**备注:** {remarks}")

        st.markdown("  |  ".join(info_parts))

    # 风险指示条
    st.markdown(
        f'<div class="risk-bar" style="background: {color};"></div>',
        unsafe_allow_html=True,
    )

    # 风险提示
    if advice.risk_level == "critical":
        st.error(f"⚠️ **极端天气警告:** {advice.action_advice}")
    elif advice.risk_level == "high":
        st.warning(f"⚠️ **天气预警:** {advice.action_advice}")
    elif advice.risk_level == "medium":
        st.info(f"ℹ️ **天气提示:** {advice.action_advice}")
    else:
        st.success(f"✅ {advice.action_advice}")

    # METAR 原始报文（可折叠）
    metar = getattr(weather, "metar_raw", None)
    if metar:
        with st.expander("📋 METAR 原始报文", expanded=False):
            st.code(metar, language=None)


# ============================================================
# 主区域 — 关注航班面板
# ============================================================

def render_flight_card(advice: PickupAdvice) -> None:
    """
    渲染关注航班高亮卡片。

    Args:
        advice: 引擎决策结果
    """
    st.markdown("### ✈️ 关注航班")

    if not advice.flight_number:
        st.info("未指定关注航班。在侧边栏输入航班号可追踪特定航班。")
        return

    # 航班基本信息
    origin = advice.origin or "未知"
    arrival = advice.estimated_arrival or "待确认"

    col1, col2 = st.columns([2, 1])

    with col1:
        st.markdown(f"**航班号:** `{advice.flight_number}`")
        st.markdown(f"**出发地:** {origin}")
        st.markdown(f"**预计到达:** {arrival}")

    with col2:
        # 延误指标
        if advice.delay_minutes > 5:
            st.metric(
                label="延误",
                value=f"+{advice.delay_minutes} min",
                delta=f"+{advice.delay_minutes}",
                delta_color="inverse",
            )
        elif advice.delay_minutes < -5:
            st.metric(
                label="提前",
                value=f"{abs(advice.delay_minutes)} min",
                delta=f"{advice.delay_minutes}",
                delta_color="normal",
            )
        else:
            st.metric(label="状态", value="准时 ✅")

    # 建议出发时间
    if advice.recommended_departure:
        st.markdown("---")
        st.markdown(
            f"🚗 **建议出发时间:** `{advice.recommended_departure}`  "
            f"（含 {advice.buffer_minutes} 分钟天气缓冲 + "
            f"{advice.travel_time_minutes} 分钟车程）"
        )


# ============================================================
# 主区域 — 航班列表面板
# ============================================================

def render_flight_list(
    flights: List[FlightData],
    title: str,
    icon: str,
    expanded: bool = False,
) -> None:
    """
    渲染航班列表（可折叠表格）。

    Args:
        flights:  航班列表
        title:    展示标题
        icon:     图标 emoji
        expanded: 默认是否展开
    """
    if not flights:
        return

    st.markdown(f"### {icon} {title} ({len(flights)} 班)")

    # 构建表格数据
    rows = []
    for f in flights:
        fn = f.flight_number or "?"
        origin = f.origin_code or f.origin or "?"
        # 截断过长的出发地名称
        if origin and len(origin) > 20:
            origin = origin[:18] + ".."
        dep = f.departure_time or "-"
        arr = f.arrival_time or "-"
        status = f.status or "-"
        rows.append({
            "航班号": fn,
            "出发地": origin,
            "出发": dep,
            "到达": arr,
            "状态": status,
        })

    with st.expander(f"{title} — 点击展开", expanded=expanded):
        st.dataframe(
            rows,
            use_container_width=True,
            hide_index=True,
        )


# ============================================================
# 主区域 — 通知文案面板
# ============================================================

def render_notification_panel(advice: PickupAdvice) -> None:
    """
    渲染通知文案面板（可复制的温馨提醒）。

    Args:
        advice: 引擎决策结果
    """
    if not advice.notification_text:
        return

    st.markdown("### 📱 一键发送提醒")
    st.markdown("复制以下文案，发送给需要接机的家人或朋友：")

    st.markdown(
        f'<div class="notification-box">{html_module.escape(advice.notification_text)}</div>',
        unsafe_allow_html=True,
    )

    # 复制按钮（利用 st.code 提供复制功能）
    with st.expander("📋 点击复制文案", expanded=False):
        st.code(advice.notification_text, language=None)


# ============================================================
# 主区域 — 错误处理面板
# ============================================================

def render_error_panel(data: AirportData) -> None:
    """
    根据爬虫返回的状态渲染结构化错误提示。

    Args:
        data: 爬虫返回的 AirportData（含 fetch_status 和 error_messages）
    """
    if data.fetch_status == "success":
        return

    errors = data.error_messages or []

    # 分类错误类型
    has_network_error = any(
        kw in " ".join(errors).lower()
        for kw in ["超时", "timeout", "连接", "connection", "403", "429", "网络"]
    )
    has_parse_error = any(
        kw in " ".join(errors).lower()
        for kw in ["xpath", "解析", "parse", "html"]
    )

    if data.fetch_status == "failed":
        st.error("🚨 **数据获取失败**")
        if has_network_error:
            st.markdown("""
            **可能原因:**
            - FlightAware 暂时拒绝了请求（反爬机制触发）
            - 网络连接不稳定
            - FlightAware 服务器暂时不可用

            **建议操作:**
            1. 等待 1-2 分钟后重试
            2. 检查网络连接是否正常
            3. 如果持续失败，可直接访问 [FlightAware](https://www.flightaware.com) 查看
            """)
        elif has_parse_error:
            st.markdown("""
            **可能原因:**
            - FlightAware 更新了页面结构，导致数据解析规则失效

            **建议操作:**
            1. 请开发者检查 `config.py` 中的 XPath 表达式
            2. 对照最新的 FlightAware 页面 HTML 结构更新规则
            """)
        else:
            st.markdown(f"""
            **错误详情:**
            ```
            {chr(10).join(errors[:3])}
            ```

            **建议操作:** 稍后重试，或直接访问
            [FlightAware](https://www.flightaware.com/live/airport/{data.icao_code})
            """)

    elif data.fetch_status == "partial":
        st.warning("⚠️ **部分数据获取失败**")
        st.markdown(f"""
        以下数据未能成功获取，已展示可获取的部分:

        {chr(10).join(f'- {e}' for e in errors)}

        页面下方展示的是已成功获取的数据，仅供参考。
        """)


# ============================================================
# 标签页 1 — 智能接机面板
# ============================================================

def render_dashboard_tab() -> None:
    """渲染「智能接机面板」标签页的完整内容。"""

    # --- 侧边栏 ---
    airport_code, flight_number, travel_time, query_clicked = render_sidebar()

    # --- 输入校验 ---
    if not airport_code:
        st.info("👈 请在左侧输入机场代码后点击「智能评估」")
        return

    if not airport_code.isalpha() or len(airport_code) not in (3, 4):
        st.error("❌ 机场代码格式不正确。应为 3 位（IATA，如 PIT）或 4 位（ICAO，如 KPIT）字母。")
        return

    # --- 初始化模块 ---
    scraper = get_scraper()
    engine = get_engine()

    # --- 仅在点击按钮时触发爬虫请求 ---
    if "last_airport_code" not in st.session_state:
        st.session_state.last_airport_code = ""

    # 当机场代码变更或点击按钮时，清除缓存并重新抓取
    need_fetch = query_clicked or st.session_state.last_airport_code != airport_code
    if need_fetch:
        if st.session_state.last_airport_code != airport_code:
            cached_get_airport_data.clear()
        st.session_state.last_airport_code = airport_code

    # --- 抓取数据（带 Loading 动画） ---
    if need_fetch or "airport_data" not in st.session_state:
        with st.spinner("🔍 正在前往 FlightAware 深度扫描实时数据，请稍候..."):
            airport_data: AirportData = cached_get_airport_data(airport_code)
            st.session_state["airport_data"] = airport_data
    else:
        airport_data = st.session_state["airport_data"]

    # --- 将爬虫数据存入 session_state，供 AI 客服标签页使用 ---
    st.session_state["airport_data"] = airport_data
    st.session_state["airport_code"] = airport_code
    st.session_state["flight_number"] = flight_number

    # --- 错误处理（优先检查） ---
    render_error_panel(airport_data)

    if airport_data.fetch_status == "failed":
        if airport_data.fetch_timestamp:
            st.caption(f"🕐 抓取时间: {airport_data.fetch_timestamp}")
        return

    # --- 决策引擎处理 ---
    target_flight = None
    if flight_number:
        target_flight = engine.find_target_flight(
            airport_data.en_route, flight_number
        )
        if target_flight is None:
            target_flight = engine.find_target_flight(
                airport_data.arrivals, flight_number
            )

    advice: PickupAdvice = engine.generate_pickup_advice(
        flight=target_flight,
        weather=airport_data.weather,
        travel_time_minutes=travel_time,
        fetch_timestamp=airport_data.fetch_timestamp,
    )

    # --- 渲染天气面板 ---
    render_weather_panel(airport_data.weather, advice)

    # --- 渲染关注航班面板 ---
    render_flight_card(advice)

    # --- 渲染航班列表 ---
    st.markdown("---")

    col_left, col_right = st.columns(2)

    with col_left:
        render_flight_list(
            airport_data.en_route,
            title="在途/计划航班",
            icon="🛫",
            expanded=bool(flight_number),
        )

    with col_right:
        render_flight_list(
            airport_data.arrivals,
            title="已到达航班",
            icon="🛬",
            expanded=False,
        )

    # --- 渲染通知文案 ---
    st.markdown("---")
    render_notification_panel(advice)

    # --- 底部时间戳 ---
    st.markdown("---")
    ts = airport_data.fetch_timestamp or "未知"
    st.caption(
        f"🕐 数据更新时间: {ts}　|　"
        f"XPath 版本: {airport_data.xpath_version}　|　"
        f"状态: {airport_data.fetch_status}"
    )


# ============================================================
# 标签页 2 — 机场智能客服
# ============================================================

def build_flight_context() -> Optional[Dict[str, Any]]:
    """
    从 session_state 中提取当前航班数据，构建 AI 上下文字典。

    Returns:
        航班上下文字典，无数据时返回 None
    """
    airport_data: Optional[AirportData] = st.session_state.get("airport_data")
    if not airport_data or airport_data.fetch_status == "failed":
        return None

    ctx: Dict[str, Any] = {}
    weather = airport_data.weather

    # 机场信息
    ctx["airport_code"] = st.session_state.get("airport_code", "")

    # 天气信息
    if weather.flight_rules:
        ctx["flight_rules"] = weather.flight_rules
    if weather.weather_description:
        ctx["weather_description"] = weather.weather_description
    if weather.temperature:
        ctx["temperature"] = weather.temperature
    if weather.visibility:
        ctx["visibility"] = weather.visibility
    wind = f"{weather.wind_direction or ''} {weather.wind_speed or ''}".strip()
    if wind:
        ctx["wind"] = wind
    if weather.remarks:
        ctx["remarks"] = weather.remarks

    # 关注航班信息
    flight_number = st.session_state.get("flight_number", "")
    if flight_number:
        engine = get_engine()
        target = engine.find_target_flight(airport_data.en_route, flight_number)
        if target is None:
            target = engine.find_target_flight(airport_data.arrivals, flight_number)

        if target:
            ctx["flight_number"] = getattr(target, "flight_number", flight_number)
            origin = getattr(target, "origin", None) or getattr(target, "origin_code", None)
            if origin:
                ctx["origin"] = origin
            if getattr(target, "arrival_time", None):
                ctx["arrival_time"] = target.arrival_time
            if getattr(target, "status", None):
                ctx["status"] = target.status

            # 使用决策引擎计算延误信息并加入上下文
            engine = get_engine()
            advice = engine.generate_pickup_advice(
                flight=target, weather=airport_data.weather
            )
            if advice.delay_minutes != 0:
                ctx["delay_minutes"] = advice.delay_minutes
        else:
            ctx["flight_number"] = flight_number

    return ctx if ctx else None


def render_agent_tab() -> None:
    """渲染「机场智能客服」标签页的完整内容。"""

    agent = get_agent()

    # --- 初始化聊天历史 ---
    if "chat_messages" not in st.session_state:
        st.session_state.chat_messages = []

    # --- 欢迎消息 ---
    if not st.session_state.chat_messages:
        welcome_msg = (
            "您好！我是 **机场大管家** 🧳，您的 AI 接机顾问。\n\n"
            "我可以帮您：\n"
            "- ✈️ 解读当前航班实时状态和天气影响\n"
            "- 🔋 回答充电宝、液体托运等民航规定\n"
            "- 🚗 给出接机时间和路线建议\n"
            "- 📋 解答机场安检、转机等流程问题\n\n"
            "请问有什么可以帮您的？"
        )
        st.session_state.chat_messages.append({
            "role": "assistant",
            "content": welcome_msg,
        })

    # --- 渲染历史消息 ---
    for msg in st.session_state.chat_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    # --- 用户输入 ---
    user_input = st.chat_input("输入您的问题，如：充电宝能带上飞机吗？")

    if user_input:
        # 显示用户消息
        st.session_state.chat_messages.append({
            "role": "user",
            "content": user_input,
        })
        with st.chat_message("user"):
            st.markdown(user_input)

        # 构建航班上下文
        flight_context = build_flight_context()

        # 构建聊天历史（排除最后一条用户消息和欢迎消息）
        chat_history = []
        for msg in st.session_state.chat_messages[:-1]:
            if msg["role"] in ("user", "assistant"):
                chat_history.append(msg)

        # 流式输出 AI 回复
        with st.chat_message("assistant"):
            stream = agent.get_streaming_response(
                user_query=user_input,
                flight_context=flight_context,
                chat_history=chat_history,
            )
            response = st.write_stream(stream)

        # 保存 AI 回复到历史
        st.session_state.chat_messages.append({
            "role": "assistant",
            "content": response,
        })


# ============================================================
# 主流程
# ============================================================

def main() -> None:
    """Streamlit 应用主入口。"""

    # --- 页面标题 ---
    st.markdown(
        "<h1 style='text-align:center; margin-bottom:0;'>✈️ 智能接机「免焦虑」助手</h1>"
        "<p style='text-align:center; color:#666; margin-top:0;'>"
        "实时航班动态 + 天气评估 + AI 机场顾问</p>",
        unsafe_allow_html=True,
    )

    # --- 双标签页 ---
    tab_dashboard, tab_agent = st.tabs([
        "📊 智能接机面板",
        "🤖 机场智能体客服",
    ])

    with tab_dashboard:
        render_dashboard_tab()

    with tab_agent:
        render_agent_tab()


# ============================================================
# 启动
# ============================================================

if __name__ == "__main__":
    main()
