"""
云端 Embedding 客户端

使用阿里云 DashScope 的 OpenAI 兼容接口提供文本向量化能力，
替代本地 HuggingFace/SentenceTransformer 方案，无需安装 PyTorch。

使用方式：
    from app.tools.embeddings import get_cloud_embeddings, embed_query, embed_documents

    embeddings = get_cloud_embeddings()
    vectors = await embed_query("查询文本")
    doc_vectors = await embed_documents(["文档1", "文档2"])
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import List, Optional

from app.core.config import ai_settings, settings

logger = logging.getLogger(__name__)


@lru_cache()
def get_cloud_embeddings():
    """
    获取云端 Embeddings 单例（DashScope OpenAI 兼容模式）

    Returns:
        OpenAIEmbeddings 实例
    """
    from langchain_openai import OpenAIEmbeddings

    embeddings = OpenAIEmbeddings(
        api_key=ai_settings.effective_api_key,
        base_url=ai_settings.effective_base_url,
        model=settings.VECTOR_EMBEDDING_MODEL_NAME,
    )

    logger.info(
        f"云端 Embeddings 初始化完成: "
        f"model={settings.VECTOR_EMBEDDING_MODEL_NAME}, "
        f"base_url={ai_settings.effective_base_url}"
    )
    return embeddings


async def embed_query(text: str) -> List[float]:
    """
    对单条查询文本进行向量化

    Args:
        text: 查询文本

    Returns:
        浮点数向量
    """
    embeddings = get_cloud_embeddings()
    return await embeddings.aembed_query(text)


async def embed_documents(texts: List[str]) -> List[List[float]]:
    """
    对多条文档文本进行批量向量化

    Args:
        texts: 文档文本列表

    Returns:
        向量列表
    """
    embeddings = get_cloud_embeddings()
    return await embeddings.aembed_documents(texts)
