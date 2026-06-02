"""
全链路测试套件 - 共享 Fixtures

提供：
  1. mock_parsed_project: 包含 5 个文件的模拟 ParsedProject
  2. mock_cyclic_project: 包含循环依赖的 ParsedProject
  3. mock_llm_response: AsyncOpenAI Mock 工厂
  4. temp_chroma_dir: 临时 ChromaDB 目录
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.utils.semantic_chunker.models import (
    ChunkType,
    CodeChunk,
    DependencyEdge,
    EdgeType,
    FileInfo,
    NodeType,
    ParsedProject,
)


PROJECT_19_PATH = r"G:\Ai_Project\projectStudyHelper\backend\easy_study_demo\storage\projects\19\source"


def _make_chunk(
    chunk_id: str,
    symbol_name: str,
    file_path: str,
    code_content: str,
    node_type: NodeType = NodeType.FUNCTION,
    language: str = "python",
    start_line: int = 1,
    end_line: int = 10,
    class_name: Optional[str] = None,
    calls: Optional[List[str]] = None,
    **extra_metadata,
) -> CodeChunk:
    return CodeChunk(
        chunk_id=chunk_id,
        file_path=file_path,
        code_content=code_content,
        symbol_name=symbol_name,
        node_type=node_type,
        start_line=start_line,
        end_line=end_line,
        language=language,
        class_name=class_name,
        calls=calls or [],
        metadata=extra_metadata,
    )


def _build_mock_project() -> ParsedProject:
    """
    构建 5 文件模拟项目

    依赖结构:
      app.py → rag_service → vector_store → path_tool
      app.py → config_handler → path_tool
      app.py → logger_handler

    path_tool 被高度依赖（3 入边），应获得最高 PageRank
    """
    chunks = [
        _make_chunk(
            chunk_id="src_app_py#app_main#1-30",
            symbol_name="app_main",
            file_path="/src/app.py",
            code_content='def app_main():\n    rag = RagService()\n    rag.query("hello")\n    cfg = load_config()\n    log_info("started")',
            node_type=NodeType.FUNCTION,
            start_line=1,
            end_line=30,
            calls=["RagService", "load_config", "log_info"],
        ),
        _make_chunk(
            chunk_id="src_rag_service_py#RagService#1-50",
            symbol_name="RagService",
            file_path="/src/rag/rag_service.py",
            code_content='class RagService:\n    def query(self, text):\n        store = VectorStore()\n        store.search(text)\n        resolve_path("data")',
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=50,
            calls=["VectorStore", "resolve_path"],
        ),
        _make_chunk(
            chunk_id="src_vector_store_py#VectorStore#1-40",
            symbol_name="VectorStore",
            file_path="/src/rag/vector_store.py",
            code_content='class VectorStore:\n    def search(self, query):\n        path = resolve_path("chroma_db")\n        return results',
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=40,
            calls=["resolve_path"],
        ),
        _make_chunk(
            chunk_id="src_config_handler_py#load_config#1-20",
            symbol_name="load_config",
            file_path="/src/utils/config_handler.py",
            code_content='def load_config():\n    base = resolve_path("config")\n    return yaml.safe_load(f.read())',
            node_type=NodeType.FUNCTION,
            start_line=1,
            end_line=20,
            calls=["resolve_path"],
        ),
        _make_chunk(
            chunk_id="src_path_tool_py#resolve_path#1-15",
            symbol_name="resolve_path",
            file_path="/src/utils/path_tool.py",
            code_content='def resolve_path(relative_path):\n    """Resolve path relative to project root."""\n    base_dir = Path(__file__).parent.parent\n    return base_dir / relative_path',
            node_type=NodeType.FUNCTION,
            start_line=1,
            end_line=15,
            calls=[],
        ),
        _make_chunk(
            chunk_id="src_logger_handler_py#log_info#1-10",
            symbol_name="log_info",
            file_path="/src/utils/logger_handler.py",
            code_content='def log_info(msg):\n    logger.info(msg)',
            node_type=NodeType.FUNCTION,
            start_line=1,
            end_line=10,
            calls=[],
        ),
    ]

    edges = [
        DependencyEdge(source_id="src_app_py#app_main#1-30", target_id="src_rag_service_py#RagService#1-50", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="src_app_py#app_main#1-30", target_id="src_config_handler_py#load_config#1-20", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="src_app_py#app_main#1-30", target_id="src_logger_handler_py#log_info#1-10", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="src_rag_service_py#RagService#1-50", target_id="src_vector_store_py#VectorStore#1-40", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="src_rag_service_py#RagService#1-50", target_id="src_path_tool_py#resolve_path#1-15", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="src_vector_store_py#VectorStore#1-40", target_id="src_path_tool_py#resolve_path#1-15", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="src_config_handler_py#load_config#1-20", target_id="src_path_tool_py#resolve_path#1-15", edge_type=EdgeType.CALLS),
    ]

    files = [
        FileInfo(file_path="/src/app.py", language="python", total_lines=30),
        FileInfo(file_path="/src/rag/rag_service.py", language="python", total_lines=50),
        FileInfo(file_path="/src/rag/vector_store.py", language="python", total_lines=40),
        FileInfo(file_path="/src/utils/config_handler.py", language="python", total_lines=20),
        FileInfo(file_path="/src/utils/path_tool.py", language="python", total_lines=15),
        FileInfo(file_path="/src/utils/logger_handler.py", language="python", total_lines=10),
    ]

    return ParsedProject(
        project_path="/test/mock_project",
        language="python",
        chunks=chunks,
        files=files,
        edges=edges,
    )


def _build_cyclic_project() -> ParsedProject:
    """
    构建包含循环依赖的项目

    A → B → C → A (循环)
    D → C (独立入口)
    """
    chunks = [
        _make_chunk(chunk_id="A", symbol_name="ModuleA", file_path="/src/a.py", code_content="class A: pass", node_type=NodeType.CLASS, calls=["B"]),
        _make_chunk(chunk_id="B", symbol_name="ModuleB", file_path="/src/b.py", code_content="class B: pass", node_type=NodeType.CLASS, calls=["C"]),
        _make_chunk(chunk_id="C", symbol_name="ModuleC", file_path="/src/c.py", code_content="class C: pass", node_type=NodeType.CLASS, calls=["A"]),
        _make_chunk(chunk_id="D", symbol_name="ModuleD", file_path="/src/d.py", code_content="def d(): pass", node_type=NodeType.FUNCTION, calls=["C"]),
    ]
    edges = [
        DependencyEdge(source_id="A", target_id="B", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="B", target_id="C", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="C", target_id="A", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="D", target_id="C", edge_type=EdgeType.CALLS),
    ]
    return ParsedProject(project_path="/test/cyclic_project", language="python", chunks=chunks, edges=edges)


def _build_enriched_project() -> ParsedProject:
    """
    构建已增强的 ParsedProject（含 metadata），用于向量存储测试
    """
    project = _build_mock_project()
    for chunk in project.chunks:
        chunk.metadata["processed"] = True
        chunk.metadata["summary"] = f"{chunk.symbol_name} 的功能摘要"
        chunk.metadata["concepts"] = ["测试概念"]
        chunk.metadata["semantic_score"] = 0.75
        chunk.metadata["pagerank"] = 0.5
        chunk.metadata["importance_level"] = "important"
        chunk.metadata["llm_score"] = 7
        chunk.metadata["extra_list"] = ["item1", "item2"]
        chunk.metadata["extra_dict"] = {"key": "value"}
    return project


@pytest.fixture
def mock_parsed_project() -> ParsedProject:
    return _build_mock_project()


@pytest.fixture
def mock_cyclic_project() -> ParsedProject:
    return _build_cyclic_project()


@pytest.fixture
def mock_enriched_project() -> ParsedProject:
    return _build_enriched_project()


@pytest.fixture
def temp_chroma_dir():
    with tempfile.TemporaryDirectory(prefix="test_chroma_") as tmpdir:
        yield tmpdir


@pytest.fixture
def temp_snapshot_dir():
    with tempfile.TemporaryDirectory(prefix="test_snapshot_") as tmpdir:
        yield tmpdir


def _make_llm_mock_response(score: int, summary: str, concepts: List[str]) -> MagicMock:
    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps(
        {"score": score, "summary": summary, "concepts": concepts}, ensure_ascii=False
    )
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


def _make_llm_mock_response_invalid_json() -> MagicMock:
    mock_choice = MagicMock()
    mock_choice.message.content = "这不是有效的JSON格式"
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    return mock_response


def _make_embedding_mock_response(dim: int = 1024) -> MagicMock:
    mock_embedding = MagicMock()
    mock_embedding.embedding = [0.1] * dim
    mock_response = MagicMock()
    mock_response.data = [mock_embedding]
    return mock_response


@pytest.fixture
def mock_llm_client():
    """
    创建 Mock AsyncOpenAI 客户端，模拟 LLM 调用
    """
    with patch("app.utils.knowledge_engine.summarizer.AsyncOpenAI") as mock_cls:
        mock_instance = AsyncMock()

        call_count = 0

        async def _mock_create(**kwargs):
            nonlocal call_count
            call_count += 1
            return _make_llm_mock_response(
                score=7,
                summary=f"自动生成的摘要 #{call_count}",
                concepts=["模拟概念"],
            )

        mock_instance.chat.completions.create = _mock_create
        mock_cls.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def mock_llm_client_with_errors():
    """
    创建 Mock AsyncOpenAI 客户端，模拟超时和错误 JSON
    """
    with patch("app.utils.knowledge_engine.summarizer.AsyncOpenAI") as mock_cls:
        mock_instance = AsyncMock()
        call_count = 0

        async def _mock_create(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise TimeoutError("模拟超时")
            if call_count == 2:
                return _make_llm_mock_response_invalid_json()
            return _make_llm_mock_response(
                score=5, summary="恢复后的摘要", concepts=["恢复概念"]
            )

        mock_instance.chat.completions.create = _mock_create
        mock_cls.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def mock_embedding_client():
    """
    创建 Mock AsyncOpenAI 客户端，模拟 Embedding 调用
    根据输入文本数量返回对应数量的 embedding 向量
    """
    with patch("app.utils.vector_storage.vector_storage_engine.AsyncOpenAI") as mock_cls:
        mock_instance = AsyncMock()

        async def _mock_embedding_create(**kwargs):
            input_texts = kwargs.get("input", [])
            count = len(input_texts) if isinstance(input_texts, list) else 1
            mock_items = []
            for _ in range(count):
                item = MagicMock()
                item.embedding = [0.1] * 1024
                mock_items.append(item)
            mock_response = MagicMock()
            mock_response.data = mock_items
            return mock_response

        mock_instance.embeddings.create = _mock_embedding_create
        mock_cls.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def ephemeral_vector_engine(mock_embedding_client):
    """
    占位 fixture：原 ChromaDB VectorStorageEngine 已弃用。
    后续如需向量存储测试，应使用 OpenAIEmbeddings + DashScope 云端 API。
    """
    pytest.skip("ChromaDB 本地向量存储已弃用，请使用 DashScope 云端 Embedding")
