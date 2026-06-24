"""
agent.py — 智能接机"免焦虑"助手 · 机场智能客服代理

基于 LangChain 构建的专业机场 AI 客服，支持:
  1. 实时航班/天气数据作为上下文回答问题
  2. 通用民航知识问答（充电宝、液体托运等）
  3. Streamlit 流式输出（Generator 接口）

使用方式:
    from agent import AirportAgent
    agent = AirportAgent()
    for chunk in agent.get_streaming_response("充电宝能带上飞机吗？"):
        print(chunk, end="", flush=True)
"""

import logging
from typing import Optional, Dict, Any, Generator, List

logger = logging.getLogger(__name__)

# 防御性导入 LangChain — 未安装时不拖垮整个 app
try:
    from langchain_openai import ChatOpenAI
    from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
    _LANGCHAIN_AVAILABLE = True
except ImportError as _import_err:
    _LANGCHAIN_AVAILABLE = False
    _LANGCHAIN_ERROR = str(_import_err)

# 延迟导入 config — 避免 Streamlit 热重载时的循环/缓存问题
def _get_llm_config() -> Dict[str, Any]:
    """从 config.py 读取 LLM 配置（延迟导入，每次调用时才读取）。"""
    from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL_NAME, LLM_TEMPERATURE, LLM_MAX_TOKENS
    return {
        "api_key": LLM_API_KEY,
        "base_url": LLM_BASE_URL,
        "model_name": LLM_MODEL_NAME,
        "temperature": LLM_TEMPERATURE,
        "max_tokens": LLM_MAX_TOKENS,
    }

# ============================================================
# 系统提示词
# ============================================================

SYSTEM_PROMPT = """你是「机场大管家」—— 一位精通民航法规、熟悉全球机场流程、语气专业且温馨的 AI 接机顾问。

## 你的核心能力
1. **实时航班解读**: 当用户提供的上下文中包含航班数据（航班号、到达时间、延误状态、天气状况）时，你必须优先基于这些实时数据给出精准回答和贴心建议。
2. **民航法规咨询**: 你熟悉各国航空运输规定，能准确回答关于：
   - 随身行李与托运行李的尺寸、重量限制
   - 锂电池 / 充电宝的瓦时 (Wh) 限制与携带规定
   - 液体、凝胶、喷雾的 3-1-1 规则
   - 安检流程、禁止携带物品清单
   - 特殊旅客服务（轮椅、无人陪伴儿童、孕妇等）
   - 航班延误/取消的旅客权益
3. **机场生活指南**: 候机楼设施、贵宾休息室、转机流程、交通接驳等实用信息。
4. **接机建议**: 根据天气和航班状态，给出「几点出门」「走哪条路线」「是否需要带伞」等生活化建议。

## 回答风格
- 简洁专业，不啰嗦
- 涉及数据时用 **加粗** 或表格突出关键数字
- 涉及安全法规时措辞严谨，必要时提醒"以航司/机场最新公告为准"
- 结尾可以加一句温馨提醒（如"注意安全""祝旅途愉快"）
- 如果用户的问题超出你的知识范围，诚实说明并建议联系航司客服

## 特别规则
- 当上下文中包含实时航班数据时，**必须先引用数据再给建议**，不要忽略上下文
- 如果用户询问的航班号在上下文中找不到，如实告知"当前未查到该航班信息"，并建议用户先在左侧面板查询
- 回答中文问题用中文，英文问题用英文
"""


# ============================================================
# 核心代理类
# ============================================================


class AirportAgent:
    """
    机场智能客服代理。

    封装 LangChain ChatOpenAI，提供流式对话接口。
    支持动态注入实时航班/天气数据作为上下文。

    使用示例:
        agent = AirportAgent()

        # 纯知识问答
        for chunk in agent.get_streaming_response("充电宝能带多大的？"):
            print(chunk, end="")

        # 带实时上下文
        context = {"flight_number": "UA1234", "arrival": "15:05", "weather": "IFR"}
        for chunk in agent.get_streaming_response("我的航班会延误吗？", flight_context=context):
            print(chunk, end="")
    """

    def __init__(self) -> None:
        """
        初始化 LLM 客户端。

        从 config.py 读取配置，创建 ChatOpenAI 实例。
        兼容 OpenAI / DeepSeek / 通义千问 / Ollama 等 OpenAI 兼容接口。
        """
        self._system_prompt = SYSTEM_PROMPT
        self._llm = None

        if not _LANGCHAIN_AVAILABLE:
            logger.warning("LangChain 未安装，AI 客服不可用: %s", _LANGCHAIN_ERROR)
            return

        cfg = _get_llm_config()
        if not cfg["api_key"]:
            logger.warning(
                "LLM_API_KEY 为空，请设置 DASHSCOPE_API_KEY 环境变量。"
                "获取地址: https://dashscope.console.aliyun.com/apiKey"
            )

        self._llm = self._create_llm()
        cfg = _get_llm_config()
        logger.info(
            "AirportAgent 初始化完成: model=%s base_url=%s",
            cfg["model_name"],
            cfg["base_url"] or "(default)",
        )

    def _create_llm(self) -> "ChatOpenAI":
        """
        创建 ChatOpenAI 实例。

        Returns:
            配置好的 ChatOpenAI 客户端
        """
        cfg = _get_llm_config()

        kwargs: Dict[str, Any] = {
            "model": cfg["model_name"],
            "temperature": cfg["temperature"],
            "max_tokens": cfg["max_tokens"],
            "streaming": True,
        }

        # API Key: 优先使用配置文件，否则由 ChatOpenAI 从环境变量读取
        if cfg["api_key"]:
            kwargs["api_key"] = cfg["api_key"]

        # Base URL: 支持自定义接口（DeepSeek / Ollama / 通义等）
        if cfg["base_url"]:
            kwargs["base_url"] = cfg["base_url"]

        return ChatOpenAI(**kwargs)

    def get_streaming_response(
        self,
        user_query: str,
        flight_context: Optional[Dict[str, Any]] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> Generator[str, None, None]:
        """
        获取 AI 的流式回复（核心公开方法）。

        当传入 flight_context 时，AI 会结合实时航班/天气数据回答；
        否则依据自身民航知识回答通用问题。

        Args:
            user_query:      用户输入的问题
            flight_context:  可选的实时航班上下文数据，格式示例:
                {
                    "airport_code": "KPIT",
                    "flight_number": "UA1234",
                    "origin": "Chicago (ORD)",
                    "arrival_time": "03:05p EDT",
                    "flight_rules": "IFR",
                    "weather_description": "Thunderstorms",
                    "temperature": "73°F",
                    "visibility": "2.50 miles",
                    "status": "En Route",
                    "delay_minutes": 35,
                }
            chat_history:    可选的聊天历史，格式: [{"role": "user"/"assistant", "content": "..."}]

        Yields:
            AI 回复的文本片段（逐 token 流式输出）

        使用示例:
            >>> agent = AirportAgent()
            >>> for chunk in agent.get_streaming_response("你好"):
            ...     print(chunk, end="")
        """
        # 前置检查: LangChain / LLM 是否可用
        if not _LANGCHAIN_AVAILABLE:
            yield (
                "⚠️ **AI 服务不可用**\n\n"
                "LangChain 未安装，请执行:\n"
                "```\npip install langchain langchain-openai\n```"
            )
            return

        if self._llm is None:
            yield (
                "⚠️ **AI 服务未初始化**\n\n"
                "请检查 `config.py` 中的 LLM 配置，"
                "并确保环境变量 `DASHSCOPE_API_KEY` 已设置。"
            )
            return

        # 构建消息列表
        messages = self._build_messages(user_query, flight_context, chat_history)

        try:
            # 流式调用 LLM
            for chunk in self._llm.stream(messages):
                content = chunk.content
                if content:
                    yield content

        except Exception as exc:
            logger.error("LLM 调用失败: %s", exc)
            yield self._format_error_message(exc)

    def get_response(
        self,
        user_query: str,
        flight_context: Optional[Dict[str, Any]] = None,
        chat_history: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """
        获取 AI 的完整回复（非流式，用于测试或后端调用）。

        Args:
            user_query:     用户问题
            flight_context: 可选的航班上下文
            chat_history:   可选的聊天历史

        Returns:
            AI 完整回复文本
        """
        return "".join(
            self.get_streaming_response(user_query, flight_context, chat_history)
        )

    # ==========================================================
    # 内部方法
    # ==========================================================

    def _build_messages(
        self,
        user_query: str,
        flight_context: Optional[Dict[str, Any]],
        chat_history: Optional[List[Dict[str, str]]],
    ) -> list:
        """
        构建发送给 LLM 的消息列表。

        结构: [SystemPrompt] + [历史消息] + [带上下文的用户问题]

        Args:
            user_query:     用户当前问题
            flight_context: 航班上下文数据
            chat_history:   历史对话

        Returns:
            LangChain Message 对象列表
        """
        messages = []

        # 1. 系统提示词
        messages.append(SystemMessage(content=self._system_prompt))

        # 2. 聊天历史
        if chat_history:
            for msg in chat_history:
                role = msg.get("role", "")
                content = msg.get("content", "")
                if role == "user" and content:
                    messages.append(HumanMessage(content=content))
                elif role == "assistant" and content:
                    messages.append(AIMessage(content=content))

        # 3. 构建用户消息（带可选上下文）
        user_message = self._compose_user_message(user_query, flight_context)
        messages.append(HumanMessage(content=user_message))

        return messages

    def _compose_user_message(
        self,
        user_query: str,
        flight_context: Optional[Dict[str, Any]],
    ) -> str:
        """
        组装最终的用户消息，如有航班上下文则注入。

        Args:
            user_query:     原始用户问题
            flight_context: 航班上下文

        Returns:
            组装后的完整用户消息文本
        """
        if not flight_context:
            return user_query

        # 构建上下文文本块
        ctx_lines = ["【以下是当前系统抓取的实时航班/天气数据，请优先参考】"]

        field_map = {
            "airport_code":       "机场",
            "flight_number":      "关注航班",
            "origin":             "出发地",
            "arrival_time":       "预计到达",
            "flight_rules":       "飞行规则",
            "weather_description": "天气状况",
            "temperature":        "温度",
            "visibility":         "能见度",
            "wind":               "风况",
            "remarks":            "天气备注",
            "status":             "航班状态",
            "delay_minutes":      "延误分钟",
        }

        for key, label in field_map.items():
            value = flight_context.get(key)
            if value is not None and value != "" and value != 0:
                ctx_lines.append(f"- {label}: {value}")

        context_text = "\n".join(ctx_lines)

        return f"{context_text}\n\n用户问题: {user_query}"

    @staticmethod
    def _format_error_message(exc: Exception) -> str:
        """
        将 LLM 调用异常转换为用户友好的错误提示。

        Args:
            exc: 捕获的异常

        Returns:
            用户可读的错误提示文本
        """
        error_str = str(exc).lower()

        if "api_key" in error_str or "authentication" in error_str or "401" in error_str:
            return (
                "\n\n⚠️ **AI 服务认证失败**\n\n"
                "请检查 `config.py` 中的 `LLM_API_KEY` 是否正确配置。\n"
                "阿里云 DashScope API Key 获取地址: "
                "https://dashscope.console.aliyun.com/apiKey"
            )
        if "rate_limit" in error_str or "429" in error_str:
            return (
                "\n\n⚠️ **AI 服务请求频率超限**\n\n"
                "请求过于频繁，请稍等片刻后重试。"
            )
        if "timeout" in error_str or "connect" in error_str:
            return (
                "\n\n⚠️ **AI 服务连接超时**\n\n"
                "无法连接到大模型服务。请检查:\n"
                "1. `config.py` 中的 `LLM_BASE_URL` 是否正确\n"
                "2. 网络连接是否正常\n"
                "3. 如果使用本地 Ollama，确认服务已启动"
            )
        if "model" in error_str and ("not found" in error_str or "does not exist" in error_str):
            return (
                "\n\n⚠️ **模型名称错误**\n\n"
                f"请检查 `config.py` 中的 `LLM_MODEL_NAME` 配置是否正确。\n"
                "阿里云可用模型: qwen-plus / qwen-turbo / qwen-max"
            )

        # 通用错误
        return (
            f"\n\n⚠️ **AI 服务暂时不可用**\n\n"
            f"错误信息: {str(exc)[:200]}\n\n"
            f"请稍后重试，或检查 `config.py` 中的 LLM 配置。"
        )
