"""
LangGraph 状态机组装 — 文档生成工作流

本模块将 5 个 Dry Run 节点组装为完整的 StateGraph 有向图，
并配置 Critic 节点后的条件路由，实现 Writer↔Critic 重试容错机制。

图结构：
    planner → researcher → writer → critic ─┬─ extract ─→ extractor → END
                                             └─ rewrite ─→ writer (循环)

路由规则（route_after_critic）— Best Effort 策略：
- qa_feedback 为空或含 PASS → extract（审核通过，进入提取阶段）
- qa_feedback 非空且 error_count < max_retry → rewrite（打回 Writer 重写）
- qa_feedback 非空且 error_count >= max_retry → extract（强制放行，尽力输出）
"""

from __future__ import annotations

import copy
import json
import logging
import os
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Set

from langgraph.graph import END, StateGraph

from app.core.config import ai_settings, settings
from app.services.agent_v2.nodes import (
    critic_node,
    extraction_node,
    planner_node,
    researcher_node,
    writer_node,
)
from app.services.agent_v2.state import DocGenerationState

logger = logging.getLogger(__name__)

NODE_PROGRESS_MAP: Dict[str, int] = {
    "planner": 15,
    "researcher": 40,
    "writer": 75,
    "critic": 90,
    "extractor": 98,
}


def _file_path_to_node_prefix(file_path: str) -> str:
    """将文件路径转换为与 edge source_id/target_id 匹配的前缀格式

    edge 中的节点 ID 格式为: {file_path_with_underscores}#{symbol}#{lines}
    例如: src_service_UserService_py#UserService#1-50
    所以文件路径需要将 / 和 \\ 统一替换为 _
    """
    return file_path.replace("\\", "/").replace("/", "_")


def prune_global_context_2hop(
    global_context: Dict[str, Any],
    current_file_path: str,
) -> Dict[str, Any]:
    """
    对 global_context 进行 2-Hop 拓扑裁剪，大幅削减 Token 消耗

    算法逻辑：
    ────────────────────────────────────────────────
    Hop 0: current_file_path 自身
    Hop 1: 与 current_file_path 直接相连的节点（source 或 target）
    Hop 2: 与 Hop 1 节点直接相连的节点（保留传递依赖，如继承链）
    ────────────────────────────────────────────────

    严格约束：
    1. 绝对不修改 current_file 的 ast_data
    2. 保留 2-Hop 邻居，防止丢失传递依赖（如 A→B→C 的继承链）

    Args:
        global_context: 原始全局上下文，包含 edges / class_map / file_tree
        current_file_path: 当前正在分析的文件路径

    Returns:
        裁剪后的 global_context（深拷贝，不修改原始对象）
    """
    if not global_context:
        return global_context

    pruned = copy.deepcopy(global_context)
    all_edges = pruned.get("edges", [])

    if not all_edges:
        return pruned

    current_prefix = _file_path_to_node_prefix(current_file_path)

    # ── Step 1: 提取 Level_1_Nodes（与 current_file 直接相连的节点 ID） ──
    level_1_nodes: Set[str] = set()
    for edge in all_edges:
        source_id: str = edge.get("source_id", "")
        target_id: str = edge.get("target_id", "")
        if source_id.startswith(current_prefix) or target_id.startswith(current_prefix):
            level_1_nodes.add(source_id)
            level_1_nodes.add(target_id)

    level_1_nodes.discard("")
    logger.info(
        f"[2-Hop 裁剪] Level_1_Nodes: {len(level_1_nodes)} 个节点 "
        f"(与 {current_file_path} 直接相连)"
    )

    # ── Step 2: 提取 Level_2_Nodes（与 Level_1 节点直接相连的节点 ID） ──
    level_2_nodes: Set[str] = set()
    for edge in all_edges:
        source_id: str = edge.get("source_id", "")
        target_id: str = edge.get("target_id", "")
        if source_id in level_1_nodes or target_id in level_1_nodes:
            level_2_nodes.add(source_id)
            level_2_nodes.add(target_id)

    level_2_nodes.discard("")
    logger.info(
        f"[2-Hop 裁剪] Level_2_Nodes: {len(level_2_nodes)} 个节点 "
        f"(含 Level_1 的传递依赖)"
    )

    # ── Step 3: 合并保留集合 ──
    # Hop 0 = current_file 的所有节点（通过前缀匹配）
    # Hop 1 = level_1_nodes（直接邻居）
    # Hop 2 = level_2_nodes（传递邻居，如 A 继承 B，B 实现 C）
    retained_nodes = level_1_nodes | level_2_nodes
    logger.info(
        f"[2-Hop 裁剪] 保留节点总数: {len(retained_nodes)} "
        f"(Hop1={len(level_1_nodes)}, Hop2={len(level_2_nodes) - len(level_1_nodes)})"
    )

    # ── Step 4: 过滤 edges ──
    # 只保留两端都在保留集合内的边，或者至少一端属于当前文件的边
    pruned_edges = []
    for edge in all_edges:
        source_id: str = edge.get("source_id", "")
        target_id: str = edge.get("target_id", "")
        source_is_current = source_id.startswith(current_prefix)
        target_is_current = target_id.startswith(current_prefix)
        if source_is_current or target_is_current:
            pruned_edges.append(edge)
        elif source_id in retained_nodes and target_id in retained_nodes:
            pruned_edges.append(edge)

    pruned["edges"] = pruned_edges

    # ── Step 5: 裁剪 class_map（只保留保留节点涉及的文件中的类） ──
    retained_file_prefixes: Set[str] = set()
    for node_id in retained_nodes:
        parts = node_id.split("#")
        if parts:
            retained_file_prefixes.add(parts[0])
    retained_file_prefixes.add(current_prefix)

    if pruned.get("class_map"):
        pruned["class_map"] = {
            cls_name: fp
            for cls_name, fp in pruned["class_map"].items()
            if _file_path_to_node_prefix(fp) in retained_file_prefixes
        }

    # ── Step 6: 裁剪 file_tree（只保留保留节点涉及的文件） ──
    if pruned.get("file_tree"):
        pruned["file_tree"] = {
            fp: info
            for fp, info in pruned["file_tree"].items()
            if _file_path_to_node_prefix(fp) in retained_file_prefixes
        }

    original_edge_count = len(all_edges)
    pruned_edge_count = len(pruned_edges)
    logger.info(
        f"[2-Hop 裁剪] edges: {original_edge_count} → {pruned_edge_count} "
        f"(保留 {pruned_edge_count / max(original_edge_count, 1) * 100:.1f}%), "
        f"class_map: {len(global_context.get('class_map', {}))} → {len(pruned.get('class_map', {}))}, "
        f"file_tree: {len(global_context.get('file_tree', {}))} → {len(pruned.get('file_tree', {}))}"
    )

    return pruned


def _is_absolutely_simple_file(ast_data: dict) -> bool:
    """
    白盒确定性分析：判断一个文件是否"绝对简单"，可安全跳过 Researcher 节点。

    【严格约束】
    - 只依赖 ast_data 中的客观字段，不依赖 LLM 输出
    - 判定规则必须是确定性的（Deterministic）
    - 宁可误判为复杂（走全流程 Researcher），绝不误判为简单（导致幻觉）

    判定逻辑（满足任一即视为简单）：
    1. 纯接口/抽象类：所有 chunk 的 node_type 均为 class/interface/enum，
       没有任何 method/function/constructor 类型的 chunk（即无方法实现）。
    2. 零外部依赖 DTO：所有 chunk 的 calls 列表均为空（不调用任何外部方法）。
       适用于纯 DTO、POJO、常量类、配置类、工具类（无外部依赖）。

    Args:
        ast_data: SemanticChunker 输出的结构化 AST 数据，必须是 dict 类型。

    Returns:
        True 表示文件绝对简单，可跳过 Researcher 直接进入 Writer。
        False 表示走完整的 Researcher → Writer → Critic 流程。
    """
    if not isinstance(ast_data, dict):
        logger.info("[简单文件判定] ast_data 不是 dict，保守走全流程")
        return False

    chunks = ast_data.get("chunks", [])
    if not chunks:
        # 无 chunks 意味着解析异常或空文件，但已有 Planner 走了，
        # 剩下内容极少，跳 Researcher 没意义，走全流程保底
        logger.info("[简单文件判定] 无 chunks，保守走全流程")
        return False

    # ── 规则 1：纯接口/抽象类 ──
    # 若所有 chunk 的 node_type 均属于 {class, interface, enum, variable}，
    # 没有任何 method/function/constructor，说明仅定义了结构无具体逻辑
    method_node_types = {"method", "function", "constructor"}
    has_concrete_method = any(
        c.get("node_type") in method_node_types
        for c in chunks
    )
    if not has_concrete_method:
        logger.info(
            f"[简单文件判定] ✅ 纯接口/抽象类："
            f"共 {len(chunks)} 个 chunk，均无 method/function/constructor"
        )
        return True

    # ── 规则 2：零外部依赖 DTO ──
    # 若所有 chunk 的 calls 列表均为空，说明该文件不依赖任何外部符号，
    # 属于纯数据/常量/配置类，Researcher 查不出任何有价值的跨文件依赖
    has_any_call = any(
        len(c.get("calls", []) or []) > 0
        for c in chunks
    )
    if not has_any_call:
        logger.info(
            f"[简单文件判定] ✅ 零外部依赖 DTO："
            f"共 {len(chunks)} 个 chunk，均无 calls"
        )
        return True

    # ── 默认：保守走全流程 ──
    logger.info(
        f"[简单文件判定] ❌ 需走全流程：含有 method 且存在 calls"
    )
    return False


def route_after_planner(state: DocGenerationState) -> str:
    """
    Planner 节点后的条件路由判定。

    对于绝对简单的文件（接口、DTO、零依赖配置类），跳过 Researcher，
    直接进入 Writer 生成文档，节省大量 Token。
    对于正常文件，走完整的 Researcher → Writer → Critic 流水线。

    Returns:
        "writer"     — 简单文件，跳过 Researcher
        "researcher" — 正常文件，执行检索
    """
    ast_data = state.get("ast_data", {})
    file_path = state.get("file_path", "unknown")

    if _is_absolutely_simple_file(ast_data):
        logger.info(
            f"[路由] 判定为简单文件，跳过 Researcher: {file_path}"
        )
        return "writer"

    logger.info(
        f"[路由] 判定为正常文件，执行 Researcher: {file_path}"
    )
    return "researcher"


def route_after_critic(state: DocGenerationState) -> str:
    """
    Critic 节点后的条件路由判定

    优先解析结构化 CriticEvaluation JSON，若成功则使用 is_pass 字段。
    若解析失败（降级模式/旧格式），回退为关键词匹配判黑：能认出"未通过"即为失败。

    Best Effort：即使达到最大重试次数也强制放行至 Extractor，
    确保草稿数据不会凭空消失。

    Returns:
        "rewrite"  — Critic 打回，Writer 重写
        "extract"  — Critic 通过（或达到最大重试次数强制放行），进入 Extraction
    """
    qa_feedback = state.get("qa_feedback", "")
    error_count = state.get("error_count", 0)
    max_retry = ai_settings.max_critic_retry

    # ── 优先尝试结构化 JSON 解析 ──
    if qa_feedback and qa_feedback.strip().startswith("{"):
        try:
            data = json.loads(qa_feedback)
            is_pass = data.get("is_pass", False)
            if is_pass:
                logger.info("[路由] 结构化判定为评审通过，放行至 Extractor")
                return "extract"

            if error_count < max_retry:
                n_actions = len(data.get("fix_actions", []))
                logger.info(
                    f"[路由] 结构化判定为评审未通过，打回重写 "
                    f"({error_count}/{max_retry}, {n_actions} 条修改动作)"
                )
                return "rewrite"

            logger.warning(
                f"[路由] 达到最大重试次数 ({max_retry})，强制放行至 Extractor！"
            )
            return "extract"
        except (json.JSONDecodeError, Exception) as e:
            logger.debug(f"[路由] JSON 解析失败，回退关键词匹配: {e}")

    # ── 回退：关键词匹配（兼容降级模式/旧格式） ──
    is_failed = _critic_is_failed(qa_feedback)

    if not is_failed:
        logger.info(f"[路由] 关键词判定为评审通过，放行至 Extractor。反馈片段: {qa_feedback[:30]}")
        return "extract"

    if error_count < max_retry:
        logger.info(f"[路由] 关键词判定为评审未通过，打回重写 ({error_count}/{max_retry})")
        return "rewrite"

    logger.warning(
        f"[路由] 达到最大重试次数 ({max_retry})，强制放行至 Extractor！残留意见: {qa_feedback[:100]}"
    )
    return "extract"


def _critic_is_failed(qa_feedback: str) -> bool:
    """
    统一判定 Critic 是否判定为失败。

    优先解析结构化 JSON（CriticEvaluation），回退关键词匹配。
    与 route_after_critic 保持判定逻辑完全一致。
    """
    if not qa_feedback:
        return False
    if qa_feedback.strip().startswith("{"):
        try:
            data = json.loads(qa_feedback)
            return not data.get("is_pass", False)
        except (json.JSONDecodeError, Exception):
            pass
    return "未通过" in qa_feedback or "不通过" in qa_feedback


def _build_workflow() -> StateGraph:
    """
    构建并编译 LangGraph 状态机

    节点：planner, researcher, writer, critic, extractor
    入口：planner
    条件路由：critic → {rewrite: writer, extract: extractor}
    """
    workflow = StateGraph(DocGenerationState)

    workflow.add_node("planner", planner_node)
    workflow.add_node("researcher", researcher_node)
    workflow.add_node("writer", writer_node)
    workflow.add_node("critic", critic_node)
    workflow.add_node("extractor", extraction_node)

    workflow.set_entry_point("planner")

    # planner → conditional fast-path:
    #   简单文件（接口/DTO）跳过 Researcher 直接进 Writer
    #   正常文件执行完整的 Researcher 检索
    workflow.add_conditional_edges(
        "planner",
        route_after_planner,
        {
            "writer": "writer",
            "researcher": "researcher",
        },
    )

    workflow.add_edge("researcher", "writer")
    workflow.add_edge("writer", "critic")

    workflow.add_conditional_edges(
        "critic",
        route_after_critic,
        {
            "rewrite": "writer",
            "extract": "extractor",
        },
    )

    workflow.add_edge("extractor", END)

    return workflow.compile()


app = _build_workflow()


def _prune_state_for_debug(node_name: str, state: dict) -> dict:
    """
    对 Agent 节点输出的状态进行精准裁剪，剔除超大字段，只保留核心产出物。

    裁剪规则：
    - 始终剔除 ast_data 和 global_context（过于庞大，影响可读性）
    - 根据 node_name 保留该节点的专属关键增量字段
    - 始终保留 project_id 和 file_path 作为标识字段

    Args:
        node_name: 节点名称（planner / researcher / writer / critic / extractor）
        state: 当前节点的完整输出状态字典

    Returns:
        裁剪后的状态字典，适用于 JSON 格式化落盘
    """
    pruned: Dict[str, Any] = {}

    # ── 始终保留的基础标识字段 ──
    for key in ("project_id", "file_path"):
        if key in state:
            pruned[key] = state[key]

    # ── 根据节点类型提取专属增量数据 ──
    NODE_KEY_MAP: Dict[str, list[str]] = {
        "planner": ["doc_plan"],
        "researcher": ["retrieved_contexts"],
        "writer": ["draft_content"],
        "critic": ["qa_feedback", "error_count"],
        "extractor": ["final_payload"],
    }

    keep_keys = NODE_KEY_MAP.get(node_name, [])
    for key in keep_keys:
        if key in state:
            pruned[key] = state[key]

    # ── 对于未在映射表中的未知节点：保留标识字段，跳过所有大字段 ──
    if not keep_keys:
        # 尝试保留文档相关字段（如果有的话）
        for fallback_key in ("draft_content", "qa_feedback", "doc_plan", "error_count"):
            if fallback_key in state and fallback_key not in ("ast_data", "global_context"):
                pruned[fallback_key] = state[fallback_key]

    return pruned


def run_agentic_analysis(
    project_id: str,
    file_path: str,
    ast_data: Dict[str, Any],
    global_context: Dict[str, Any] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> Dict[str, Any]:
    """
    文档生成工作流的入口执行函数（同步包装）

    委托给 async 版本 run_agentic_analysis_async，通过
    asyncio.run() 或事件循环桥接调用。
    """
    import asyncio
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    coro = run_agentic_analysis_async(
        project_id, file_path, ast_data, global_context, on_progress
    )
    if loop and loop.is_running():
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, coro).result()
    else:
        return asyncio.run(coro)


async def run_agentic_analysis_async(
    project_id: str,
    file_path: str,
    ast_data: Dict[str, Any],
    global_context: Dict[str, Any] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
) -> Dict[str, Any]:
    """
    文档生成工作流的入口执行函数（异步版本）

    使用 app.astream() 替代 app.invoke()，实现节点级流式进度回调。
    在每完成一个节点后通过 on_progress 回调实时透传执行进度。

    Args:
        project_id: 项目唯一标识符
        file_path: 当前处理的源码文件相对路径
        ast_data: AST 解析器输出的结构化数据
        global_context: 项目级全局上下文（跨文件依赖拓扑等），
                        单文件分析时为 None 或空字典
        on_progress: 进度回调函数，签名为 (progress: int, message: str) -> None，
                     仅负责向上传递数值，绝对不能在回调内直接写入 MySQL。

    Returns:
        final_payload: 符合 JavaCallbackPayload 结构的字典

    Raises:
        ValueError: 当关键节点（Planner/Extractor）解析失败时
        RuntimeError: 当 Critic 循环达到最大重试次数仍不通过时
    """
    initial_state: DocGenerationState = {
        "project_id": project_id,
        "file_path": file_path,
        "ast_data": ast_data,
        "global_context": prune_global_context_2hop(global_context or {}, file_path),
    }

    # ── 初始化 Session Logger ──
    from app.services.agent_v2.agent_logger import (
        clear_session_logger, init_session_logger,
    )
    session_log = init_session_logger(project_id, file_path)
    session_log.log_node_start("pipeline", {
        "project_id": project_id, "file_path": file_path,
        "ast_summary": {"chunks": len(ast_data.get("chunks", [])), "classes": len(ast_data.get("classes", []))},
        "context_keys": list(global_context.keys()) if global_context else [],
    })

    logger.info(f"启动文档生成工作流: project_id={project_id}, file_path={file_path}")

    # ── 初始化 Debug Trace 落盘（仅在调试模式下开启） ──
    debug_mode = ai_settings.debug_trace or settings.DEBUG
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    trace_dir: Optional[str] = None
    if debug_mode:
        trace_dir = os.path.join(
            base_dir,
            "storage",
            "debug_traces",
            f"{project_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
        )
        os.makedirs(trace_dir, exist_ok=True)
        logger.info(f"[Debug Trace] 已启用节点级调试 Trace，输出目录: {trace_dir}")
        # ── 启用 LLM 级别 Trace 收集 ──
        from app.services.agent_v2.nodes import set_debug_trace_dir
        set_debug_trace_dir(trace_dir)

    final_state = None
    rewrite_count = 0
    trace_step = 0

    async for output in app.astream(initial_state):
        for node_name, node_state in output.items():
            logger.info(f"[Stream] 节点 {node_name} 执行完毕")

            # ── 记录节点完成 ──
            llm = 1
            if node_name == "writer":
                llm = 1 + rewrite_count
            elif node_name in ("researcher",):
                llm = 0  # Researcher 的工具调用不计入 LLM 评估调用
            session_log.log_node_end(node_name, node_state, llm_calls=llm)
            session_log.log_node_start("pipeline", {"current_node": node_name})

            if node_name in NODE_PROGRESS_MAP:
                _emit_progress(
                    on_progress,
                    NODE_PROGRESS_MAP[node_name],
                    f"正在执行 {node_name}...",
                )

            if node_name == "critic":
                qa_feedback = node_state.get("qa_feedback", "")
                error_count = node_state.get("error_count", 0)
                is_failed = _critic_is_failed(qa_feedback)

                if is_failed:
                    rewrite_count += 1
                    reason = qa_feedback[:30].replace("\n", " ")
                    session_log.log_routing(
                        "route_after_critic", "rewrite",
                        reason=f"Critic 第 {error_count} 次未通过",
                        state_snapshot={"error_count": error_count},
                    )
                    _emit_progress(
                        on_progress,
                        max(NODE_PROGRESS_MAP["writer"] - rewrite_count * 5, 50),
                        f"Critic 第 {error_count} 次评审未通过，Writer 正在修改: {reason}...",
                    )
                else:
                    session_log.log_routing("route_after_critic", "extract", reason="Critic 审核通过")

            if node_name == "writer" and rewrite_count > 0:
                _emit_progress(
                    on_progress,
                    NODE_PROGRESS_MAP["writer"],
                    f"Writer 第 {rewrite_count + 1} 次修改草稿完成，Critic 重新评审中...",
                )

            final_state = node_state

            # ── Debug Trace 落盘：裁剪状态后写入独立 JSON 文件 ──
            if debug_mode and trace_dir:
                try:
                    pruned_data = _prune_state_for_debug(node_name, node_state)
                    trace_path = os.path.join(
                        trace_dir,
                        f"{trace_step:02d}_node_{node_name}.json",
                    )
                    with open(trace_path, "w", encoding="utf-8") as f:
                        json.dump(pruned_data, f, ensure_ascii=False, indent=2)

                    # ── LLM 调用 Trace：该节点内的所有 LLM 请求/响应/Token 详情 ──
                    from app.services.agent_v2.nodes import dump_llm_traces
                    dump_llm_traces(trace_step, node_name)

                    trace_step += 1
                except Exception as e:
                    logger.warning(f"[Debug Trace] 节点 {node_name} Trace 落盘失败: {e}")

    if final_state is None:
        session_log.log_warning("pipeline", "Stream 未产出任何状态")
        clear_session_logger()
        raise RuntimeError("文档生成工作流异常：stream 未产出任何状态")

    payload = final_state.get("final_payload")
    if payload is None:
        session_log.log_warning("pipeline", "未产出 final_payload")
        clear_session_logger()
        raise RuntimeError(
            f"文档生成工作流异常终止：未产出 final_payload，"
            f"final_state keys={list(final_state.keys())}"
        )

    error_count = final_state.get("error_count", 0)
    if error_count >= ai_settings.max_critic_retry:
        session_log.log_warning("pipeline", f"Critic 达到最大重试次数 ({error_count}) 后强制放行")

    session_log.log_summary(payload)
    clear_session_logger()
    logger.info(f"工作流执行完毕: status={payload.get('status', 'unknown')}")

    # ── 清理 LLM Trace 收集器（防止跨文件串扰） ──
    if debug_mode:
        from app.services.agent_v2.nodes import set_debug_trace_dir
        set_debug_trace_dir(None)

    return payload


def _emit_progress(
    on_progress: Callable[[int, str], None] | None,
    progress: int,
    message: str,
) -> None:
    """安全地调用进度回调，捕获异常避免影响主流程"""
    if on_progress is None:
        return
    try:
        on_progress(progress, message)
    except Exception as e:
        logger.warning(f"进度回调异常（不影响主流程）: {e}")
