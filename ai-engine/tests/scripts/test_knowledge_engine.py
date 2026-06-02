"""
KnowledgeExtractionEngine 测试脚本

测试范围：
  1. 拓扑排序（含循环依赖处理）
  2. PageRank 静态分计算
  3. 多维加权打分
  4. 重要性分级
  5. 快照断点续传
  6. 引擎完整流程（LLM 禁用模式）

运行方式：
    python ai-engine/tests/test_knowledge_engine.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.utils.semantic_chunker.models import (
    CodeChunk,
    DependencyEdge,
    EdgeType,
    NodeType,
    ParsedProject,
)
from app.utils.knowledge_engine import (
    KnowledgeExtractionEngine,
    classify_importance,
    compute_final_scores,
    compute_pagerank,
    topological_sort,
)
from app.utils.knowledge_engine.snapshot import (
    apply_snapshot_to_project,
    get_processed_ids_from_snapshot,
    load_latest_snapshot,
    save_snapshot,
)
from app.utils.knowledge_engine.topological_sort import (
    build_dependency_graph,
    find_sccs,
    get_leaf_nodes,
    get_root_nodes,
)

passed = 0
failed = 0
errors = []


def _assert(condition: bool, msg: str):
    global passed, failed
    if condition:
        passed += 1
        print(f"  [PASS] {msg}")
    else:
        failed += 1
        errors.append((msg, "Assertion failed"))
        print(f"  [FAIL] {msg}")


def _section(title: str):
    print(f"\n{'=' * 70}")
    print(f"  {title}")
    print(f"{'=' * 70}")


def _make_project() -> ParsedProject:
    chunks = [
        CodeChunk(
            chunk_id="A",
            file_path="/src/Main.java",
            code_content="class Main { void run() { service.process(); repo.save(); } }",
            symbol_name="Main",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=10,
            language="java",
            calls=["service.process", "repo.save"],
        ),
        CodeChunk(
            chunk_id="B",
            file_path="/src/Service.java",
            code_content="class Service { void process() { repo.find(); util.format(); } }",
            symbol_name="Service",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=10,
            language="java",
            calls=["repo.find", "util.format"],
        ),
        CodeChunk(
            chunk_id="C",
            file_path="/src/Repo.java",
            code_content="class Repo { void save() {} void find() {} }",
            symbol_name="Repo",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=5,
            language="java",
            calls=[],
        ),
        CodeChunk(
            chunk_id="D",
            file_path="/src/Util.java",
            code_content="class Util { String format() { return s.trim(); } }",
            symbol_name="Util",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=5,
            language="java",
            calls=[],
        ),
    ]
    edges = [
        DependencyEdge(source_id="A", target_id="B", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="A", target_id="C", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="B", target_id="C", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="B", target_id="D", edge_type=EdgeType.CALLS),
    ]
    return ParsedProject(
        project_path="/test/project",
        language="java",
        chunks=chunks,
        edges=edges,
    )


def _make_cyclic_project() -> ParsedProject:
    chunks = [
        CodeChunk(
            chunk_id="X",
            file_path="/src/X.java",
            code_content="class X { void m() { Y.n(); } }",
            symbol_name="X",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=5,
            language="java",
            calls=["Y.n"],
        ),
        CodeChunk(
            chunk_id="Y",
            file_path="/src/Y.java",
            code_content="class Y { void n() { Z.o(); X.m(); } }",
            symbol_name="Y",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=5,
            language="java",
            calls=["Z.o", "X.m"],
        ),
        CodeChunk(
            chunk_id="Z",
            file_path="/src/Z.java",
            code_content="class Z { void o() {} }",
            symbol_name="Z",
            node_type=NodeType.CLASS,
            start_line=1,
            end_line=3,
            language="java",
            calls=[],
        ),
    ]
    edges = [
        DependencyEdge(source_id="X", target_id="Y", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="Y", target_id="Z", edge_type=EdgeType.CALLS),
        DependencyEdge(source_id="Y", target_id="X", edge_type=EdgeType.CALLS),
    ]
    return ParsedProject(
        project_path="/test/cyclic",
        language="java",
        chunks=chunks,
        edges=edges,
    )


def test_topological_sort():
    _section("TEST 1: 拓扑排序")

    project = _make_project()
    sorted_ids = topological_sort(project)

    _assert(len(sorted_ids) == 4, f"排序结果包含 4 个节点: {len(sorted_ids)}")

    pos = {cid: i for i, cid in enumerate(sorted_ids)}
    _assert(pos["C"] < pos["B"], f"Repo(C) 在 Service(B) 之前: pos_C={pos['C']}, pos_B={pos['B']}")
    _assert(pos["D"] < pos["B"], f"Util(D) 在 Service(B) 之前: pos_D={pos['D']}, pos_B={pos['B']}")
    _assert(pos["B"] < pos["A"], f"Service(B) 在 Main(A) 之前: pos_B={pos['B']}, pos_A={pos['A']}")
    _assert(pos["C"] < pos["A"], f"Repo(C) 在 Main(A) 之前: pos_C={pos['C']}, pos_A={pos['A']}")

    adj = build_dependency_graph(project)
    leaves = get_leaf_nodes(adj)
    roots = get_root_nodes(adj)
    _assert("C" in leaves and "D" in leaves, f"叶子节点包含 C, D: {leaves}")
    _assert("A" in roots, f"根节点包含 A: {roots}")

    print(f"\n  排序结果: {sorted_ids}")
    print(f"  叶子节点: {leaves}")
    print(f"  根节点: {roots}")
    print("\n  ✅ 拓扑排序测试通过")


def test_cyclic_sort():
    _section("TEST 2: 循环依赖处理")

    project = _make_cyclic_project()
    sorted_ids = topological_sort(project)

    _assert(len(sorted_ids) == 3, f"排序结果包含 3 个节点: {len(sorted_ids)}")

    pos = {cid: i for i, cid in enumerate(sorted_ids)}
    _assert(pos["Z"] < pos["X"] or pos["Z"] < pos["Y"],
            f"Z (无依赖) 在 X/Y 之前")

    sccs = find_sccs(build_dependency_graph(project))
    cyclic_sccs = [s for s in sccs if len(s) > 1]
    _assert(len(cyclic_sccs) >= 1, f"检测到循环依赖 SCC: {len(cyclic_sccs)}")

    print(f"\n  排序结果: {sorted_ids}")
    print(f"  SCC: {[list(s) for s in sccs]}")
    print("\n  ✅ 循环依赖测试通过")


def test_pagerank():
    _section("TEST 3: PageRank 计算")

    project = _make_project()
    pr = compute_pagerank(project)

    _assert(len(pr) == 4, f"PageRank 包含 4 个节点: {len(pr)}")

    _assert(pr.get("C", 0) > pr.get("A", 0),
            f"Repo(C) 的 PageRank > Main(A): C={pr.get('C', 0):.4f}, A={pr.get('A', 0):.4f}")

    _assert(pr.get("C", 0) >= pr.get("D", 0),
            f"Repo(C) 的 PageRank >= Util(D): C={pr.get('C', 0):.4f}, D={pr.get('D', 0):.4f}")

    print(f"\n  PageRank 值:")
    for cid, val in sorted(pr.items(), key=lambda x: -x[1]):
        print(f"    {cid}: {val:.6f}")
    print("\n  ✅ PageRank 测试通过")


def test_final_scores():
    _section("TEST 4: 多维加权打分")

    project = _make_project()

    scores_no_llm = compute_final_scores(project, llm_scores=None)
    _assert(len(scores_no_llm) == 4, f"纯静态打分包含 4 个节点: {len(scores_no_llm)}")

    for cid, s in scores_no_llm.items():
        _assert(s["final"] == s["pagerank"],
                f"无 LLM 时 final == pagerank: {cid} final={s['final']:.4f}")

    llm_scores = {"A": 8, "B": 6, "C": 3, "D": 2}
    scores_with_llm = compute_final_scores(project, llm_scores=llm_scores)

    for cid, s in scores_with_llm.items():
        _assert(0 <= s["final"] <= 1,
                f"final 在 [0,1] 范围: {cid} final={s['final']:.4f}")

    _assert(scores_with_llm["A"]["llm_score"] > 0,
            f"A 的 llm_score > 0: {scores_with_llm['A']['llm_score']:.4f}")

    print(f"\n  综合打分 (含 LLM):")
    for cid, s in sorted(scores_with_llm.items(), key=lambda x: -x[1]["final"]):
        print(f"    {cid}: final={s['final']:.4f}, pagerank={s['pagerank']:.4f}, llm={s['llm_score']:.4f}")
    print("\n  ✅ 多维打分测试通过")


def test_importance():
    _section("TEST 5: 重要性分级")

    project = _make_project()
    llm_scores = {"A": 9, "B": 7, "C": 4, "D": 2}
    scores = compute_final_scores(project, llm_scores=llm_scores)
    levels = classify_importance(scores)

    _assert(len(levels) == 4, f"分级包含 4 个节点: {len(levels)}")

    level_set = set(levels.values())
    _assert(level_set.issubset({"critical", "important", "normal"}),
            f"分级值合法: {level_set}")

    sorted_by_final = sorted(scores.items(), key=lambda x: x[1]["final"], reverse=True)
    top_node = sorted_by_final[0][0]
    _assert(levels[top_node] in ("critical", "important"),
            f"最高分节点 {top_node} 为 critical/important: {levels[top_node]}")

    print(f"\n  重要性分级:")
    for cid, level in sorted(levels.items()):
        final = scores[cid]["final"]
        print(f"    {cid}: {level} (final={final:.4f})")
    print("\n  ✅ 重要性分级测试通过")


def test_snapshot():
    _section("TEST 6: 快照断点续传")

    project = _make_project()

    processed = {"A", "B"}
    summaries = {
        "A": {"score": 8, "summary": "主入口类", "concepts": ["MVC"], "error": None},
        "B": {"score": 6, "summary": "业务服务", "concepts": ["Service Pattern"], "error": None},
    }
    scores = {
        "A": {"pagerank": 0.1, "llm_score": 0.8, "final": 0.52},
        "B": {"pagerank": 0.2, "llm_score": 0.6, "final": 0.44},
    }
    importance = {"A": "critical", "B": "important"}

    snap_path = save_snapshot(
        project_path=project.project_path,
        processed_ids=processed,
        summaries=summaries,
        scores=scores,
        importance_levels=importance,
    )
    _assert(os.path.exists(snap_path), f"快照文件存在: {snap_path}")

    with open(snap_path, "r", encoding="utf-8") as f:
        snap_data = json.load(f)
    _assert(snap_data["total_processed"] == 2, f"快照记录 2 个已处理: {snap_data['total_processed']}")

    loaded = load_latest_snapshot(project.project_path)
    _assert(loaded is not None, "加载最新快照成功")

    restored_ids = get_processed_ids_from_snapshot(loaded)
    _assert(restored_ids == processed, f"恢复已处理 ID: {restored_ids}")

    enhanced = apply_snapshot_to_project(project, loaded)
    chunk_a = next(c for c in enhanced.chunks if c.chunk_id == "A")
    _assert("summary" in chunk_a.metadata, f"A 的 metadata 包含 summary")
    _assert(chunk_a.metadata.get("summary") == "主入口类", f"A 的 summary 正确")
    _assert("semantic_score" in chunk_a.metadata, f"A 的 metadata 包含 semantic_score")
    _assert("importance_level" in chunk_a.metadata, f"A 的 metadata 包含 importance_level")

    os.unlink(snap_path)
    snap_dir = os.path.dirname(snap_path)
    if os.path.isdir(snap_dir) and not os.listdir(snap_dir):
        os.rmdir(snap_dir)

    print(f"\n  ✅ 快照断点续传测试通过")


def test_engine_no_llm():
    _section("TEST 7: 引擎完整流程 (LLM 禁用)")

    project = _make_project()

    engine = KnowledgeExtractionEngine(enable_llm=False, enable_snapshot=False)
    result = engine.run_sync(project, resume=False)

    _assert(result.total_chunks == 4, f"返回 4 个 Chunks")

    for chunk in result.chunks:
        _assert("semantic_score" in chunk.metadata,
                f"{chunk.symbol_name} metadata 包含 semantic_score")
        _assert("pagerank" in chunk.metadata,
                f"{chunk.symbol_name} metadata 包含 pagerank")
        _assert("importance_level" in chunk.metadata,
                f"{chunk.symbol_name} metadata 包含 importance_level")

    chunk_c = next(c for c in result.chunks if c.chunk_id == "C")
    chunk_a = next(c for c in result.chunks if c.chunk_id == "A")
    _assert(chunk_c.metadata["pagerank"] >= chunk_a.metadata["pagerank"],
            f"Repo(C) pagerank >= Main(A): C={chunk_c.metadata['pagerank']:.4f}, A={chunk_a.metadata['pagerank']:.4f}")

    print(f"\n  增强结果:")
    for chunk in result.chunks:
        m = chunk.metadata
        print(f"    {chunk.symbol_name}: "
              f"score={m.get('semantic_score', 0):.4f}, "
              f"pagerank={m.get('pagerank', 0):.4f}, "
              f"level={m.get('importance_level', 'N/A')}")
    print("\n  ✅ 引擎完整流程测试通过")


def test_empty_project():
    _section("TEST 8: 空项目处理")

    empty = ParsedProject(project_path="/empty", language="java")
    engine = KnowledgeExtractionEngine(enable_llm=False, enable_snapshot=False)
    result = engine.run_sync(empty, resume=False)

    _assert(result.total_chunks == 0, "空项目返回 0 个 Chunks")

    print("\n  ✅ 空项目测试通过")


if __name__ == "__main__":
    print("=" * 70)
    print("  KnowledgeExtractionEngine 测试套件")
    print("=" * 70)

    test_topological_sort()
    test_cyclic_sort()
    test_pagerank()
    test_final_scores()
    test_importance()
    test_snapshot()
    test_engine_no_llm()
    test_empty_project()

    total = passed + failed
    print(f"\n{'=' * 70}")
    print(f"  测试结果: {passed}/{total} 通过, {failed} 失败")
    print(f"{'=' * 70}")

    if errors:
        print("\n失败详情:")
        for name, err in errors:
            print(f"  - {name}: {err[:200]}")

    sys.exit(0 if failed == 0 else 1)
