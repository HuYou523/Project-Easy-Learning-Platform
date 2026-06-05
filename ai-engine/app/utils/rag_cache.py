"""
Redis 语义缓存工具 — 为 Researcher RAG 检索提供去重缓存。

高频宏观技术概念（如 [Concept] JWT 原理）在多文件并发分析时，
会被 Researcher 反复检索。通过 Redis 缓存已通过的检索结果，
大幅减少重复的 ChromaDB 查询和 LLM 裁判调用。

使用方式：
    from app.utils.rag_cache import cache_get, cache_set

    cached = await cache_get(key_point)
    if cached:
        return cached
    # ... 执行检索 + 裁判评估 ...
    await cache_set(key_point, distilled_content)
"""

from __future__ import annotations

import hashlib
import logging
from typing import Optional

logger = logging.getLogger(__name__)

_RAG_CACHE_PREFIX = "rag_cache:"
_RAG_CACHE_TTL = 604800  # 7 天
_RAG_CACHE_DB = 1  # 与业务缓存（SSE Token）隔离


def _cache_key(key_point: str) -> str:
    """生成 RAG 语义缓存键"""
    raw = f"RAG_DOC:{key_point}"
    md5 = hashlib.md5(raw.encode("utf-8")).hexdigest()
    return f"{_RAG_CACHE_PREFIX}{md5}"


async def cache_get(key_point: str) -> Optional[str]:
    """从 Redis 读取缓存的检索摘要。

    Args:
        key_point: Planner 传入的 key_point 字符串

    Returns:
        缓存的 distilled_content，未命中返回 None
    """
    import redis.asyncio as redis

    try:
        from app.core.config import settings

        r = redis.from_url(
            f"redis://:{settings.REDIS_PASSWORD}@{settings.REDIS_HOST}:{settings.REDIS_PORT}/{_RAG_CACHE_DB}",
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        await r.ping()
        key = _cache_key(key_point)
        value = await r.get(key)
        await r.aclose()
        if value is not None:
            logger.info(f"[RagCache] 命中: key_point='{key_point[:60]}' ({len(value)} 字符)")
            return str(value)
        return None
    except Exception as e:
        logger.debug(f"[RagCache] 读取异常（降级为无缓存）: {e}")
        return None


async def cache_set(
    key_point: str,
    distilled_content: str,
    ttl: int = _RAG_CACHE_TTL,
) -> bool:
    """将评估通过的检索摘要写入 Redis。

    Args:
        key_point: Planner 传入的 key_point 字符串
        distilled_content: retrieval_judge 判定的蒸馏内容
        ttl: 过期秒数，默认 7 天

    Returns:
        True 写入成功 / False 写入失败（降级）
    """
    import redis.asyncio as redis

    try:
        from app.core.config import settings

        r = redis.from_url(
            f"redis://:{settings.REDIS_PASSWORD}@{settings.REDIS_HOST}:{settings.REDIS_PORT}/{_RAG_CACHE_DB}",
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        await r.ping()
        key = _cache_key(key_point)
        await r.setex(key, ttl, distilled_content)
        await r.aclose()
        logger.info(
            f"[RagCache] 写入: key_point='{key_point[:60]}' "
            f"({len(distilled_content)} 字符, TTL={ttl}s)"
        )
        return True
    except Exception as e:
        logger.debug(f"[RagCache] 写入异常（降级）: {e}")
        return False
