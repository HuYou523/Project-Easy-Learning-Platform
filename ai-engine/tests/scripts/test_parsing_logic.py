"""
A. 静态解析验证

测试范围：
  1. 拓扑排序 - 正常依赖链
  2. 拓扑排序 - 循环依赖（Tarjan SCC 拆解）
  3. PageRank 权重 - 被高度依赖的节点应获得更高分数
  4. 叶子/根节点识别
  5. 真实项目解析（Project 19）
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.utils.knowledge_engine.topological_sort import (
    build_dependency_graph,
    find_sccs,
    get_leaf_nodes,
    get_root_nodes,
    topological_sort,
)
from app.utils.knowledge_engine.scorer import (
    build_nx_graph,
    classify_importance,
    compute_final_scores,
    compute_pagerank,
    normalize_scores,
)
from app.utils.semantic_chunker import SemanticChunker

PROJECT_19_PATH = r"G:\Ai_Project\projectStudyHelper\backend\easy_study_demo\storage\projects\19\source"


class TestTopologicalSort:
    """拓扑排序验证"""

    def test_normal_dependency_order(self, mock_parsed_project):
        """
        正常依赖链排序：被依赖的节点必须排在前面

        依赖结构:
          app_main → RagService → VectorStore → path_tool
          app_main → load_config → path_tool
          app_main → log_info

        期望: path_tool 在 VectorStore 之前，VectorStore 在 RagService 之前
        """
        sorted_ids = topological_sort(mock_parsed_project)

        assert len(sorted_ids) == mock_parsed_project.total_chunks

        pos = {cid: i for i, cid in enumerate(sorted_ids)}

        path_tool_id = "src_path_tool_py#resolve_path#1-15"
        vector_store_id = "src_vector_store_py#VectorStore#1-40"
        rag_service_id = "src_rag_service_py#RagService#1-50"
        app_main_id = "src_app_py#app_main#1-30"

        assert pos[path_tool_id] < pos[vector_store_id], (
            f"path_tool 应在 VectorStore 之前: "
            f"path_tool={pos[path_tool_id]}, VectorStore={pos[vector_store_id]}"
        )
        assert pos[vector_store_id] < pos[rag_service_id], (
            f"VectorStore 应在 RagService 之前: "
            f"VectorStore={pos[vector_store_id]}, RagService={pos[rag_service_id]}"
        )
        assert pos[rag_service_id] < pos[app_main_id], (
            f"RagService 应在 app_main 之前: "
            f"RagService={pos[rag_service_id]}, app_main={pos[app_main_id]}"
        )

    def test_cyclic_dependency_scc(self, mock_cyclic_project):
        """
        循环依赖处理：Tarjan 算法应检测到 A→B→C→A 的 SCC

        期望:
          - A, B, C 形成循环，被 SCC 拆解后仍然全部出现在结果中
          - D 依赖 C，所以 C（在循环 SCC 中）应先于 D 处理
        """
        sorted_ids = topological_sort(mock_cyclic_project)

        assert len(sorted_ids) == 4, f"排序结果应包含 4 个节点，实际 {len(sorted_ids)}"

        pos = {cid: i for i, cid in enumerate(sorted_ids)}

        assert pos["C"] < pos["D"], (
            f"C (被 D 依赖) 应在 D 之前: pos_C={pos['C']}, pos_D={pos['D']}"
        )

        adj = build_dependency_graph(mock_cyclic_project)
        sccs = find_sccs(adj)
        cyclic_sccs = [s for s in sccs if len(s) > 1]

        assert len(cyclic_sccs) >= 1, f"应检测到至少 1 个循环依赖 SCC，实际 {len(cyclic_sccs)}"

        cyclic_nodes = set()
        for scc in cyclic_sccs:
            cyclic_nodes.update(scc)
        assert "A" in cyclic_nodes and "B" in cyclic_nodes and "C" in cyclic_nodes, (
            f"A, B, C 应在循环 SCC 中，实际 SCC: {[list(s) for s in sccs]}"
        )

    def test_all_chunks_present(self, mock_parsed_project):
        """排序结果必须包含所有 chunk_id，无遗漏"""
        sorted_ids = topological_sort(mock_parsed_project)
        expected_ids = {c.chunk_id for c in mock_parsed_project.chunks}
        actual_ids = set(sorted_ids)

        assert actual_ids == expected_ids, (
            f"排序结果缺少: {expected_ids - actual_ids}, 多出: {actual_ids - expected_ids}"
        )

    def test_leaf_and_root_nodes(self, mock_parsed_project):
        """
        叶子节点: 无出边（不依赖任何其他节点）
        根节点: 无入边（没有任何节点依赖它）
        """
        adj = build_dependency_graph(mock_parsed_project)
        leaves = get_leaf_nodes(adj)
        roots = get_root_nodes(adj)

        path_tool_id = "src_path_tool_py#resolve_path#1-15"
        log_info_id = "src_logger_handler_py#log_info#1-10"
        app_main_id = "src_app_py#app_main#1-30"

        assert path_tool_id in leaves, f"path_tool 应为叶子节点，实际叶子: {leaves}"
        assert log_info_id in leaves, f"log_info 应为叶子节点，实际叶子: {leaves}"
        assert app_main_id in roots, f"app_main 应为根节点，实际根: {roots}"

    def test_empty_project_sort(self):
        """空项目拓扑排序应返回空列表"""
        from app.utils.semantic_chunker.models import ParsedProject

        empty = ParsedProject(project_path="/empty", language="python")
        result = topological_sort(empty)
        assert result == []


class TestPageRank:
    """PageRank 权重验证"""

    def test_highly_depended_node_has_higher_pagerank(self, mock_parsed_project):
        """
        path_tool 被 3 个节点依赖（VectorStore, RagService, load_config），
        应获得比孤立函数 log_info 更高的 PageRank
        """
        pr = compute_pagerank(mock_parsed_project)

        path_tool_id = "src_path_tool_py#resolve_path#1-15"
        log_info_id = "src_logger_handler_py#log_info#1-10"
        app_main_id = "src_app_py#app_main#1-30"

        assert pr[path_tool_id] > pr[app_main_id], (
            f"path_tool (被3节点依赖) PageRank 应 > app_main (入口节点): "
            f"path_tool={pr[path_tool_id]:.6f}, app_main={pr[app_main_id]:.6f}"
        )

        assert pr[path_tool_id] > pr[log_info_id], (
            f"path_tool (被3节点依赖) PageRank 应 > log_info (孤立函数): "
            f"path_tool={pr[path_tool_id]:.6f}, log_info={pr[log_info_id]:.6f}"
        )

    def test_pagerank_values_sum_to_one(self, mock_parsed_project):
        """PageRank 值之和应接近 1"""
        pr = compute_pagerank(mock_parsed_project)
        total = sum(pr.values())
        assert abs(total - 1.0) < 0.01, f"PageRank 总和应接近 1.0，实际 {total:.6f}"

    def test_pagerank_all_nodes_present(self, mock_parsed_project):
        """所有 chunk_id 都应有 PageRank 值"""
        pr = compute_pagerank(mock_parsed_project)
        expected_ids = {c.chunk_id for c in mock_parsed_project.chunks}
        assert set(pr.keys()) == expected_ids

    def test_normalize_scores(self):
        """归一化应将分数映射到 [0, 1]"""
        raw = {"a": 0.5, "b": 1.5, "c": 3.0}
        norm = normalize_scores(raw)
        assert norm["a"] == 0.0
        assert norm["c"] == 1.0
        assert 0 < norm["b"] < 1

    def test_normalize_scores_empty(self):
        """空输入归一化应返回空"""
        assert normalize_scores({}) == {}

    def test_normalize_scores_equal(self):
        """所有值相同时归一化应返回 0.5"""
        norm = normalize_scores({"a": 1.0, "b": 1.0})
        assert all(v == 0.5 for v in norm.values())


class TestFinalScores:
    """综合打分验证"""

    def test_no_llm_final_equals_pagerank(self, mock_parsed_project):
        """无 LLM 评分时，final 应等于 pagerank"""
        scores = compute_final_scores(mock_parsed_project, llm_scores=None)
        for cid, s in scores.items():
            assert s["final"] == s["pagerank"], (
                f"无 LLM 时 final 应 == pagerank: {cid} final={s['final']:.6f}"
            )

    def test_with_llm_final_combined(self, mock_parsed_project):
        """有 LLM 评分时，final 应为 pagerank 和 llm_score 的加权和"""
        llm_scores = {
            "src_path_tool_py#resolve_path#1-15": 3,
            "src_app_py#app_main#1-30": 9,
        }
        scores = compute_final_scores(mock_parsed_project, llm_scores=llm_scores)

        for cid, s in scores.items():
            assert 0 <= s["final"] <= 1, f"final 应在 [0,1]: {cid} final={s['final']}"
            assert 0 <= s["pagerank"] <= 1
            assert 0 <= s["llm_score"] <= 1

    def test_classify_importance_levels(self, mock_parsed_project):
        """重要性分级应只包含 critical/important/normal"""
        scores = compute_final_scores(mock_parsed_project, llm_scores=None)
        levels = classify_importance(scores)

        valid_levels = {"critical", "important", "normal"}
        assert set(levels.values()).issubset(valid_levels), (
            f"分级值不合法: {set(levels.values()) - valid_levels}"
        )

        assert len(levels) == mock_parsed_project.total_chunks

    def test_nx_graph_construction(self, mock_parsed_project):
        """NetworkX 图应正确反映节点和边"""
        G = build_nx_graph(mock_parsed_project)
        assert G.number_of_nodes() == mock_parsed_project.total_chunks
        assert G.number_of_edges() == mock_parsed_project.total_edges


@pytest.mark.skipif(
    not Path(PROJECT_19_PATH).exists(),
    reason="Project 19 源码目录不存在",
)
class TestRealProjectParsing:
    """使用真实项目 (Project 19) 进行解析验证"""

    def test_parse_project_19(self):
        """解析 Project 19 并验证基本结构"""
        chunker = SemanticChunker(enable_graph=True, max_workers=1)
        result = chunker.analyze_project(PROJECT_19_PATH)

        assert result.total_chunks > 0, "Project 19 应解析出至少 1 个 Chunk"
        assert len(result.files) > 0, "Project 19 应解析出至少 1 个文件"
        assert result.language == "python" or result.stats.get("by_language", {}), (
            "应有语言统计信息"
        )

        for chunk in result.chunks:
            assert chunk.chunk_id, f"Chunk 应有 chunk_id"
            assert chunk.symbol_name, f"Chunk 应有 symbol_name"
            assert chunk.code_content, f"Chunk 应有 code_content"

    def test_pagerank_on_real_project(self):
        """在真实项目上验证 PageRank：path_tool 应获得正的 PageRank 值"""
        chunker = SemanticChunker(enable_graph=True, max_workers=1)
        result = chunker.analyze_project(PROJECT_19_PATH)

        if result.total_edges == 0:
            pytest.skip("Project 19 无依赖边，跳过 PageRank 测试")

        pr = compute_pagerank(result)

        path_tool_chunks = [
            c for c in result.chunks
            if "path_tool" in c.file_path.lower()
        ]

        if path_tool_chunks:
            path_tool_pr = max(pr.get(c.chunk_id, 0) for c in path_tool_chunks)
            assert path_tool_pr > 0, (
                f"path_tool PageRank 应 > 0，实际 {path_tool_pr:.6f}"
            )

        all_pr_positive = all(v > 0 for v in pr.values())
        assert all_pr_positive, "所有节点的 PageRank 应 > 0"
