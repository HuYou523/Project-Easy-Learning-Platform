"""
LangGraph 核心节点函数 — 真实 LLM 调用版本

本模块定义了文档生成工作流的 5 个节点函数，已接入真实 LLM API：
- planner_node：调用 planner_llm 分析 AST，生成结构化文档大纲
- researcher_node：根据大纲调用工具检索上下文（Self-RAG 自我反思检索增强）
- writer_node：调用 writer_llm 融合代码结构与检索结果生成草稿
- critic_node：调用 critic_llm 进行多维度质量评审
- extraction_node：调用 extractor_llm 将草稿映射为 JavaCallbackPayload

Self-RAG 机制：
- researcher_node 内置 fast_llm 裁判模型，对每条检索结果进行质量评估
- 质量不足时，裁判自动生成新搜索词并在节点内部循环重试（最多 max_retrieval_retry 次）
- 使用 RetrievalEvaluation (Pydantic) 作为裁判的结构化输出格式

LLM 客户端通过 app.core.config.ai_settings 配置，支持 DashScope / DeepSeek 等
OpenAI 兼容接口。每个节点使用独立的模型和温度参数，便于 A/B 测试。
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from app.core.config import ai_settings
from app.core.prompt_manager import get_few_shots, get_prompt
from app.models.java_dto import (
    JavaCallbackPayload,
)
from app.services.agent_v2.state import DocGenerationState
from app.services.agent_v2.tools import query_dependency, search_tech_docs

logger = logging.getLogger(__name__)

# ── Agent 名称常量（用于 LLM 调用日志） ──
_AGENT_PLANNER = "planner"
_AGENT_RESEARCHER = "researcher"
_AGENT_WRITER = "writer"
_AGENT_CRITIC = "critic"
_AGENT_EXTRACTOR = "extractor"
_AGENT_JUDGE = "retrieval_judge"


class RetrievalEvaluation(BaseModel):
    is_sufficient: bool = Field(
        description="检索到的资料是否足够且准确地支撑该技术概念的文档编写？如果是纯代码无解释、或者不相关，请填 False。"
    )
    reason: str = Field(
        description="简述判定资料足够或不足的具体理由。"
    )
    new_query: str = Field(
        default="",
        description="如果 is_sufficient 为 False，请根据失败原因，提供一个全新的、更精准的搜索关键词（例如增加所属框架名、替换底层术语）。"
    )
    distilled_content: str = Field(
        default="",
        description=(
            "【仅在 is_sufficient=True 时填写】将检索资料中的核心机制、API 参数、"
            "关键代码示例提取为高度浓缩的技术摘要。剔除所有无关背景、冗余描述、"
            "推广性内容。限 300 字以内。若 is_sufficient=False 则留空字符串。"
        ),
    )


class BatchRetrievalEvaluation(BaseModel):
    """微批处理检索评估 — 一次 LLM 调用评估多个检索结果"""

    evaluations: List[RetrievalEvaluation] = Field(
        description="与输入顺序一一对应的评估结果列表，每个检索条目对应一个评估结果",
    )


class CriticFeedbackAction(BaseModel):
    """单个未通过模块的具体修改动作 — 保姆级修改指令"""

    section_name: str = Field(
        description="未通过的模块名称，如：'🎯 架构意图与设计范式 (Why)' 或 '💥 边界约束与鲁棒性分析 (What-If)'"
    )
    violation_reason: str = Field(
        description="具体违反了哪条写作红线（如使用了生活类比、存在技术幻觉、偏离了 AST 依赖）。"
    )
    actionable_instruction: str = Field(
        description="具体的修改指令。必须告诉 Writer 怎么改，例如提供正确的术语替换，或指出缺失的特定逻辑节点。"
    )


class CriticEvaluation(BaseModel):
    """Critic 节点结构化输出 — 质量评审结果（宽容版）"""

    is_pass: bool = Field(
        description=(
            "全文是否可通过？只要没有幻觉 + 前两段(Why/What)存在 + 没有生活类比/口水话，就填 True。"
            "注意：排版问题、某段简短、少了 How/What-If 段、没有 Mermaid 图，全部不算错。"
        ),
    )
    overall_comment: str = Field(
        description="对草稿的整体一句话评价（不超过 30 字）。"
    )
    fix_actions: List[CriticFeedbackAction] = Field(
        default=[],
        description=(
            "如果 is_pass 为 False，最多 2 条修改动作，只列最致命的问题。"
            "不要列小毛病——Writer 一次只能有效改 1-2 个。"
        ),
    )


class LLMRateLimitError(Exception):
    """LLM 限流 (429) 或可重试的 API 异常，由 _call_with_backoff 抛出"""
    pass


# ── 全局 LLM 速率控制：限并发 3，防 DashScope 免费层 429 ──
_LLM_SEMAPHORE = asyncio.Semaphore(3)


async def _call_with_backoff(
    llm_instance,
    messages,
    agent_name: str = "unknown",
    max_retries: int = 3,
    base_delay: float = 2.0,
    max_delay: float = 10.0,
):
    """
    带指数退避的 LLM 调用（替代 tenacity @retry 装饰器）

    tenacity @retry 与 safe_invoke_llm 内部的降级逻辑存在致命冲突：
    当 LLM 返回成功结果但内部触发异常时，tenacity 会把成功结果
    包装为 RetryError[AIMessage]，导致整个节点失败。

    本函数使用手写退避循环，与降级逻辑完全解耦：
    - 429/500/502/503 等可重试异常 → 指数退避后重试
    - 403/401 等权限错误 → 立即终止，不重试
    - 成功返回 → 直接返回，不经过 tenacity

    Args:
        llm_instance: ChatOpenAI 实例
        messages: LangChain 消息列表
        agent_name: 节点名称，用于日志
        max_retries: 最大重试次数
        base_delay: 首次重试等待秒数
        max_delay: 最大等待秒数

    Returns:
        LLM 响应对象

    Raises:
        LLMRateLimitError: 重试耗尽后仍失败
    """
    import time as _time

    model_name = getattr(llm_instance, "model_name", "") or str(getattr(llm_instance, "model", "?"))

    for attempt in range(max_retries + 1):
        try:
            async with _LLM_SEMAPHORE:
                response = await llm_instance.ainvoke(messages)

            _log_llm_success(llm_instance, messages, response, agent_name)
            return response

        except Exception as e:
            msg = str(e).lower()
            is_fatal = any(kw in msg for kw in (
                "permissiondenied", "403", "401", "unauthorized", "free tier", "exhausted",
            ))

            if is_fatal:
                logger.error(f"🛑 [{agent_name}] 不可重试的权限错误: {str(e)[:200]}")
                _log_llm_error(llm_instance, messages, agent_name, e)
                raise

            if attempt < max_retries:
                delay = min(base_delay * (2 ** attempt), max_delay)
                logger.warning(
                    f"⚠️ [{agent_name}] LLM 调用触发限流或异常，"
                    f"准备进行第 {attempt + 1} 次重试 (等待 {delay:.1f}s)... "
                    f"错误: {str(e)[:120]}"
                )
                _log_llm_error(llm_instance, messages, agent_name, e)
                await asyncio.sleep(delay)
            else:
                logger.error(
                    f"❌ [{agent_name}] LLM 调用重试 {max_retries} 次后仍失败: {str(e)[:200]}"
                )
                _log_llm_error(llm_instance, messages, agent_name, e)
                raise LLMRateLimitError(
                    f"LLM 调用重试 {max_retries} 次后仍失败: {str(e)[:200]}"
                ) from e


def _log_llm_success(llm_instance, messages, response, agent_name: str):
    """记录 LLM 成功调用日志"""
    try:
        from app.services.agent_v2.agent_logger import get_session_logger
        session_log = get_session_logger()
        if session_log is None:
            return

        input_preview = ""
        for msg in messages:
            if hasattr(msg, "content") and isinstance(msg.content, str):
                input_preview += msg.content[:200] + "\n"

        output_text = ""
        if hasattr(response, "content"):
            output_text = str(response.content)
        elif isinstance(response, str):
            output_text = response

        in_tokens = 0
        out_tokens = 0
        if hasattr(response, "usage_metadata"):
            in_tokens = getattr(response.usage_metadata, "input_tokens", 0) or 0
            out_tokens = getattr(response.usage_metadata, "output_tokens", 0) or 0
        elif hasattr(response, "response_metadata"):
            meta = response.response_metadata
            usage = meta.get("token_usage", meta.get("usage", {}))
            if isinstance(usage, dict):
                in_tokens = usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0
                out_tokens = usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0

        session_log.log_llm_call(
            agent=agent_name,
            model=getattr(llm_instance, "model_name", str(getattr(llm_instance, "model", "?"))),
            input_tokens=in_tokens or 0,
            output_tokens=out_tokens or 0,
            input_preview=input_preview,
            output_preview=output_text,
        )
    except Exception:
        pass


def _log_llm_error(llm_instance, messages, agent_name: str, error: Exception):
    """记录 LLM 调用异常日志"""
    try:
        from app.services.agent_v2.agent_logger import get_session_logger
        session_log = get_session_logger()
        if session_log is None:
            return

        input_preview = ""
        for msg in messages:
            if hasattr(msg, "content") and isinstance(msg.content, str):
                input_preview += msg.content[:200] + "\n"

        session_log.log_llm_call(
            agent=agent_name,
            model=getattr(llm_instance, "model_name", str(getattr(llm_instance, "model", "?"))),
            input_preview=input_preview,
            output_preview="",
            error=f"{type(error).__name__}: {str(error)[:200]}",
        )
    except Exception:
        pass


async def safe_invoke_llm(llm_instance, messages, agent_name: str = "unknown"):
    """
    带自动降级的 LLM 调用包装（已移除 tenacity @retry）

    重试逻辑已迁移至 _call_with_backoff，本函数仅负责：
    1. 调用 _call_with_backoff 执行带退避的 LLM 请求
    2. 当 DashScope 返回 403 免费额度耗尽时，自动降级 qwen-plus → qwen-flash

    修复说明：
    原实现使用 tenacity @retry 装饰器 + 内部 _call 函数的双重重试，
    导致 tenacity 将成功的 AIMessage 误判为异常并包装为 RetryError。
    现在重试逻辑完全由 _call_with_backoff 控制，与降级逻辑解耦。

    Args:
        llm_instance: ChatOpenAI（或 with_structured_output 包装的）实例
        messages: LangChain 消息列表
        agent_name: 节点名称常量，如 _AGENT_PLANNER / _AGENT_WRITER

    Returns:
        LLM 响应（与直接调用 llm_instance.ainvoke 返回值一致）
    """
    try:
        return await _call_with_backoff(llm_instance, messages, agent_name=agent_name)
    except Exception as first_error:
        msg = str(first_error).lower()
        is_quota = any(kw in msg for kw in ("free tier", "exhausted", "permissiondenied", "403"))
        if not is_quota:
            raise

    current_model = getattr(llm_instance, "model_name", "") or getattr(llm_instance, "model", "")
    if "qwen3.6-plus" not in str(current_model) and "qwen-plus" not in str(current_model):
        raise first_error

    logger.warning(
        f"[{agent_name}] {current_model} 免费额度耗尽，自动降级为 qwen-flash 重试..."
    )

    try:
        from copy import deepcopy
        fallback_llm = deepcopy(llm_instance)
        if hasattr(fallback_llm, "model_name"):
            fallback_llm.model_name = "qwen-flash"
        if hasattr(fallback_llm, "model"):
            object.__setattr__(fallback_llm, "model", "qwen-flash")
        if hasattr(fallback_llm, "bound") and hasattr(fallback_llm.bound, "model_name"):
            fallback_llm.bound.model_name = "qwen-flash"
        if hasattr(fallback_llm, "bound") and hasattr(fallback_llm.bound, "model"):
            object.__setattr__(fallback_llm.bound, "model", "qwen-flash")

        return await _call_with_backoff(fallback_llm, messages, agent_name=agent_name)
    except Exception as fallback_error:
        logger.error(f"[{agent_name}] qwen-flash 降级也失败: {fallback_error}")
        raise first_error


def _build_llm(model_attr: str, temp_attr: str, max_tokens_attr: str) -> ChatOpenAI:
    """
    根据 ai_settings 构建 ChatOpenAI 实例

    Args:
        model_attr: ai_settings 中的模型名字段（如 "planner_model"）
        temp_attr: ai_settings 中的温度字段（如 "temperature_planner"）
        max_tokens_attr: ai_settings 中的最大 token 字段（如 "planner_max_tokens"）
    """
    return ChatOpenAI(
        model=getattr(ai_settings, model_attr),
        temperature=getattr(ai_settings, temp_attr),
        max_tokens=getattr(ai_settings, max_tokens_attr),
        api_key=ai_settings.effective_api_key,
        base_url=ai_settings.effective_base_url,
    )


planner_llm = _build_llm("planner_model", "temperature_planner", "planner_max_tokens")
writer_llm = _build_llm("writer_model", "temperature_writer", "writer_max_tokens")
critic_llm = _build_llm("critic_model", "temperature_critic", "critic_max_tokens")
extractor_llm = _build_llm("extractor_model", "temperature_extractor", "extractor_max_tokens")
fast_llm = _build_llm("fast_llm_model", "temperature_fast_llm", "fast_llm_max_tokens")


async def planner_node(state: DocGenerationState) -> Dict[str, Any]:
    """
    Planner 节点：调用 LLM 分析 AST 并生成文档大纲

    使用 planner_llm + YAML 中的 system_prompt + few_shots，
    将 ast_data 传入 LLM，获取结构化的文档计划。

    Fail-Fast：解析失败时直接抛出 ValueError，阻断整个图的执行。
    """
    logger.info("[Node] Planner 正在调用 LLM 解析 AST 并生成大纲...")

    system_prompt = get_prompt("planner")
    few_shots = get_few_shots("planner")

    ast_data = state.get("ast_data", {})

    logger.info(f"[DEBUG] 实际传入 Planner 的 ast_data 内容是: {ast_data}")
    ast_json = json.dumps(ast_data, ensure_ascii=False, indent=2)

    messages = [SystemMessage(content=system_prompt)]
    for shot in few_shots:
        if shot.get("role") == "user":
            messages.append(HumanMessage(content=shot["content"]))
        elif shot.get("role") == "assistant":
            messages.append(SystemMessage(content=shot["content"]))

    messages.append(HumanMessage(content=f"AST 数据如下：\n{ast_json}"))

    response = await safe_invoke_llm(planner_llm, messages, agent_name=_AGENT_PLANNER)
    raw_text = response.content
    logger.info(f"[Node] Planner LLM 返回 ({len(raw_text)} 字符)")

    doc_plan = _parse_json_from_llm(raw_text, fallback_key="doc_plan")

    if not doc_plan:
        raise ValueError(
            f"Planner 节点致命错误：大模型输出格式非法，无法提取 JSON 大纲。原始输出：{raw_text[:500]}"
        )

    if not isinstance(doc_plan, list):
        if isinstance(doc_plan, dict) and "tasks" in doc_plan:
            doc_plan = doc_plan["tasks"]
        elif isinstance(doc_plan, dict) and "plan" in doc_plan:
            doc_plan = doc_plan["plan"]
        else:
            raise ValueError(
                f"Planner 节点致命错误：大模型输出不是 JSON 数组，无法作为文档大纲。原始输出：{raw_text[:500]}"
            )

    logger.info(f"[Node] Planner 解析成功，生成 {len(doc_plan)} 条大纲")
    return {"doc_plan": doc_plan}


BATCH_SIZE = 3
"""微批处理大小：每次 LLM 调用最多评估 3 条检索结果，防止 Lost in the Middle"""

_CONTENT_MAX_CHARS = 1500
"""单条检索内容最大字符数：截断点在 1500 字符，保留足够上下文供裁判评估"""

_TOOL_TIMEOUT_SEC = 15.0
"""单次工具调用最大等待秒数。超时后走串行回退路径。"""


async def _evaluate_retrieval(
    query: str,
    retrieved_content: str,
    original_query: str = "",
) -> RetrievalEvaluation:
    """
    Self-RAG 裁判评估：使用 fast_llm 评估单条检索结果的质量

    裁判模型会根据检索到的内容判断其是否足够支撑文档编写。
    如果质量不足，裁判会生成新的搜索关键词供下一轮重试使用。

    Args:
        query: 本次检索使用的查询关键词
        retrieved_content: 检索返回的原始内容
        original_query: 最初的技术概念关键词（用于上下文补充）

    Returns:
        RetrievalEvaluation: 包含 is_sufficient / reason / new_query 的评估结果
    """
    judge_prompt = get_prompt("retrieval_judge")

    user_content = (
        f"## 原始技术概念\n{original_query or query}\n\n"
        f"## 检索使用的查询词\n{query}\n\n"
        f"## 检索到的资料内容\n{retrieved_content}\n\n"
        f"请评估以上检索资料的质量，并输出 JSON 格式的评估结果。"
    )

    messages = [
        SystemMessage(content=judge_prompt),
        HumanMessage(content=user_content),
    ]

    try:
        structured_llm = fast_llm.with_structured_output(RetrievalEvaluation)
        evaluation = await structured_llm.ainvoke(messages)
        return evaluation
    except Exception as e:
        logger.warning(f"[Self-RAG] 裁判评估异常，默认放行: {e}")
        return RetrievalEvaluation(
            is_sufficient=True,
            reason=f"裁判评估异常，默认放行: {str(e)[:80]}",
            new_query="",
            distilled_content="",
        )


_DISTILL_MAX_CHARS = 300
"""蒸馏内容最大字符数，与 retrieval_judge prompt 中的限制一致"""


def _fallback_distill(content: str, max_chars: int = _DISTILL_MAX_CHARS) -> str:
    """
    确定性截断回退：当 LLM 未产出 distilled_content 时的降级策略。

    策略：取内容前 max_chars 字符，在最后一个完整句子边界处截断，
    确保不会截断在单词/行中间。不消耗任何 LLM 调用。

    Args:
        content: 原始检索内容
        max_chars: 最大保留字符数

    Returns:
        截断后的内容，若输入为空则返回空字符串
    """
    if not content:
        return ""

    if len(content) <= max_chars:
        return content

    # 在 max_chars 范围内寻找最后一个自然断点
    truncated = content[:max_chars]
    # 优先找段落边界（连续两个换行）
    for sep in ("\n\n", "\n", "。", ". ", "；", ";", " "):
        last_pos = truncated.rfind(sep)
        if last_pos > max_chars * 0.5:  # 断点不能太靠前（至少保留 50%）
            return truncated[: last_pos + len(sep)].rstrip() + "\n\n... [已截断]"
    return truncated + "... [已截断]"


async def _evaluate_retrieval_batch(
    batch_items: List[Dict[str, str]],
) -> List[RetrievalEvaluation]:
    """
    微批处理评估：一次 LLM 调用评估多条检索结果。

    将同一轮次的多个检索结果打包为一条消息，由 structured_output
    批量返回评估结果。列表顺序与输入 batch_items 顺序严格一致。

    Args:
        batch_items: 待评估的检索结果列表，每项须包含以下键：
            - "query": 本次检索使用的查询词
            - "content": 检索返回的内容
            - "original_concept": 最初的技术概念关键词

    Returns:
        与 batch_items 等长的评估结果列表，第 i 项对应 batch_items[i] 的评估。
        异常时对应项为默认放行的 RetrievalEvaluation。

    Raises:
        不会抛出异常——异常项会被默认放行，确保整个 Researcher 节点不受影响。
    """
    if not batch_items:
        return []

    judge_prompt = get_prompt("retrieval_judge")

    # ── 构建批处理用户消息 ──
    entry_lines: List[str] = [
        f"你需要对以下 {len(batch_items)} 个检索结果进行质量评估。"
        f"请严格按照编号顺序输出评估结果。\n"
    ]

    for idx, item in enumerate(batch_items, 1):
        query = item.get("query", "")
        original_concept = item.get("original_concept", "") or query
        content = item.get("content", "")

        # 截断至 _CONTENT_MAX_CHARS，保留足够上下文防止裁判失准
        if len(content) > _CONTENT_MAX_CHARS:
            content = content[:_CONTENT_MAX_CHARS] + "\n\n... [截断：超出评估上限]"

        entry_lines.append(
            f"─── 检索结果 {idx}/{len(batch_items)} ───\n"
            f"## 原始技术概念\n{original_concept}\n\n"
            f"## 检索使用的查询词\n{query}\n\n"
            f"## 检索到的资料内容\n{content}\n"
        )

    user_content = "\n".join(entry_lines)

    messages = [
        SystemMessage(content=judge_prompt),
        HumanMessage(content=user_content),
    ]

    try:
        structured_llm = fast_llm.with_structured_output(BatchRetrievalEvaluation)
        result: BatchRetrievalEvaluation = await structured_llm.ainvoke(messages)

        evaluations = list(result.evaluations)

        # ── 验证结果数量匹配，防止 LLM 漏输 ──
        if len(evaluations) != len(batch_items):
            logger.warning(
                f"[Self-RAG] 批量评估数量不匹配: "
                f"expected={len(batch_items)}, got={len(evaluations)}，"
                f"差额部分默认放行"
            )
            # 不足的部分用默认放行补齐
            while len(evaluations) < len(batch_items):
                evaluations.append(RetrievalEvaluation(
                    is_sufficient=True,
                    reason="批量评估结果缺失，默认放行",
                    new_query="",
                    distilled_content="",
                ))
            # 多余的部分截断
            evaluations = evaluations[:len(batch_items)]

        return evaluations

    except Exception as e:
        logger.warning(
            f"[Self-RAG] 批量裁判评估异常，全部默认放行: {type(e).__name__}: {e}"
        )
        return [
            RetrievalEvaluation(
                is_sufficient=True,
                reason=f"批量评估异常，默认放行",
                new_query="",
                distilled_content="",
            )
            for _ in batch_items
        ]


async def researcher_node(state: DocGenerationState) -> Dict[str, Any]:
    """
    Researcher 节点（Self-RAG 增强版）：根据大纲调用工具检索上下文

    在原有检索逻辑基础上，引入 Self-RAG 自我反思检索机制：
    1. 执行初始检索（与原逻辑一致）
    2. 对每条检索结果调用 fast_llm 裁判评估质量
    3. 质量不足时，裁判生成新搜索词，重新检索
    4. 节点内部循环重试，最多 max_retrieval_retry 次

    当 global_context 非空时，会从中提取跨文件依赖信息作为补充上下文。
    global_context 来源的上下文不参与裁判评估（属于项目结构事实，无需二次验证）。
    """
    logger.info("[Node] Researcher (Self-RAG) 根据大纲执行工具调用...")

    doc_plan = state.get("doc_plan", [])
    ast_data = state.get("ast_data", {})
    global_context = state.get("global_context", {})
    contexts: List[Dict[str, Any]] = []

    queried_keywords = set()
    queried_classes = set()

    # ── 全局上下文注入：cross_file_edges 始终注入（大图概览）， ──
    # class_map / file_tree 仅在 Planner 产出极少时注入（避免与工具结果重复）。
    _MIN_PLAN_ITEMS_FOR_GLOBAL_MAP = 3
    """doc_plan 条目数 >= 此阈值时，跳过 class_map/file_tree 注入（工具已覆盖）。"""

    if global_context:
        edges = global_context.get("edges", [])
        class_map = global_context.get("class_map", {})
        file_tree = global_context.get("file_tree", {})

        current_file = state.get("file_path", "")
        cross_file_edges = [
            e for e in edges
            if current_file.replace("\\", "/").replace("/", "_") in e.get("source_id", "")
        ]
        if cross_file_edges:
            dep_summary_lines = []
            for edge in cross_file_edges[:10]:
                edge_type = edge.get("edge_type", "references")
                source = edge.get("source_id", "")
                target = edge.get("target_id", "")
                dep_summary_lines.append(f"  {source} --[{edge_type}]--> {target}")
            contexts.append({
                "source": "global_context",
                "query": f"cross_file_deps:{current_file}",
                "content": "当前文件的跨文件依赖关系：\n" + "\n".join(dep_summary_lines),
            })

        # class_map / file_tree 仅当 Planner 产出少时注入（填补查询空白）
        doc_plan_for_check = state.get("doc_plan", [])
        if len(doc_plan_for_check) < _MIN_PLAN_ITEMS_FOR_GLOBAL_MAP:
            if class_map:
                class_map_lines = [
                    f"  {cls} → {fp}" for cls, fp in list(class_map.items())[:20]
                ]
                contexts.append({
                    "source": "global_context",
                    "query": "class_map",
                    "content": "项目类名 → 文件路径映射：\n" + "\n".join(class_map_lines),
                })

            if file_tree:
                tree_lines = [
                    f"  {fp} ({info.get('language', '?')})"
                    for fp, info in list(file_tree.items())[:15]
                ]
                contexts.append({
                    "source": "global_context",
                    "query": "file_tree",
                    "content": "项目文件结构概览：\n" + "\n".join(tree_lines),
                })

    # ── 并行工具调用（Phase 1）：收集所有 unique 查询目标 ──
    # query_dependency 和 search_tech_docs 是互独立的 I/O 操作，
    # 彼此之间无数据依赖，可以使用 asyncio.to_thread 并行执行。
    #
    # 典型场景：5 个 target + 10 个 key_points = 15 次工具调用
    # 串行：15 × ~50ms = 750ms
    # 并行（4 workers）：~200ms（节省 70%）
    _TOOL_MAX_WORKERS = 4
    """工具调用线程池大小。ThreadPoolExecutor 用于并行执行同步的 @tool 函数。"""

    # 阶段 1a：收集所有 unique target 和 keyword
    targets_to_query: List[str] = []
    keywords_to_query: List[str] = []

    for plan_item in doc_plan:
        target = plan_item.get("target_symbol", "")
        if target and target not in queried_classes:
            targets_to_query.append(target)
            queried_classes.add(target)

        for point in plan_item.get("key_points", []):
            keyword = point.strip()
            if keyword and keyword not in queried_keywords:
                keywords_to_query.append(keyword)
                queried_keywords.add(keyword)

    # 阶段 1b：并行执行所有工具调用
    import concurrent.futures

    tool_results: Dict[str, str] = {}
    """临时结果存储：key = ("dep:<target>" | "doc:<keyword>"), value = tool_output"""

    def _call_dep(target: str) -> tuple:
        return ("dep:" + target, query_dependency(target))

    def _call_doc(keyword: str) -> tuple:
        return ("doc:" + keyword, search_tech_docs(keyword))

    all_calls = [_call_dep(t) for t in targets_to_query] + [_call_doc(k) for k in keywords_to_query]

    if all_calls:
        with concurrent.futures.ThreadPoolExecutor(max_workers=_TOOL_MAX_WORKERS) as pool:
            futures = [pool.submit(fn) for fn in all_calls]
            for future in concurrent.futures.as_completed(futures):
                try:
                    key, result = future.result(timeout=_TOOL_TIMEOUT_SEC)
                    tool_results[key] = result
                except (concurrent.futures.TimeoutError, Exception) as e:
                    logger.warning(f"[Researcher] 工具调用超时/异常: {e}")

    # 阶段 1c：将结果组装为 pending_searches
    pending_searches: List[Dict[str, Any]] = []

    for target in targets_to_query:
        result = tool_results.get("dep:" + target, "")
        if not result:
            result = query_dependency(target)  # 串行回退
        pending_searches.append({
            "source": "query_dependency",
            "query": target,
            "content": result,
            "original_concept": target,
        })

    for keyword in keywords_to_query:
        result = tool_results.get("doc:" + keyword, "")
        if not result:
            result = search_tech_docs(keyword)  # 串行回退
        pending_searches.append({
            "source": "search_tech_docs",
            "query": keyword,
            "content": result,
            "original_concept": keyword,
        })

    if not pending_searches:
        logger.info("[Node] Researcher 未从 doc_plan 中提取到查询目标，执行默认检索")
        tech_doc = search_tech_docs("RestController")
        pending_searches.append({
            "source": "search_tech_docs",
            "query": "RestController",
            "content": tech_doc,
            "original_concept": "RestController",
        })
        class_name = ast_data.get("classes", [{}])[0].get("name", "Unknown")
        dep_info = query_dependency(class_name)
        pending_searches.append({
            "source": "query_dependency",
            "query": class_name,
            "content": dep_info,
            "original_concept": class_name,
        })

    max_retries = ai_settings.max_retrieval_retry

    # ── 微批处理评估（Micro-Batching） ──
    # 将所有待评估项分成 BATCH_SIZE=3 的批次，每批一次 LLM 调用完成评估。
    # 通过轮次（Round）管理重试：同轮次未通过的项统一重新检索，在下一轮批量评估。
    #
    #                Round 1                     Round 2               Round 3
    #    ┌─────────┐        ┌─────────┐        ┌─────────┐
    #    │ item 1  │───┐    │ item 1  │(pass)  │         │
    #    │ item 2  │───┤    │ item 2  │───retry─│ item 2  │───pass───→ accept
    #    │ item 3  │───┤    │ item 3  │(pass)  │         │
    #    │ item 4  │───┤    │ item 4  │───retry─│ item 4  │───pass───→ accept
    #    │ item 5  │───┘    │ item 5  │(pass)  │         │
    #    └─────────┘        └─────────┘        └─────────┘
    #    batch-1 ├ batch-2  batch-1 ├ batch-2  (不足3个，直接批量)
    #        一次LLM调用        一次LLM调用      一次LLM调用
    #
    # 总 LLM 调用数 = 轮次 × ceil(该轮待评估数 / BATCH_SIZE)
    # 典型场景：9项 → round 1: 3次, round 2: 1次(若有1项未通过) = 4次

    unresolved: List[Dict[str, Any]] = list(pending_searches)
    accepted_searches: List[Dict[str, Any]] = []

    for attempt in range(1, max_retries + 1):
        if not unresolved:
            break

        # 将本轮待评估项按 BATCH_SIZE 分批
        batches = [
            unresolved[i : i + BATCH_SIZE]
            for i in range(0, len(unresolved), BATCH_SIZE)
        ]

        logger.info(
            f"[Self-RAG] Round {attempt}/{max_retries}: "
            f"{len(unresolved)} 项待评估, {len(batches)} 个批次"
        )

        # ── 阶段 1：批量评估所有 batch ──
        round_retry_items: List[Dict[str, Any]] = []
        """本轮需要重试的项：[(item, new_query), ...]"""

        for batch_idx, batch in enumerate(batches):
            batch_results = await _evaluate_retrieval_batch(batch)

            # ── 逐项处理批量结果 ──
            for item, evaluation in zip(batch, batch_results):
                if evaluation.is_sufficient:
                    # ── 上下文蒸馏：使用裁判产出的 distilled_content 替代原始内容 ──
                    distilled = (evaluation.distilled_content or "").strip()
                    if distilled:
                        original_len = len(item["content"])
                        item["content"] = distilled
                        item["distilled"] = True
                        logger.info(
                            f"[Self-RAG] 检索通过+蒸馏 | query={item['query']} | "
                            f"attempt={attempt}/{max_retries} | "
                            f"{original_len}字→{len(distilled)}字 | "
                            f"reason={evaluation.reason[:60]}"
                        )
                    else:
                        item["content"] = _fallback_distill(item["content"])
                        item["distilled"] = False
                        logger.info(
                            f"[Self-RAG] 检索通过(无蒸馏，已截断) | query={item['query']} | "
                            f"attempt={attempt}/{max_retries} | reason={evaluation.reason[:60]}"
                        )
                    accepted_searches.append(item)
                else:
                    new_query = evaluation.new_query.strip()
                    if not new_query:
                        new_query = item["query"]

                    logger.info(
                        f"[Self-RAG] 检索不足 | query={item['query']} | "
                        f"attempt={attempt}/{max_retries} | reason={evaluation.reason[:60]} | "
                        f"new_query={new_query}"
                    )

                    if attempt < max_retries:
                        item["_new_query"] = new_query
                        round_retry_items.append(item)
                    else:
                        item["content"] = _fallback_distill(item["content"])
                        logger.warning(
                            f"[Self-RAG] 达到最大重试次数 ({max_retries})，强制接受(已截断) | "
                            f"query={item['query']}"
                        )
                        accepted_searches.append(item)

        # ── 阶段 2：并行重新检索本轮所有未通过项 ──
        if round_retry_items and attempt < max_retries:
            def _retry_call(item: dict) -> dict:
                """单个重试工具调用，返回更新后的 item"""
                new_query = item.pop("_new_query", item["query"])
                new_content: str
                if item["source"] == "search_tech_docs":
                    new_content = search_tech_docs(new_query)
                else:
                    new_content = query_dependency(new_query)
                item["content"] = new_content
                item["query"] = new_query
                return item

            with concurrent.futures.ThreadPoolExecutor(max_workers=_TOOL_MAX_WORKERS) as pool:
                retry_futures = [
                    pool.submit(_retry_call, item)
                    for item in round_retry_items
                ]
                still_unresolved = []
                for future in concurrent.futures.as_completed(retry_futures):
                    try:
                        updated = future.result(timeout=_TOOL_TIMEOUT_SEC)
                        still_unresolved.append(updated)
                    except (concurrent.futures.TimeoutError, Exception) as e:
                        logger.warning(f"[Self-RAG] 重试工具调用超时/异常: {e}")
        else:
            still_unresolved = []

        unresolved = still_unresolved

    # ── 将接受的搜索结果转为上下文 ──
    for item in accepted_searches:
        contexts.append({
            "source": item["source"],
            "query": item["query"],
            "content": item["content"],
        })

    logger.info(
        f"[Node] Researcher (Self-RAG) 检索完成: "
        f"接受 {len(accepted_searches)}/{len(pending_searches)} 项, "
        f"共 {len(contexts)} 条上下文"
    )
    return {"retrieved_contexts": contexts}


async def writer_node(state: DocGenerationState) -> Dict[str, Any]:
    """
    Writer 节点：调用 LLM 融合代码结构与检索结果生成草稿

    使用 writer_llm + YAML 中的 system_prompt + few_shots，
    将 ast_data、doc_plan、retrieved_contexts 和 qa_feedback 组装给 LLM，
    生成面向初学者的 Markdown 解析文档。
    """
    logger.info("[Node] Writer 正在调用 LLM 生成文档草稿...")

    system_prompt = get_prompt("writer")
    few_shots = get_few_shots("writer")

    ast_data = state.get("ast_data", {})
    doc_plan = state.get("doc_plan", [])
    retrieved_contexts = state.get("retrieved_contexts", [])
    qa_feedback = state.get("qa_feedback", "")

    ast_json = json.dumps(ast_data, ensure_ascii=False, indent=2)
    plan_json = json.dumps(doc_plan, ensure_ascii=False, indent=2)

    contexts_text = ""
    for ctx in retrieved_contexts:
        contexts_text += f"#### 来源: {ctx['source']} (查询: {ctx['query']})\n{ctx['content']}\n\n"

    user_content_parts = [
        f"## AST 数据\n```json\n{ast_json}\n```",
        f"## 文档计划\n```json\n{plan_json}\n```",
        f"## 检索到的上下文\n{contexts_text}",
    ]

    if qa_feedback:
        # ── 优先解析结构化 CriticEvaluation JSON ──
        feedback_text = qa_feedback
        try:
            parsed = json.loads(qa_feedback)
            if isinstance(parsed, dict) and "fix_actions" in parsed:
                actions = parsed.get("fix_actions", [])
                if actions:
                    lines = ["## 评审反馈（请逐条落实以下修改动作）\n"]
                    for i, action in enumerate(actions, 1):
                        lines.append(
                            f"### 修改项 {i}: {action.get('section_name', '未指定模块')}\n"
                            f"- **违规原因**: {action.get('violation_reason', '未说明')}\n"
                            f"- **修改指令**: {action.get('actionable_instruction', '未说明')}\n"
                        )
                    overall = parsed.get("overall_comment", "")
                    if overall:
                        lines.append(f"\n**整体点评**: {overall}")
                    feedback_text = "\n".join(lines)
        except (json.JSONDecodeError, Exception):
            feedback_text = qa_feedback  # 降级模式或旧格式，原样使用

        user_content_parts.append(
            f"## 评审反馈（请根据以下意见修改草稿）\n{feedback_text}"
        )

    user_content = "\n\n".join(user_content_parts)

    messages = [SystemMessage(content=system_prompt)]
    for shot in few_shots:
        if shot.get("role") == "user":
            messages.append(HumanMessage(content=shot["content"]))
        elif shot.get("role") == "assistant":
            messages.append(SystemMessage(content=shot["content"]))

    messages.append(HumanMessage(content=user_content))

    response = await safe_invoke_llm(writer_llm, messages, agent_name=_AGENT_WRITER)
    draft = response.content
    logger.info(f"[Node] Writer LLM 返回草稿 ({len(draft)} 字符)")
    return {"draft_content": draft}


async def critic_node(state: DocGenerationState) -> Dict[str, Any]:
    """
    Critic 节点：调用 LLM 进行多维度质量评审（结构化输出版）

    使用 critic_llm + YAML 中的 system_prompt，
    借助 with_structured_output(CriticEvaluation) 强制 LLM 输出结构化评审结果。

    评审结果如实返回，由 route_after_critic 统一决策：
    - is_pass=True  → 清空 qa_feedback，路由至 Extractor
    - is_pass=False → 将 CriticEvaluation JSON 存入 qa_feedback，递增 error_count，路由至 Writer 重写
    """
    logger.info("[Node] Critic 正在调用 LLM 进行质量评审...")

    system_prompt = get_prompt("critic")

    ast_data = state.get("ast_data", {})
    draft_content = state.get("draft_content", "")
    error_count = state.get("error_count", 0)

    # ── 构建 AST 复杂度摘要（替代完整 AST JSON，大幅减 Token） ──
    chunks = ast_data.get("chunks", [])
    method_chunks = [c for c in chunks if c.get("node_type") in ("method", "function", "constructor")]
    chunks_with_calls = [c for c in chunks if len(c.get("calls", []) or []) > 0]
    all_symbols = [c.get("symbol_name", c.get("chunk_id", "?")) for c in chunks[:30]]

    complexity = "low"
    if len(method_chunks) >= 5 and len(chunks_with_calls) >= 3:
        complexity = "high"
    elif len(method_chunks) >= 2 or len(chunks_with_calls) >= 1:
        complexity = "medium"

    ast_summary = (
        f"文件复杂度: {complexity} | 共 {len(chunks)} 个代码块 | "
        f"其中 {len(method_chunks)} 个方法/函数 | "
        f"{len(chunks_with_calls)} 个有外部调用\n"
        f"关键符号: {', '.join(all_symbols[:20])}"
    )

    user_content = (
        f"请评审以下草稿：\n\n"
        f"## 当前是第 {error_count + 1} 次评审（共允许 {ai_settings.max_critic_retry} 次重审）\n\n"
        f"## AST 摘要（用于符号覆盖度核验）\n{ast_summary}\n\n"
        f"## 草稿内容\n{draft_content}"
    )

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_content),
    ]

    try:
        structured_llm = critic_llm.with_structured_output(CriticEvaluation)
        evaluation: CriticEvaluation = await safe_invoke_llm(structured_llm, messages, agent_name=_AGENT_CRITIC)
    except Exception as e:
        logger.warning(f"[Node] Critic 结构化输出失败，降级为自由文本: {e}")
        raw = await safe_invoke_llm(critic_llm, messages, agent_name=_AGENT_CRITIC)
        raw_text = raw.content.strip()
        is_pass = "PASS" in raw_text.upper()
        if is_pass:
            logger.info("[Node] Critic 审核通过（降级模式）")
            return {"qa_feedback": ""}
        logger.info(
            f"[Node] Critic 审核不通过（降级模式），打回重写 "
            f"({error_count + 1}/{ai_settings.max_critic_retry})"
        )
        return {
            "qa_feedback": raw_text,
            "error_count": error_count + 1,
        }

    if evaluation.is_pass:
        logger.info("[Node] Critic 审核通过")
        return {"qa_feedback": ""}

    logger.info(
        f"[Node] Critic 审核不通过，打回重写 "
        f"({error_count + 1}/{ai_settings.max_critic_retry}) | "
        f"fix_actions={len(evaluation.fix_actions)} 条 | "
        f"comment={evaluation.overall_comment}"
    )

    return {
        "qa_feedback": evaluation.model_dump_json(ensure_ascii=False),
        "error_count": error_count + 1,
    }


CHUNK_FIELD_MAP = {
    "methodName": "chunkTitle",
    "method_name": "chunkTitle",
    "name": "chunkTitle",
    "title": "chunkTitle",
    "desc": "explanation",
    "description": "explanation",
    "explain": "explanation",
    "content": "explanation",
    "text": "explanation",
    "beginner_trap": "beginnerTrap",
    "trap": "beginnerTrap",
    "pitfall": "beginnerTrap",
    "is_core_logic": "isCoreLogic",
    "isCore": "isCoreLogic",
    "coreLogic": "isCoreLogic",
    "start_line": "startLine",
    "end_line": "endLine",
    "file_path": "filePath",
}

SUMMARY_FIELD_MAP = {
    "module_name": "moduleName",
    "module": "moduleName",
    "one_line_summary": "oneLineSummary",
    "summary": "oneLineSummary",
    "brief": "oneLineSummary",
    "short_summary": "oneLineSummary",
    "life_analogy": "lifeAnalogy",
    "analogy": "lifeAnalogy",
    "file_path": "filePath",
}

FAQ_FIELD_MAP = {
    "file_path": "filePath",
}


def _repair_json(text: str) -> str:
    """
    修复 LLM 输出的常见 JSON 语法问题

    处理：单引号 → 双引号、尾逗号、注释、True/False → true/false
    """
    import re
    text = text.strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    text = re.sub(r'"\s*,\s*}', '"}', text)
    text = re.sub(r'"\s*,\s*]', '"]', text)
    text = re.sub(r',\s*}', '}', text)
    text = re.sub(r',\s*]', ']', text)
    text = re.sub(r'"\s*:\s*True\b', '": true', text)
    text = re.sub(r'"\s*:\s*False\b', '": false', text)
    text = re.sub(r'"\s*:\s*None\b', '": null', text)
    text = re.sub(r": True\b", ": true", text)
    text = re.sub(r": False\b", ": false", text)
    text = re.sub(r": None\b", ": null", text)
    return text


def _normalize_chunk(raw: dict, file_path: str) -> dict:
    """归一化 chunkList 条目字段名 + 修复行号"""
    mapped = {}
    for key, value in raw.items():
        mapped_key = CHUNK_FIELD_MAP.get(key, key)
        mapped[mapped_key] = value
    if "chunkTitle" not in mapped or not mapped["chunkTitle"]:
        for fallback_key in ("methodName", "name", "title", "target"):
            if fallback_key in raw and raw[fallback_key]:
                mapped["chunkTitle"] = str(raw[fallback_key])
                break
        else:
            mapped["chunkTitle"] = "代码逻辑块"
    if "explanation" not in mapped or not mapped["explanation"]:
        for fallback_key in ("desc", "description", "content", "text"):
            if fallback_key in raw and raw[fallback_key]:
                mapped["explanation"] = str(raw[fallback_key])
                break
        else:
            mapped["explanation"] = "详见源码"
    for line_key in ("startLine", "endLine"):
        val = mapped.get(line_key, 0)
        if not isinstance(val, int) or val < 1:
            mapped[line_key] = 1
    if mapped.get("endLine", 0) < mapped.get("startLine", 1):
        mapped["endLine"] = mapped["startLine"]
    if "filePath" not in mapped or not mapped["filePath"]:
        mapped["filePath"] = file_path
    if "beginnerTrap" not in mapped:
        mapped["beginnerTrap"] = ""
    if "isCoreLogic" not in mapped:
        mapped["isCoreLogic"] = True
    return mapped


def _normalize_summary(raw: dict, file_path: str) -> dict:
    """归一化 summaryList 条目字段名"""
    mapped = {}
    for key, value in raw.items():
        mapped_key = SUMMARY_FIELD_MAP.get(key, key)
        mapped[mapped_key] = value
    if "moduleName" not in mapped or not mapped["moduleName"]:
        mapped["moduleName"] = "未知模块"
    if "oneLineSummary" not in mapped or not mapped["oneLineSummary"]:
        for fallback_key in ("summary", "brief", "short_summary"):
            if fallback_key in raw and raw[fallback_key]:
                mapped["oneLineSummary"] = str(raw[fallback_key])[:60]
                break
        else:
            mapped["oneLineSummary"] = "代码解析模块"
    if "lifeAnalogy" not in mapped or not mapped["lifeAnalogy"]:
        for fallback_key in ("analogy",):
            if fallback_key in raw and raw[fallback_key]:
                mapped["lifeAnalogy"] = str(raw[fallback_key])
                break
        else:
            mapped["lifeAnalogy"] = "就像一本说明书，帮助理解代码的功能"
    if "filePath" not in mapped or not mapped["filePath"]:
        mapped["filePath"] = file_path
    return mapped


def _normalize_faq(raw: dict, file_path: str) -> dict:
    """归一化 faqList 条目字段名"""
    mapped = {}
    for key, value in raw.items():
        mapped_key = FAQ_FIELD_MAP.get(key, key)
        mapped[mapped_key] = value
    if "filePath" not in mapped or not mapped["filePath"]:
        mapped["filePath"] = file_path
    return mapped


TERM_FIELD_MAP = {
    "term_keyword": "termKeyword",
    "keyword": "termKeyword",
}


def _normalize_term(raw: dict) -> dict:
    """归一化 termList 条目字段名"""
    mapped = {}
    for key, value in raw.items():
        mapped_key = TERM_FIELD_MAP.get(key, key)
        mapped[mapped_key] = value
    if "termKeyword" not in mapped or not mapped["termKeyword"]:
        for fallback_key in ("keyword", "term", "name", "word"):
            if fallback_key in raw and raw[fallback_key]:
                mapped["termKeyword"] = str(raw[fallback_key])
                break
    if "definition" not in mapped or not mapped["definition"]:
        for fallback_key in ("desc", "description", "explain", "meaning"):
            if fallback_key in raw and raw[fallback_key]:
                mapped["definition"] = str(raw[fallback_key])[:60]
                break
    return mapped


def _normalize_parsed_data(parsed: dict, file_path: str) -> dict:
    """对 LLM 输出的整个 JSON 进行字段归一化和行号修复"""
    parsed["filePath"] = file_path
    normalized_chunks = []
    for chunk in parsed.get("chunkList", []):
        try:
            normalized_chunks.append(_normalize_chunk(chunk, file_path))
        except Exception as e:
            logger.warning(f"[Node] 归一化 chunk 失败，跳过: {e}")
    if not normalized_chunks:
        normalized_chunks.append({
            "filePath": file_path,
            "chunkTitle": "代码逻辑块",
            "explanation": "详见源码",
            "startLine": 1,
            "endLine": 1,
            "beginnerTrap": "",
            "isCoreLogic": True,
        })
    parsed["chunkList"] = normalized_chunks
    normalized_summaries = []
    for summary in parsed.get("summaryList", []):
        try:
            normalized_summaries.append(_normalize_summary(summary, file_path))
        except Exception as e:
            logger.warning(f"[Node] 归一化 summary 失败，跳过: {e}")
    if not normalized_summaries:
        normalized_summaries.append({
            "filePath": file_path,
            "moduleName": "未知模块",
            "oneLineSummary": "代码解析模块",
            "lifeAnalogy": "就像一本说明书，帮助理解代码的功能",
        })
    parsed["summaryList"] = normalized_summaries
    normalized_faqs = []
    for faq in parsed.get("faqList", []):
        try:
            normalized_faqs.append(_normalize_faq(faq, file_path))
        except Exception as e:
            logger.warning(f"[Node] 归一化 faq 失败，跳过: {e}")
    if not normalized_faqs:
        normalized_faqs.append({
            "filePath": file_path,
            "question": "这段代码是做什么的？",
            "answer": "请参考上方解析内容",
        })
    parsed["faqList"] = normalized_faqs
    normalized_terms = []
    for term in parsed.get("termList", []):
        try:
            normalized_terms.append(_normalize_term(term))
        except Exception as e:
            logger.warning(f"[Node] 归一化 term 失败，跳过: {e}")
    parsed["termList"] = normalized_terms
    if "fileList" not in parsed or not parsed["fileList"]:
        parsed["fileList"] = [{"filePath": file_path, "role": "unknown", "importanceLevel": "中"}]
    if "status" not in parsed:
        parsed["status"] = "success"
    return parsed


async def extraction_node(state: DocGenerationState) -> Dict[str, Any]:
    """
    Extraction 节点：调用 LLM 将 Markdown 草稿映射为 JavaCallbackPayload

    使用 extractor_llm.with_structured_output(JavaCallbackPayload) 强制 LLM
    输出符合 Java 后端契约的 JSON 结构。如果 structured_output 不可用，
    则回退到手动 JSON 解析 + 字段归一化 + Pydantic 校验。

    Fail-Fast：所有解析路径均失败时直接抛出 ValueError，阻断图的执行。
    """
    logger.info("[Node] Extractor 正在调用 LLM 将草稿映射为 Java DTO...")

    draft_content = state.get("draft_content", "")
    file_path = state.get("file_path", "")
    ast_data = state.get("ast_data", {})

    ast_json = json.dumps(ast_data, ensure_ascii=False, indent=2)

    extraction_prompt = (
        "你是一个严格的数据提取专家。你的任务是将 Markdown 格式的代码解析文档，"
        "提取并转换为符合以下 JSON Schema 的结构化数据。\n\n"
        "## 严格要求（必须遵守）\n"
        "1. chunkList 中每个条目必须包含以下字段（字段名必须完全一致）：\n"
        "   - chunkTitle (字符串): 逻辑块标题，不是 methodName\n"
        "   - explanation (字符串): 通俗易懂的解释\n"
        "   - startLine (整数，>=1): 起始行号\n"
        "   - endLine (整数，>=1): 结束行号，必须 >= startLine\n"
        "   - beginnerTrap (字符串): 初学者陷阱提示\n"
        "   - isCoreLogic (布尔值): 是否核心逻辑\n"
        "   - filePath (字符串): 文件路径\n"
        "2. summaryList 中每个条目必须包含：\n"
        "   - moduleName (字符串): 模块名\n"
        "   - oneLineSummary (字符串): 不超过30字的一句话概括\n"
        "   - lifeAnalogy (字符串): 生活类比\n"
        "   - filePath (字符串): 文件路径\n"
        "3. faqList 中每个条目必须包含：\n"
        "   - question (字符串): 问题\n"
        "   - answer (字符串): 解答\n"
        "   - filePath (字符串): 文件路径\n"
        "4. termList 中每个条目必须包含：\n"
        "   - termKeyword (字符串): 代码中出现的框架级专有名词或术语（如 'AOP', 'DI', 'StatefulWidget'）\n"
        "   - definition (字符串): 不超过30个字的极简白话文定义\n"
        "   只提取初学者不熟悉的术语，不要提取通用编程概念（如 '变量', '函数'）\n"
        "5. startLine 和 endLine 必须从 AST 数据中获取真实行号，最小值为 1\n"
        "6. 所有字段都必须填写，不能遗漏，不能为 null\n"
        "7. 布尔值使用 true/false（小写），不要用 True/False\n"
        "8. 输出纯 JSON，不要包含 markdown 代码块标记\n\n"
        f"## AST 数据（提供行号和符号信息）\n```json\n{ast_json}\n```\n\n"
        f"## 文件路径\n{file_path}\n\n"
        f"## 草稿内容\n{draft_content}"
    )

    structured_error = None
    try:
        structured_llm = extractor_llm.with_structured_output(JavaCallbackPayload)
        payload = await safe_invoke_llm(structured_llm, [
                SystemMessage(content=extraction_prompt),
                HumanMessage(content="请将上述草稿提取为结构化 JSON"),
            ], agent_name=_AGENT_EXTRACTOR)

        if isinstance(payload, JavaCallbackPayload):
            payload.filePath = file_path
            for chunk in payload.chunkList:
                if not chunk.filePath:
                    chunk.filePath = file_path
                if chunk.startLine < 1:
                    chunk.startLine = 1
                if chunk.endLine < 1:
                    chunk.endLine = 1
                if chunk.endLine < chunk.startLine:
                    chunk.endLine = chunk.startLine
            for summary in payload.summaryList:
                if not summary.filePath:
                    summary.filePath = file_path
            for faq in payload.faqList:
                if not faq.filePath:
                    faq.filePath = file_path
            result = payload.model_dump()
            logger.info(
                f"[Node] Extractor 结构化输出成功 | "
                f"chunks={len(payload.chunkList)} | "
                f"summaries={len(payload.summaryList)} | "
                f"faqs={len(payload.faqList)} | "
                f"terms={len(payload.termList)}"
            )
            return {"final_payload": result}

    except Exception as e:
        structured_error = str(e)
        logger.warning(f"[Node] with_structured_output 失败，尝试手动解析: {e}")

    try:
        fallback_prompt = (
            extraction_prompt
            + "\n\n请直接输出符合以下格式的 JSON（不要包含 markdown 代码块标记）：\n"
            + json.dumps(
                {
                    "status": "success",
                    "filePath": file_path,
                    "fileList": [{"filePath": file_path, "role": "unknown", "importanceLevel": "中"}],
                    "chunkList": [
                        {
                            "filePath": file_path,
                            "chunkTitle": "逻辑块标题",
                            "explanation": "解释",
                            "startLine": 1,
                            "endLine": 10,
                            "beginnerTrap": "陷阱提示",
                            "isCoreLogic": True,
                        }
                    ],
                    "summaryList": [
                        {"filePath": file_path, "moduleName": "模块名", "oneLineSummary": "一句话概括", "lifeAnalogy": "生活类比"}
                    ],
                    "faqList": [{"filePath": file_path, "question": "问题", "answer": "解答"}],
                    "termList": [{"termKeyword": "术语关键词", "definition": "白话定义"}],
                },
                ensure_ascii=False,
                indent=2,
            )
        )

        response = await safe_invoke_llm(extractor_llm, [
                SystemMessage(content=fallback_prompt),
                HumanMessage(content="请输出 JSON"),
            ], agent_name=_AGENT_EXTRACTOR)
        raw_text = response.content.strip()
        repaired_text = _repair_json(raw_text)

        parsed = json.loads(repaired_text)
        parsed = _normalize_parsed_data(parsed, file_path)

        payload = JavaCallbackPayload.model_validate(parsed)
        result = payload.model_dump()
        logger.info(
            f"[Node] Extractor 手动解析成功 | "
            f"chunks={len(payload.chunkList)} | "
            f"summaries={len(payload.summaryList)} | "
            f"faqs={len(payload.faqList)} | "
            f"terms={len(payload.termList)}"
        )
        return {"final_payload": result}

    except Exception as e2:
        raise ValueError(
            f"Extractor 节点致命错误：无法将 Markdown 转换为合法的 JavaCallbackPayload JSON。"
            f"structured_output 错误: {structured_error}; "
            f"手动解析错误: {type(e2).__name__}: {str(e2)}"
        )


def _parse_json_from_llm(text: str, fallback_key: str = "result") -> Any:
    """
    从 LLM 返回文本中提取 JSON

    支持以下格式：
    1. 纯 JSON 字符串
    2. ```json ... ``` 代码块包裹
    3. 混合文本中嵌入的 JSON 数组或对象
    4. LLM 输出被 max_tokens 截断的残缺 JSON（Best-Effort 修复）
    """
    text = text.strip()

    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    import re

    json_match = re.search(r"\[[\s\S]*\]", text)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

    json_match = re.search(r"\{[\s\S]*\}", text)
    if json_match:
        try:
            return json.loads(json_match.group())
        except json.JSONDecodeError:
            pass

    # ── Best-Effort 修复：LLM 输出被截断的残缺 JSON ──
    repaired = _repair_truncated_json(text)
    if repaired is not None:
        logger.info(f"[JSON解析] 截断修复成功，从 LLM 残片中恢复了 JSON")
        return repaired

    return None


def _repair_truncated_json(text: str) -> Any:
    """
    尝试修复因 LLM max_tokens 限制而被截断的 JSON。

    策略：从文本末尾向开头扫描，关闭所有未闭合的字符串、数组、对象。
    这是 Best-Effort 修复——截断点之后的数据永久丢失，但之前的数据可抢救。

    Args:
        text: 可能被截断的 JSON 文本

    Returns:
        修复后的 Python 对象，或 None（无法修复）
    """
    import re

    # 在文本中定位最后一个有效 JSON 起始位置（{ 或 [）
    # 尝试从截断点向前闭合
    text = text.strip()
    if not text:
        return None

    # 移除末尾不完整的 token（截断点通常在单词/字符串中间）
    # 找到最后一个完整的语法边界
    repair_candidates = []

    # 策略 1：补全缺失的闭合括号
    # 统计开合括号数
    open_braces = text.count("{") - text.count("}")
    open_brackets = text.count("[") - text.count("]")

    if open_braces > 0 or open_brackets > 0:
        # 检查是否在字符串内部被截断（奇数个引号）
        in_string = False
        i = 0
        while i < len(text):
            ch = text[i]
            if ch == '\\':
                i += 2
                continue
            if ch == '"':
                in_string = not in_string
            i += 1

        repaired = text

        # 如果截断在字符串内部，闭合字符串
        if in_string:
            repaired += '"'

        # 在末尾补齐缺失的闭合符号（逆序：先闭后开的符号）
        closing = "]" * open_brackets + "}" * open_braces
        repaired += closing

        # 尝试解析
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            pass

    # 策略 2：查找最后一个完整的 JSON 对象/数组
    # 从末尾向前搜索最后一个 } 或 ]
    last_complete = -1
    for ch_to_find in ("}", "]"):
        pos = text.rfind(ch_to_find)
        if pos > last_complete:
            last_complete = pos

    if last_complete > 0:
        # 取从头到最后一个闭合位置，然后补齐
        prefix = text[: last_complete + 1]
        # 重新计算这个前缀的开合差
        ob = prefix.count("{") - prefix.count("}")
        obr = prefix.count("[") - prefix.count("]")

        if ob >= 0 and obr >= 0:
            repaired = prefix + "]" * obr + "}" * ob
            # 检查字符串状态
            in_str = False
            j = 0
            while j < len(repaired):
                c = repaired[j]
                if c == '\\':
                    j += 2
                    continue
                if c == '"':
                    in_str = not in_str
                j += 1
            if in_str:
                repaired = repaired.rstrip(']}') + '"' + "]" * obr + "}" * ob

            try:
                return json.loads(repaired)
            except json.JSONDecodeError:
                pass

    return None
