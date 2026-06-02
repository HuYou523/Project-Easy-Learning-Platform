"""
RAG 知识库离线摄入脚本

读取指定本地目录下的 Markdown 技术文档，执行两级语义切片，
调用 DashScope Embedding 向量化，持久化存入 ChromaDB。

使用方式：
    python -m app.utils.knowledge_engine.doc_ingestion \
        --doc-dir /path/to/markdown/docs \
        --collection tech_docs \
        --persist-dir ./chroma_db

切片策略：
    第一级：MarkdownHeaderTextSplitter — 按 H1/H2/H3 标题切分，保证逻辑完整性
    第二级：RecursiveCharacterTextSplitter — 兜底保护，防止单节内容超过 Token 限制

依赖：
    pip install langchain-text-splitters langchain-chroma chromadb
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import List

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


def _load_markdown_files(doc_dir: str) -> List[dict]:
    """
    递归扫描目录，加载所有 .md 文件

    Returns:
        列表，每项包含 path (str) 和 content (str)
    """
    docs: List[dict] = []
    root = Path(doc_dir)

    if not root.is_dir():
        logger.error(f"目录不存在: {doc_dir}")
        return docs

    for md_file in sorted(root.rglob("*.md")):
        try:
            content = md_file.read_text(encoding="utf-8")
            if content.strip():
                docs.append({"path": str(md_file.relative_to(root)), "content": content})
                logger.info(f"已加载: {md_file.relative_to(root)} ({len(content)} 字符)")
        except Exception as e:
            logger.warning(f"跳过无法读取的文件 {md_file}: {e}")

    logger.info(f"共加载 {len(docs)} 个 Markdown 文件")
    return docs


def _split_documents(docs: List[dict]) -> list:
    """
    两级切片：Markdown 标题切分 → 长度兜底切分

    Args:
        docs: _load_markdown_files 的输出

    Returns:
        LangChain Document 列表
    """
    from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

    headers_to_split_on = [
        ("#", "Header 1"),
        ("##", "Header 2"),
        ("###", "Header 3"),
    ]

    markdown_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=headers_to_split_on,
        strip_headers=False,
    )

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100,
        separators=["\n### ", "\n## ", "\n# ", "\n\n", "\n", " "],
    )

    all_chunks: list = []

    for doc in docs:
        md_chunks = markdown_splitter.split_text(doc["content"])

        for chunk in md_chunks:
            chunk.metadata["source_file"] = doc["path"]
            sub_chunks = text_splitter.split_documents([chunk])
            all_chunks.extend(sub_chunks)

    logger.info(f"两级切片完成: {len(docs)} 个文件 → {len(all_chunks)} 个片段")
    return all_chunks


def _get_embeddings():
    """
    获取 DashScope 兼容的 Embedding 实例

    复用 app.tools.embeddings 的配置（api_key / base_url / model），
    确保摄入和查询使用相同的向量空间。
    """
    from app.tools.embeddings import get_cloud_embeddings
    return get_cloud_embeddings()


def ingest_to_chroma(
    doc_dir: str,
    collection_name: str = "tech_docs",
    persist_dir: str = "./chroma_db",
) -> None:
    """
    完整摄入流程：加载 → 切片 → 向量化 → 写入 ChromaDB

    Args:
        doc_dir: Markdown 文档所在目录
        collection_name: ChromaDB 集合名称
        persist_dir: ChromaDB 持久化目录
    """
    from langchain_chroma import Chroma

    docs = _load_markdown_files(doc_dir)
    if not docs:
        logger.error("未找到任何 Markdown 文件，退出")
        return

    chunks = _split_documents(docs)
    if not chunks:
        logger.error("切片结果为空，退出")
        return

    logger.info(f"开始向量化并写入 ChromaDB (collection={collection_name})...")
    logger.info(f"Embedding 模型: {os.getenv('VECTOR_EMBEDDING_MODEL_NAME', 'text-embedding-v3')}")

    embeddings = _get_embeddings()

    vectorstore = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        collection_name=collection_name,
        persist_directory=persist_dir,
    )

    count = vectorstore._collection.count()
    logger.info(
        f"摄入完成: collection={collection_name}, "
        f"总向量数={count}, persist_dir={persist_dir}"
    )


def main():
    parser = argparse.ArgumentParser(
        description="RAG 知识库离线摄入：Markdown → 切片 → DashScope Embedding → ChromaDB"
    )
    parser.add_argument(
        "--doc-dir",
        required=True,
        help="Markdown 技术文档所在目录",
    )
    parser.add_argument(
        "--collection",
        default="tech_docs",
        help="ChromaDB 集合名称 (默认: tech_docs)",
    )
    parser.add_argument(
        "--persist-dir",
        default="./chroma_db",
        help="ChromaDB 持久化目录 (默认: ./chroma_db)",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent.parent.parent
    env_file = project_root / ".env"
    if env_file.is_file():
        from dotenv import load_dotenv
        load_dotenv(env_file)
        logger.info(f"已加载 .env: {env_file}")

    ingest_to_chroma(
        doc_dir=args.doc_dir,
        collection_name=args.collection,
        persist_dir=args.persist_dir,
    )


if __name__ == "__main__":
    main()
