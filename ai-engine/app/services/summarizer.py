"""
轻量级代码摘要生成器（SAG — Summary Augmented Generation）

在 SemanticChunker 切片完成后，对行数 >= 15 的业务级代码块调用小模型生成结构化摘要，
摘要与源码拼接后存入 ChromaDB，提升语义检索的命中精度。

设计原则：
- 异步非阻塞：使用 httpx.AsyncClient，不阻塞事件循环
- 优雅降级：LLM 调用失败/超时直接跳过摘要，原码入库
- 零侵入：调用方只需 await generate_chunk_summary()，失败不影响主流程
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Optional

import httpx

from app.core.config import ai_settings

logger = logging.getLogger(__name__)

# ── 摘要生成阈值 ──
_MIN_CHUNK_LINES_FOR_SUMMARY = 15
"""少于该行数的代码块不生成摘要（过短的方法/字段无摘要价值）"""

_SUMMARY_TIMEOUT_SEC = 10.0
"""单次摘要 API 调用的超时秒数"""

_SUMMARY_MAX_TOKENS = 256
"""摘要模型输出 token 上限，结构化单行不需要太多 token"""


_SUMMARY_SYSTEM_PROMPT = None
"""SAG 摘要 prompt，首次调用时从 YAML 加载"""


def _get_sag_prompt() -> str:
    """从 agent_prompts.yaml 懒加载 SAG 摘要 prompt"""
    global _SUMMARY_SYSTEM_PROMPT
    if _SUMMARY_SYSTEM_PROMPT is None:
        try:
            from app.core.prompt_manager import get_prompt
            _SUMMARY_SYSTEM_PROMPT = get_prompt("sag_summarizer")
        except Exception:
            pass
    if not _SUMMARY_SYSTEM_PROMPT:
        # 兜底默认值（YAML 加载失败时使用）
        _SUMMARY_SYSTEM_PROMPT = (
            "你是一个严格的代码摘要生成器。你的任务是将一段源代码压缩为单行结构化文本。\n\n"
            "格式必须严格遵循以下模板（严禁输出任何多余文字、markdown 代码块或 JSON）：\n"
            "[功能]: {一句话总结} | "
            "[入参]: {核心入参} | "
            "[外部调用]: {类名.方法名}\n\n"
            "约束：\n"
            "1. 功能描述控制在 30 字以内\n"
            "2. 入参只列出关键参数\n"
            "3. 外部调用只列出直接调用的方法"
        )
    return _SUMMARY_SYSTEM_PROMPT


async def generate_chunk_summary(
    code_content: str,
    language: str = "",
    symbol_name: str = "",
    total_lines: int = 0,
    timeout_sec: float = _SUMMARY_TIMEOUT_SEC,
) -> Optional[str]:
    """
    对单块代码生成结构化摘要。

    行数 < _MIN_CHUNK_LINES_FOR_SUMMARY 时跳过（返回 None），
    API 调用异常/超时时跳过（返回 None），确保永不阻塞主流程。

    Args:
        code_content: 代码块的完整源码文本
        language: 编程语言标识（用于日志）
        symbol_name: 符号名（用于日志）
        total_lines: 代码块总行数
        timeout_sec: HTTP 超时秒数

    Returns:
        单行结构化摘要字符串，或 None（跳过摘要）
    """
    # ── 短块跳过 ──
    if total_lines < _MIN_CHUNK_LINES_FOR_SUMMARY:
        return None

    # ── 构建请求 ──
    api_key = ai_settings.effective_api_key
    base_url = ai_settings.effective_base_url
    model = ai_settings.sag_model  # SAG 专用轻量模型配置

    if not api_key or not base_url:
        logger.debug("[SAG] API Key/BaseURL 未配置，跳过摘要")
        return None

    user_prompt = (
        f"请为以下 {language} 代码生成摘要（符号: {symbol_name}）：\n"
        f"```{language}\n{code_content}\n```"
    )

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _get_sag_prompt()},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": _SUMMARY_MAX_TOKENS,
        "temperature": ai_settings.temperature_sag,  # 确定性输出
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    # ── API 调用（带超时） ──
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_sec),
            limits=httpx.Limits(
                max_keepalive_connections=16,
                max_connections=32,
            ),
        ) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                json=payload,
                headers=headers,
            )
        response.raise_for_status()
        data = response.json()
        summary = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )

        if not summary:
            logger.debug(f"[SAG] 空摘要: {symbol_name}")
            return None

        # ── 基础校验：至少包含 [功能] 和 [入参] ──
        if "[功能]" not in summary or "[入参]" not in summary:
            logger.debug(f"[SAG] 格式异常，跳过: {summary[:60]}")
            return None

        logger.info(
            f"[SAG] 摘要完成: {symbol_name} ({language}) | "
            f"行数={total_lines} | 摘要={summary[:80]}..."
        )
        return summary

    except httpx.TimeoutException:
        logger.warning(f"[SAG] 小模型 API 超时(>{timeout_sec}s)，平滑降级，跳过摘要: {symbol_name}")
        return None
    except Exception as e:
        logger.warning(f"[SAG] 小模型 API 失败，平滑降级，跳过摘要: {symbol_name} — {type(e).__name__}: {str(e)[:100]}")
        return None


async def generate_chunk_summaries_batch(
    chunks: list[dict],
    max_concurrency: int = 5,
) -> dict[str, str]:
    """
    批量生成摘要，使用 Semaphore 控制并发量。

    Args:
        chunks: 代码块字典列表，每项须含
                'code_content', 'symbol_name', 'language', 'start_line', 'end_line'
        max_concurrency: 最大并发调用数

    Returns:
        {symbol_name: summary_text} 映射表，生成失败的项不会出现在返回结果中
    """
    sem = asyncio.Semaphore(max_concurrency)

    async def _limited_summary(chunk: dict) -> tuple[str, Optional[str]]:
        symbol = chunk.get("symbol_name", "?")
        total_lines = (chunk.get("end_line", 0) or 0) - (chunk.get("start_line", 0) or 0) + 1
        async with sem:
            summary = await generate_chunk_summary(
                code_content=chunk.get("code_content", ""),
                language=chunk.get("language", ""),
                symbol_name=symbol,
                total_lines=total_lines,
            )
        return symbol, summary

    tasks = [_limited_summary(c) for c in chunks]
    results: dict[str, str] = {}
    for coro in asyncio.as_completed(tasks):
        symbol, summary = await coro
        if summary:
            results[symbol] = summary

    logger.info(f"[SAG] 批量摘要: {len(chunks)} 个请求, {len(results)} 个成功")
    return results
