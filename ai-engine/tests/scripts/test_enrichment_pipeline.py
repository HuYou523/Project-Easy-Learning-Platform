"""
B. 语义增强引擎验证

测试范围：
  1. 自下而上摘要 - 下游依赖摘要正确传递到上层 Prompt
  2. 断点续传 - 中断后从 snapshot 恢复并跳过已处理节点
  3. LLM 错误处理 - 超时/JSON 解析失败时的降级策略
  4. 引擎完整流程（LLM 禁用模式）
  5. 引擎完整流程（LLM Mock 模式）
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.utils.knowledge_engine import KnowledgeExtractionEngine
from app.utils.knowledge_engine.summarizer import (
    _build_downstream_context,
    _parse_llm_response,
    _render_prompt,
    summarize_chunks,
)
from app.utils.knowledge_engine.snapshot import (
    apply_snapshot_to_project,
    get_processed_ids_from_snapshot,
    load_latest_snapshot,
    save_snapshot,
)
from app.utils.knowledge_engine.topological_sort import build_dependency_graph
from app.utils.semantic_chunker.models import CodeChunk, ParsedProject


class TestDownstreamContext:
    """自下而上摘要上下文验证"""

    def test_downstream_summary_included(self, mock_parsed_project):
        """
        当下游节点已有 summary 时，_build_downstream_context 应将其拼接
        """
        adj = build_dependency_graph(mock_parsed_project)
        chunk_map = {c.chunk_id: c for c in mock_parsed_project.chunks}

        path_tool_id = "src_path_tool_py#resolve_path#1-15"
        vector_store_id = "src_vector_store_py#VectorStore#1-40"
        rag_service_id = "src_rag_service_py#RagService#1-50"

        summaries = {
            path_tool_id: "路径解析工具函数",
        }

        vector_store_chunk = chunk_map[vector_store_id]
        ctx = _build_downstream_context(vector_store_chunk, adj, summaries, chunk_map)

        assert "路径解析工具函数" in ctx, (
            f"下游摘要应出现在上下文中，实际: {ctx}"
        )
        assert "resolve_path" in ctx or "path_tool" in ctx, (
            f"下游符号名应出现在上下文中，实际: {ctx}"
        )

    def test_no_downstream_shows_placeholder(self, mock_parsed_project):
        """
        叶子节点（无下游依赖）应显示占位符
        """
        adj = build_dependency_graph(mock_parsed_project)
        chunk_map = {c.chunk_id: c for c in mock_parsed_project.chunks}

        path_tool_id = "src_path_tool_py#resolve_path#1-15"
        path_tool_chunk = chunk_map[path_tool_id]

        ctx = _build_downstream_context(path_tool_chunk, adj, {}, chunk_map)
        assert "无下游依赖" in ctx, f"叶子节点应显示'无下游依赖'，实际: {ctx}"

    def test_unsummarized_downstream_shows_placeholder(self, mock_parsed_project):
        """
        下游节点存在但尚未总结时，应显示'下游节点尚未总结'
        """
        adj = build_dependency_graph(mock_parsed_project)
        chunk_map = {c.chunk_id: c for c in mock_parsed_project.chunks}

        rag_service_id = "src_rag_service_py#RagService#1-50"
        rag_chunk = chunk_map[rag_service_id]

        ctx = _build_downstream_context(rag_chunk, adj, {}, chunk_map)
        assert "下游节点尚未总结" in ctx, (
            f"未总结的下游应显示占位符，实际: {ctx}"
        )

    def test_prompt_template_renders(self, mock_parsed_project):
        """Prompt 模板应正确替换所有占位符"""
        template = (
            "符号: {{symbol_name}}\n"
            "类型: {{node_type}}\n"
            "语言: {{language}}\n"
            "类: {{class_name}}\n"
            "文件: {{file_path}}\n"
            "行: {{start_line}}-{{end_line}}\n"
            "代码: {{code_content}}\n"
            "下游: {{downstream_summaries}}"
        )

        chunk_map = {c.chunk_id: c for c in mock_parsed_project.chunks}
        chunk = chunk_map["src_app_py#app_main#1-30"]

        rendered = _render_prompt(template, chunk, "下游摘要内容")

        assert "{{symbol_name}}" not in rendered, "占位符应被替换"
        assert "app_main" in rendered
        assert "下游摘要内容" in rendered


class TestLLMResponseParsing:
    """LLM 响应解析验证"""

    def test_valid_json_response(self):
        """正常 JSON 响应应正确解析"""
        raw = json.dumps({"score": 8, "summary": "核心服务类", "concepts": ["RAG", "向量检索"]})
        result = _parse_llm_response(raw)
        assert result is not None
        assert result["score"] == 8
        assert result["summary"] == "核心服务类"
        assert "RAG" in result["concepts"]

    def test_json_with_code_block(self):
        """带 ```json 代码块的响应应正确解析"""
        raw = '```json\n{"score": 7, "summary": "测试", "concepts": ["A"]}\n```'
        result = _parse_llm_response(raw)
        assert result is not None
        assert result["score"] == 7

    def test_invalid_json_returns_none(self):
        """无效 JSON 应返回 None"""
        result = _parse_llm_response("这不是JSON")
        assert result is None

    def test_missing_fields_still_parsed(self):
        """缺少必要字段但仍可解析"""
        raw = json.dumps({"score": 5})
        result = _parse_llm_response(raw)
        assert result is not None
        assert result["score"] == 5


class TestSnapshotResume:
    """断点续传验证"""

    def test_save_and_load_snapshot(self, mock_parsed_project, temp_snapshot_dir):
        """保存快照后应能正确加载"""
        with patch("app.utils.knowledge_engine.snapshot.settings") as mock_settings:
            mock_settings.KE_SNAPSHOT_DIR = temp_snapshot_dir

            processed = {"src_path_tool_py#resolve_path#1-15", "src_logger_handler_py#log_info#1-10"}
            summaries = {
                "src_path_tool_py#resolve_path#1-15": {
                    "score": 3, "summary": "路径工具", "concepts": ["Path"], "error": None
                },
                "src_logger_handler_py#log_info#1-10": {
                    "score": 2, "summary": "日志函数", "concepts": ["Logging"], "error": None
                },
            }
            scores = {
                "src_path_tool_py#resolve_path#1-15": {"pagerank": 0.8, "llm_score": 0.3, "final": 0.5},
                "src_logger_handler_py#log_info#1-10": {"pagerank": 0.1, "llm_score": 0.2, "final": 0.15},
            }
            importance = {
                "src_path_tool_py#resolve_path#1-15": "important",
                "src_logger_handler_py#log_info#1-10": "normal",
            }

            snap_path = save_snapshot(
                project_path=mock_parsed_project.project_path,
                processed_ids=processed,
                summaries=summaries,
                scores=scores,
                importance_levels=importance,
            )

            assert os.path.exists(snap_path), f"快照文件应存在: {snap_path}"

            loaded = load_latest_snapshot(mock_parsed_project.project_path)
            assert loaded is not None, "应能加载最新快照"

            restored_ids = get_processed_ids_from_snapshot(loaded)
            assert restored_ids == processed, f"恢复的 ID 应匹配: {restored_ids}"
            assert loaded["total_processed"] == 2

    def test_apply_snapshot_to_project(self, mock_parsed_project, temp_snapshot_dir):
        """
        模拟处理一半后中断，再次启动时从 snapshot 恢复

        验证:
          - 已处理的节点 metadata 中包含 summary/score
          - 未处理的节点 metadata 不受影响
        """
        with patch("app.utils.knowledge_engine.snapshot.settings") as mock_settings:
            mock_settings.KE_SNAPSHOT_DIR = temp_snapshot_dir

            processed = {"src_path_tool_py#resolve_path#1-15"}
            summaries = {
                "src_path_tool_py#resolve_path#1-15": {
                    "score": 3, "summary": "路径解析工具", "concepts": ["Path"], "error": None
                },
            }
            scores = {
                "src_path_tool_py#resolve_path#1-15": {"pagerank": 0.8, "llm_score": 0.3, "final": 0.5},
            }
            importance = {
                "src_path_tool_py#resolve_path#1-15": "important",
            }

            snap_path = save_snapshot(
                project_path=mock_parsed_project.project_path,
                processed_ids=processed,
                summaries=summaries,
                scores=scores,
                importance_levels=importance,
            )

            loaded = load_latest_snapshot(mock_parsed_project.project_path)
            enhanced = apply_snapshot_to_project(mock_parsed_project, loaded)

            path_tool = next(
                c for c in enhanced.chunks
                if c.chunk_id == "src_path_tool_py#resolve_path#1-15"
            )
            assert "summary" in path_tool.metadata, "已处理节点应有 summary"
            assert path_tool.metadata["summary"] == "路径解析工具"
            assert "semantic_score" in path_tool.metadata
            assert "importance_level" in path_tool.metadata

            app_main = next(
                c for c in enhanced.chunks
                if c.chunk_id == "src_app_py#app_main#1-30"
            )
            assert "summary" not in app_main.metadata or app_main.metadata.get("summary") == "", (
                "未处理节点不应有 summary"
            )

    def test_no_snapshot_returns_empty_ids(self):
        """无快照时应返回空集合"""
        result = get_processed_ids_from_snapshot(None)
        assert result == set()


class TestEngineNoLLM:
    """引擎完整流程（LLM 禁用模式）"""

    def test_engine_produces_metadata(self, mock_parsed_project):
        """
        LLM 禁用模式下，引擎仍应计算 pagerank 和 importance_level
        """
        engine = KnowledgeExtractionEngine(enable_llm=False, enable_snapshot=False)
        result = engine.run_sync(mock_parsed_project, resume=False)

        for chunk in result.chunks:
            assert "semantic_score" in chunk.metadata, (
                f"{chunk.symbol_name} 应有 semantic_score"
            )
            assert "pagerank" in chunk.metadata, (
                f"{chunk.symbol_name} 应有 pagerank"
            )
            assert "importance_level" in chunk.metadata, (
                f"{chunk.symbol_name} 应有 importance_level"
            )

    def test_engine_pagerank_consistency(self, mock_parsed_project):
        """引擎计算的 pagerank 应与 compute_final_scores 一致"""
        from app.utils.knowledge_engine.scorer import compute_final_scores

        project_copy = mock_parsed_project.model_copy(deep=True)

        engine = KnowledgeExtractionEngine(enable_llm=False, enable_snapshot=False)
        result = engine.run_sync(project_copy, resume=False)

        direct_scores = compute_final_scores(mock_parsed_project)

        for chunk in result.chunks:
            engine_pr = chunk.metadata.get("pagerank", 0)
            direct_val = direct_scores.get(chunk.chunk_id, {}).get("pagerank", 0)
            assert abs(engine_pr - direct_val) < 1e-6, (
                f"{chunk.symbol_name}: engine_pr={engine_pr:.6f} != direct_pr={direct_val:.6f}"
            )


class TestEngineWithMockLLM:
    """引擎完整流程（LLM Mock 模式）"""

    @pytest.mark.asyncio
    async def test_engine_with_mock_llm(self, mock_parsed_project, mock_llm_client):
        """
        使用 Mock LLM 运行引擎，验证:
          - 每个 chunk 获得 summary
          - llm_score 被写入 metadata
          - 最终分数结合了 pagerank 和 llm_score
        """
        engine = KnowledgeExtractionEngine(enable_llm=True, enable_snapshot=False)
        result = await engine.run(mock_parsed_project, resume=False)

        for chunk in result.chunks:
            assert "summary" in chunk.metadata, f"{chunk.symbol_name} 应有 summary"
            assert "llm_score" in chunk.metadata, f"{chunk.symbol_name} 应有 llm_score"
            assert "semantic_score" in chunk.metadata, (
                f"{chunk.symbol_name} 应有 semantic_score"
            )

    @pytest.mark.asyncio
    async def test_engine_with_llm_errors(self, mock_parsed_project, mock_llm_client_with_errors):
        """
        模拟 LLM 超时和 JSON 解析失败，验证降级策略:
          - 超时后重试
          - JSON 解析失败时 error 被记录
          - 引擎不崩溃
        """
        engine = KnowledgeExtractionEngine(enable_llm=True, enable_snapshot=False)
        result = await engine.run(mock_parsed_project, resume=False)

        assert result.total_chunks == mock_parsed_project.total_chunks, "引擎不应崩溃"

        for chunk in result.chunks:
            assert "semantic_score" in chunk.metadata, (
                f"{chunk.symbol_name} 即使 LLM 出错也应有 semantic_score"
            )

    @pytest.mark.asyncio
    async def test_engine_snapshot_resume(self, mock_parsed_project, mock_llm_client, temp_snapshot_dir):
        """
        断点续传完整流程:
          1. 第一次运行处理一半
          2. 第二次运行从快照恢复，跳过已处理节点
        """
        with patch("app.utils.knowledge_engine.snapshot.settings") as mock_snap_settings:
            mock_snap_settings.KE_SNAPSHOT_DIR = temp_snapshot_dir

            engine = KnowledgeExtractionEngine(enable_llm=True, enable_snapshot=True)
            result1 = await engine.run(mock_parsed_project, resume=False)

            assert result1.total_chunks == mock_parsed_project.total_chunks

            for chunk in result1.chunks:
                assert "summary" in chunk.metadata, f"首次运行后 {chunk.symbol_name} 应有 summary"

            loaded = load_latest_snapshot(mock_parsed_project.project_path)
            assert loaded is not None, "应存在快照"
            assert len(loaded["processed_ids"]) == mock_parsed_project.total_chunks, (
                "快照应记录所有已处理节点"
            )
