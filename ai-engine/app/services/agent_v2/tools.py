"""
LangGraph Agent 工具层 — GraphRAG 混合检索工具

供 LangGraph researcher_node 调用的真实工具函数：

1. query_dependency_real：基于 NetworkX 有向图的拓扑检索
   - 从 ParsedProject.edges 构建 nx.DiGraph()
   - 支持符号模糊匹配（精确 → 子串 → 符号名拆分）
   - 2-hop 传递依赖分析 + 扇出爆炸保护（出/入度 > 50 自动剪枝）
   - 内置 LRU 缓存：同符号查询直接返回缓存结果

2. search_tech_docs_real：基于 ChromaDB 的混合语义检索
   - 项目内代码块向量相似度检索（Top-K=3）
   - 外部框架文档关键词检测 + 官方文档指引
   - ChromaDB 不可用时自动回退为文本关键词匹配
   - 内置 LRU 缓存：同概念查询直接返回缓存结果

架构设计：
- 模块级 ToolContext 持有 ParsedProject + NetworkX 有向图 + ChromaDB 连接
- 在 LangGraph 管线启动前由 project_service 调用 init_tool_context() 注入上下文
- 向后兼容别名 query_dependency / search_tech_docs 供 nodes.py 无缝调用
- 内置 TTL 超时保护：PageRank、ChromaDB 查询均有 15s 上限

使用方式：
    from app.services.agent_v2.tools import (
        init_tool_context, clear_tool_context,
        query_dependency, search_tech_docs,
    )
    init_tool_context(project_id, parsed_project)
    result = query_dependency("UserController")
"""

from __future__ import annotations

import functools
import logging
import os
from typing import Any, Dict, List, Optional

import networkx as nx
from langchain_core.tools import tool

from app.utils.semantic_chunker.models import DependencyEdge, ParsedProject

logger = logging.getLogger(__name__)

# ============================================================
# 缓存 & 超时常量
# ============================================================

_TOOL_CACHE_SIZE = 256
"""LRU 缓存最大条目数。覆盖典型项目（100-500 文件）的完整查询空间。"""

_TOOL_TIMEOUT_SEC = 15.0
"""单次工具调用最大等待秒数。超时后返回部分结果或错误提示。"""


# ============================================================
# 模块级 LRU 缓存装饰器
# ============================================================

def lru_cache_tool(func):
    """
    工具级 LRU 缓存，key = (function_name, first_arg_str)。

    缓存绑定在 ToolContext 上，每次 init_tool_context() 时自动清空。
    同一文件内多次分析（如重试轮次）可复用缓存，节省 ChromaDB/NetworkX 重复查询。

    重要：LangChain @tool 装饰器为函数添加 .invoke() / .ainvoke() / .bind() 等方法，
    本装饰器必须将这些属性透传到 wrapper 上，否则兼容别名调用会报 AttributeError。
    """
    @functools.wraps(func, assigned=('__module__', '__name__', '__qualname__', '__doc__', '__annotations__'))
    def wrapper(*args, **kwargs):
        ctx = get_tool_context()
        if ctx._tool_cache is None:
            ctx._tool_cache = {}
        cache = ctx._tool_cache
        # key: (func_name, first_arg) — 足够区分不同查询
        first_arg = str(args[0]) if args else ""
        cache_key = (func.__name__, first_arg)
        if cache_key in cache:
            logger.info(f"[Cache] 命中: {func.__name__}('{first_arg[:60]}')")
            return cache[cache_key]
        result = func(*args, **kwargs)
        if len(cache) >= _TOOL_CACHE_SIZE:
            # LRU 驱逐：删除最早插入的一项
            oldest = next(iter(cache))
            del cache[oldest]
        cache[cache_key] = result
        return result

    # ── 透传 LangChain @tool 装饰器添加的方法 ──
    for attr_name in ('invoke', 'ainvoke', 'bind', 'get_name', 'name', 'description', 'args_schema'):
        if hasattr(func, attr_name):
            setattr(wrapper, attr_name, getattr(func, attr_name))

    return wrapper
    return wrapper

# ============================================================
# 模块级上下文：由管线启动前注入，工具函数执行时读取
# ============================================================


class ToolContext:
    """
    工具执行上下文，持有当前项目的依赖图和检索客户端。

    所有字段采用懒加载模式：
    - _digraph：首次访问时从 parsed_project.edges 构建 nx.DiGraph
    - _chroma_collection：首次检索时初始化 ChromaDB 连接并自动摄入代码块
    """

    def __init__(self) -> None:
        self.project_id: Optional[str] = None
        self.parsed_project: Optional[ParsedProject] = None
        self._digraph: Optional["nx.DiGraph"] = None
        self._chroma_collection: Any = None
        self._chroma_embeddings: Any = None
        self._chroma_persist_dir: str = "./chroma_db"
        self._tool_cache: Optional[Dict[tuple, str]] = None
        """LRU 缓存：{(func_name, query_str): result_str}，init_tool_context 时清空"""

    @property
    def digraph(self) -> "nx.DiGraph":
        """懒加载构建 NetworkX 有向图，从 ParsedProject.edges 构建"""
        if self._digraph is None and self.parsed_project is not None:
            self._digraph = self._build_digraph(self.parsed_project)
        elif self._digraph is None:
            self._digraph = nx.DiGraph()
        return self._digraph

    def _build_digraph(self, project: ParsedProject) -> "nx.DiGraph":
        """从 ParsedProject.edges 构建 nx.DiGraph"""
        G = nx.DiGraph()

        for edge in project.edges:
            edge_type = (
                edge.edge_type.value
                if hasattr(edge.edge_type, "value")
                else str(edge.edge_type)
            )
            G.add_edge(
                edge.source_id,
                edge.target_id,
                edge_type=edge_type,
                weight=edge.weight,
                metadata=edge.metadata or {},
            )

        for chunk in project.chunks:
            if chunk.chunk_id not in G:
                G.add_node(
                    chunk.chunk_id,
                    symbol_name=chunk.symbol_name,
                    file_path=chunk.file_path,
                    node_type=chunk.node_type.value if hasattr(chunk.node_type, "value") else str(chunk.node_type),
                    start_line=chunk.start_line,
                    end_line=chunk.end_line,
                    language=chunk.language,
                )

        logger.info(
            f"[ToolContext] nx.DiGraph 构建完成: "
            f"nodes={G.number_of_nodes()}, edges={G.number_of_edges()}"
        )
        return G

    def invalidate(self) -> None:
        """清除所有缓存状态"""
        self.project_id = None
        self.parsed_project = None
        self._digraph = None
        self._chroma_collection = None
        self._chroma_embeddings = None
        self._tool_cache = None


_tool_ctx = ToolContext()


def init_tool_context(
    project_id: str,
    parsed_project: ParsedProject,
    chroma_persist_dir: str = "./chroma_db",
) -> None:
    """初始化工具上下文。在 project_service 中调用 run_agentic_analysis_async 之前执行。"""
    _tool_ctx.project_id = project_id
    _tool_ctx.parsed_project = parsed_project
    _tool_ctx._digraph = None
    _tool_ctx._chroma_collection = None
    _tool_ctx._chroma_persist_dir = chroma_persist_dir

    logger.info(
        f"[ToolContext] 已注入项目上下文: project_id={project_id}, "
        f"chunks={len(parsed_project.chunks)}, edges={len(parsed_project.edges)}"
    )


def clear_tool_context() -> None:
    """清除工具上下文，管线结束后调用"""
    _tool_ctx.invalidate()
    logger.info("[ToolContext] 已清除项目上下文")


def get_tool_context() -> ToolContext:
    """获取当前模块级工具上下文"""
    return _tool_ctx


# ============================================================
# 常量定义
# ============================================================

_FANOUT_THRESHOLD: int = 50
_MAX_HOP_DEPTH: int = 2
_CHROMA_TOP_K: int = 3

_FRAMEWORK_DOC_MAP: Dict[str, Dict[str, Any]] = {
    "spring": {
        "name": "Spring Framework",
        "base_url": "https://docs.spring.io/spring-framework/reference/",
        "keywords": [
            "@RestController", "@Controller", "@Service", "@Repository",
            "@Autowired", "@Component", "@Bean", "@Configuration",
            "@RequestMapping", "@GetMapping", "@PostMapping",
            "@Transactional", "@Aspect", "@Pointcut",
            "ApplicationContext", "BeanFactory", "DispatcherServlet",
        ],
    },
    "spring boot": {
        "name": "Spring Boot",
        "base_url": "https://docs.spring.io/spring-boot/",
        "keywords": ["@SpringBootApplication", "@EnableAutoConfiguration"],
    },
    "spring security": {
        "name": "Spring Security",
        "base_url": "https://docs.spring.io/spring-security/reference/",
        "keywords": ["SecurityFilterChain", "@EnableWebSecurity", "UserDetailsService", "PasswordEncoder"],
    },
    "mybatis": {
        "name": "MyBatis",
        "base_url": "https://mybatis.org/mybatis-3/",
        "keywords": ["@Mapper", "@Select", "@Insert", "@Update", "@Delete", "SqlSessionFactory"],
    },
    "mybatis-plus": {
        "name": "MyBatis-Plus",
        "base_url": "https://baomidou.com/",
        "keywords": ["BaseMapper", "IService", "ServiceImpl", "LambdaQueryWrapper"],
    },
    "redis": {
        "name": "Redis",
        "base_url": "https://redis.io/docs/latest/",
        "keywords": ["RedisTemplate", "StringRedisTemplate", "@Cacheable", "@CacheEvict", "Jedis", "Lettuce"],
    },
    "django": {
        "name": "Django",
        "base_url": "https://docs.djangoproject.com/",
        "keywords": ["Model", "View", "Template", "QuerySet", "Serializer", "Middleware"],
    },
    "fastapi": {
        "name": "FastAPI",
        "base_url": "https://fastapi.tiangolo.com/",
        "keywords": ["APIRouter", "Depends", "Pydantic", "BackgroundTasks", "OAuth2PasswordBearer"],
    },
    "flask": {
        "name": "Flask",
        "base_url": "https://flask.palletsprojects.com/",
        "keywords": ["Blueprint", "Flask", "route", "jinja2"],
    },
    "vue": {
        "name": "Vue.js",
        "base_url": "https://vuejs.org/guide/",
        "keywords": ["ref", "reactive", "computed", "watch", "v-model", "v-if"],
    },
    "react": {
        "name": "React",
        "base_url": "https://react.dev/",
        "keywords": ["useState", "useEffect", "useContext", "JSX", "props", "hooks"],
    },
}


# ============================================================
# 图检索辅助函数
# ============================================================

def _match_symbol_in_graph(G: "nx.DiGraph", symbol_or_class: str) -> List[str]:
    """在依赖图中模糊匹配符号/类名的节点 ID。3 级策略：精确 → 子串 → 符号名拆分"""
    if G.number_of_nodes() == 0:
        return []

    if symbol_or_class in G:
        return [symbol_or_class]

    clean = symbol_or_class.strip()
    substring_matches = [n for n in G.nodes() if clean in n]
    if substring_matches:
        substring_matches.sort(key=len)
        return substring_matches

    clean_lower = clean.lower()
    symbol_matches: List[str] = []
    for node in G.nodes():
        parts = node.rsplit("#", 1)
        if len(parts) >= 2:
            symbol_part = parts[-1].split("-")[0].lower()
            if clean_lower in symbol_part or symbol_part in clean_lower:
                symbol_matches.append(node)
    symbol_matches.sort(key=len)
    return symbol_matches


def _get_fanout_controlled_neighbors(
    G: "nx.DiGraph",
    source_nodes: List[str],
    direction: str = "out",
    max_depth: int = _MAX_HOP_DEPTH,
) -> Dict[str, Any]:
    """受控 k-hop 邻居遍历，带扇出爆炸保护（出/入度 > 50 剪枝）"""
    result: Dict[str, Any] = {"hop_1": {}, "hop_2": {}, "pruned_nodes": []}
    visited: set = set(source_nodes)

    hop_1_candidates: Dict[str, List[str]] = {}
    for src in source_nodes:
        if src not in G:
            continue
        if direction in ("out", "both"):
            for _, target, data in G.out_edges(src, data=True):
                if target not in hop_1_candidates:
                    hop_1_candidates[target] = []
                hop_1_candidates[target].append(src)
                result["hop_1"][target] = {
                    "edge_type": data.get("edge_type", "unknown"),
                    "weight": float(data.get("weight", 1.0)),
                    "via": src,
                }
        if direction in ("in", "both"):
            for pred, _, data in G.in_edges(src, data=True):
                if pred not in hop_1_candidates:
                    hop_1_candidates[pred] = []
                hop_1_candidates[pred].append(src)
                result["hop_1"][pred] = {
                    "edge_type": data.get("edge_type", "unknown"),
                    "weight": float(data.get("weight", 1.0)),
                    "via": src,
                }

    visited.update(hop_1_candidates.keys())

    if max_depth < 2:
        return result

    for hop1_node, via_list in hop_1_candidates.items():
        if hop1_node not in G:
            continue
        out_deg = G.out_degree(hop1_node)
        in_deg = G.in_degree(hop1_node)
        if out_deg > _FANOUT_THRESHOLD or in_deg > _FANOUT_THRESHOLD:
            result["pruned_nodes"].append({
                "node": hop1_node, "out_degree": out_deg, "in_degree": in_deg,
                "reason": f"出度={out_deg}, 入度={in_deg}，超过阈值 {_FANOUT_THRESHOLD}，跳过 2-hop 延伸",
            })
            continue
        if direction in ("out", "both"):
            for _, target, data in G.out_edges(hop1_node, data=True):
                if target not in visited:
                    result["hop_2"][target] = {
                        "edge_type": data.get("edge_type", "unknown"),
                        "weight": float(data.get("weight", 1.0)),
                        "via": [hop1_node] + via_list,
                    }
                    visited.add(target)
        if direction in ("in", "both"):
            for pred, _, data in G.in_edges(hop1_node, data=True):
                if pred not in visited:
                    result["hop_2"][pred] = {
                        "edge_type": data.get("edge_type", "unknown"),
                        "weight": float(data.get("weight", 1.0)),
                        "via": [hop1_node] + via_list,
                    }
                    visited.add(pred)
    return result


def _build_dependency_report(
    symbol_or_class: str, matched_nodes: List[str], G: "nx.DiGraph",
) -> str:
    """将 NetworkX 查询结果格式化为 Markdown 依赖分析报告"""
    if not matched_nodes:
        return (
            f"## `{symbol_or_class}` 依赖关系查询结果\n\n"
            f"⚠️ **未在依赖图中找到与 `{symbol_or_class}` 匹配的节点。**\n\n"
            f"> 可能原因：\n"
            f"> 1. 类名/方法名拼写有误\n"
            f"> 2. 该符号不在当前项目的源码中（来自外部依赖）\n"
            f"> 3. SemanticChunker 解析时未覆盖该文件类型\n\n"
            f"> 💡 建议：使用 `search_tech_docs` 工具搜索相关概念。\n"
        )

    out_neighbors = _get_fanout_controlled_neighbors(G, matched_nodes, direction="out", max_depth=_MAX_HOP_DEPTH)
    in_neighbors = _get_fanout_controlled_neighbors(G, matched_nodes, direction="in", max_depth=_MAX_HOP_DEPTH)

    lines: List[str] = [
        f"## `{symbol_or_class}` 依赖关系分析\n",
        f"**匹配节点** ({len(matched_nodes)} 个):",
    ]
    for node in matched_nodes[:10]:
        node_data = G.nodes.get(node, {})
        extras = []
        if node_data.get("file_path"):
            extras.append(f"文件: {node_data['file_path']}")
        if node_data.get("start_line"):
            extras.append(f"行: {node_data['start_line']}-{node_data.get('end_line', '?')}")
        extra_str = f" ({'; '.join(extras)})" if extras else ""
        lines.append(f"  - `{node}`{extra_str}")

    if out_neighbors["hop_1"]:
        lines.append(f"\n### 📤 直接调用 ({len(out_neighbors['hop_1'])} 个)\n")
        lines.append("| 目标 | 关系类型 | 权重 | 经由 |")
        lines.append("|------|----------|------|------|")
        for target, info in list(out_neighbors["hop_1"].items())[:20]:
            via_short = str(info.get("via", ""))
            if len(via_short) > 40:
                via_short = "..." + via_short[-37:]
            lines.append(f"| `{target}` | {info['edge_type']} | {info['weight']:.2f} | `{via_short}` |")

    if in_neighbors["hop_1"]:
        lines.append(f"\n### 📥 被调用方 ({len(in_neighbors['hop_1'])} 个)\n")
        lines.append("| 调用方 | 关系类型 | 权重 |")
        lines.append("|--------|----------|------|")
        for pred, info in list(in_neighbors["hop_1"].items())[:20]:
            lines.append(f"| `{pred}` | {info['edge_type']} | {info['weight']:.2f} |")

    if out_neighbors["hop_2"]:
        lines.append(f"\n### 🔗 关键传递依赖 (2-hop, {len(out_neighbors['hop_2'])} 个)\n")
        for target, info in list(out_neighbors["hop_2"].items())[:15]:
            via_chain = " → ".join(
                f"`{v.split('#')[-1] if '#' in v else v}`"
                for v in (info.get("via", [])[:3])
            )
            lines.append(f"- `{target}` (调用链: {via_chain}) [{info['edge_type']}, w={info['weight']:.2f}]")

    all_pruned = out_neighbors["pruned_nodes"] + [
        p for p in in_neighbors.get("pruned_nodes", [])
        if p not in out_neighbors["pruned_nodes"]
    ]
    if all_pruned:
        lines.append(f"\n### ⚠️ 扇出保护剪枝 ({len(all_pruned)} 个节点)\n")
        lines.append("以下 1-hop 邻居因出/入度过高被跳过 2-hop 延伸：\n")
        for pruned in all_pruned[:10]:
            lines.append(f"- `{pruned['node']}` — {pruned['reason']}")

    if matched_nodes and matched_nodes[0] in G:
        node = matched_nodes[0]
        lines.append(f"\n### 📊 图统计\n")
        lines.append(f"- 项目图规模: {G.number_of_nodes()} 节点, {G.number_of_edges()} 边")
        lines.append(f"- 当前节点出度: {G.out_degree(node)}")
        lines.append(f"- 当前节点入度: {G.in_degree(node)}")
        try:
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pagerank_future = pool.submit(
                    nx.pagerank, G, alpha=0.85, max_iter=100, tol=1e-5
                )
                pagerank = pagerank_future.result(timeout=_TOOL_TIMEOUT_SEC)
            if node in pagerank:
                lines.append(f"- 当前节点 PageRank: {pagerank[node]:.6f}")
        except (nx.PowerIterationFailedConvergence, concurrent.futures.TimeoutError, Exception):
            lines.append("- PageRank: 超时或未收敛（已跳过）")

    return "\n".join(lines)


# ============================================================
# 语义检索辅助函数
# ============================================================

def _detect_frameworks(query: str, parsed_project: Optional[ParsedProject]) -> List[str]:
    """检测查询中涉及的框架关键词"""
    detected: List[str] = []
    query_lower = query.lower().replace("@", "")
    for fw_key, fw_info in _FRAMEWORK_DOC_MAP.items():
        if fw_key in query_lower:
            detected.append(fw_key)
            continue
        for keyword in fw_info.get("keywords", []):
            if keyword.lower().replace("@", "") in query_lower:
                detected.append(fw_key)
                break
    seen: set = set()
    return [fw for fw in detected if not (seen.add(fw) if fw not in seen else False)]


def _get_embedding_function():
    """获取 chromadb embedding function，复用 DashScope API 避免下载 ONNX 模型"""
    try:
        from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction
        from app.core.config import ai_settings, settings

        api_key = ai_settings.effective_api_key
        base_url = ai_settings.effective_base_url
        model_name = getattr(settings, "VECTOR_EMBEDDING_MODEL_NAME", "text-embedding-v3")

        if not api_key or not base_url:
            logger.warning("[ChromaDB] API Key/BaseURL 未配置")
            return None

        ef = OpenAIEmbeddingFunction(api_key=api_key, api_base=base_url, model_name=model_name)
        logger.info(f"[ChromaDB] EmbeddingFunction 已创建: model={model_name}")
        return ef
    except ImportError:
        logger.warning("[ChromaDB] chromadb.utils.embedding_functions 不可用")
        return None
    except Exception as e:
        logger.warning(f"[ChromaDB] 创建 EmbeddingFunction 失败: {e}")
        return None


def _get_chroma_collection(ctx: ToolContext) -> Any:
    """懒加载获取/创建 ChromaDB collection，首次自动摄入代码块"""
    if ctx._chroma_collection is not None:
        return ctx._chroma_collection

    try:
        import chromadb

        persist_dir = ctx._chroma_persist_dir or "./chroma_db"
        os.makedirs(persist_dir, exist_ok=True)

        embedding_fn = _get_embedding_function()
        client = chromadb.PersistentClient(path=persist_dir)
        collection_name = f"project_{ctx.project_id}_chunks"

        try:
            collection = client.get_collection(name=collection_name, embedding_function=embedding_fn)
            logger.info(f"[ChromaDB] 已连接: {collection_name} ({collection.count()} 条)")
        except Exception:
            collection = client.create_collection(
                name=collection_name, embedding_function=embedding_fn,
                metadata={"project_id": ctx.project_id or "unknown", "type": "code_chunks"},
            )
            logger.info(f"[ChromaDB] 已创建: {collection_name}")

        ctx._chroma_collection = collection

        if collection.count() == 0 and ctx.parsed_project:
            _ingest_chunks_to_chroma(ctx.parsed_project, collection)

        return collection
    except ImportError:
        logger.warning("[ChromaDB] chromadb 未安装，回退文本搜索")
        return None
    except Exception as e:
        logger.warning(f"[ChromaDB] 初始化失败: {e}")
        return None


def _ingest_chunks_to_chroma(project: ParsedProject, collection: Any, batch_size: int = 50) -> None:
    """将 ParsedProject.chunks 批量摄入 ChromaDB"""
    total = len(project.chunks)
    logger.info(f"[ChromaDB] 摄入 {total} 个代码块...")
    count = 0
    for i in range(0, total, batch_size):
        batch = project.chunks[i : i + batch_size]
        ids, documents, metadatas = [], [], []
        for chunk in batch:
            ids.append(chunk.chunk_id)
            documents.append(
                f"// File: {chunk.file_path}\n"
                f"// Symbol: {chunk.symbol_name} "
                f"({chunk.node_type.value if hasattr(chunk.node_type, 'value') else chunk.node_type})\n"
                f"// Lines: {chunk.start_line}-{chunk.end_line}\n"
                f"// Language: {chunk.language}\n{chunk.code_content}"
            )
            metadatas.append({
                "file_path": chunk.file_path, "symbol_name": chunk.symbol_name,
                "node_type": chunk.node_type.value if hasattr(chunk.node_type, "value") else str(chunk.node_type),
                "start_line": chunk.start_line, "end_line": chunk.end_line,
                "language": chunk.language, "class_name": chunk.class_name or "",
            })
        try:
            collection.add(ids=ids, documents=documents, metadatas=metadatas)
            count += len(batch)
        except Exception as e:
            logger.warning(f"[ChromaDB] 批次摄入失败: {e}")
    logger.info(f"[ChromaDB] 摄入完成: {count}/{total}")


def _search_project_chunks(concept: str, ctx: ToolContext, top_k: int = _CHROMA_TOP_K) -> List[Dict[str, Any]]:
    """ChromaDB 向量相似度检索（带超时保护）"""
    collection = _get_chroma_collection(ctx)
    if collection is None or collection.count() == 0:
        return []
    try:
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                collection.query,
                query_texts=[concept],
                n_results=min(top_k, collection.count()),
            )
            results = future.result(timeout=_TOOL_TIMEOUT_SEC)
        formatted = []
        if results and results.get("ids") and results["ids"][0]:
            for i, chunk_id in enumerate(results["ids"][0]):
                metadata = results["metadatas"][0][i] if results.get("metadatas") else {}
                document = results["documents"][0][i] if results.get("documents") else ""
                distance = results["distances"][0][i] if results.get("distances") else None
                formatted.append({
                    "chunk_id": chunk_id, "file_path": metadata.get("file_path", "?"),
                    "symbol_name": metadata.get("symbol_name", "?"),
                    "start_line": metadata.get("start_line", "?"),
                    "end_line": metadata.get("end_line", "?"),
                    "language": metadata.get("language", ""), "code_content": document,
                    "similarity": round(1.0 / (1.0 + distance), 4) if distance is not None else None,
                })
        return formatted
    except Exception as e:
        logger.warning(f"[ChromaDB] 查询异常: {e}")
        return []


def _fallback_text_search(concept: str, project: Optional[ParsedProject], top_k: int = _CHROMA_TOP_K) -> List[Dict[str, Any]]:
    """文本关键词匹配回退搜索（ChromaDB 不可用时，带上限保护）"""
    if project is None or not project.chunks:
        return []
    query_terms = set(concept.lower().replace("@", "").replace("#", "").replace("_", " ").replace(".", " ").split())
    if not query_terms:
        return []

    # 上限保护：超过此阈值时只扫描 symbol_name 匹配的 chunk，不做全量扫描
    _MAX_FALLBACK_SCAN = 2000
    chunks_to_scan = project.chunks
    if len(project.chunks) > _MAX_FALLBACK_SCAN:
        # 大项目：先按 symbol_name 快速过滤，再扫 code_content
        primary_term = max(query_terms, key=len)  # 用最长关键词做预过滤
        prefiltered = [
            c for c in project.chunks
            if primary_term in (c.symbol_name or "").lower()
        ]
        chunks_to_scan = prefiltered[:500] if prefiltered else project.chunks[:_MAX_FALLBACK_SCAN]
        logger.info(
            f"[文本搜索] 大项目({len(project.chunks)} chunks)，预过滤至 {len(chunks_to_scan)} "
            f"(关键词='{primary_term}')"
        )

    scored: List[tuple] = []
    for chunk in chunks_to_scan:
        search_text = (
            f"{chunk.symbol_name} {chunk.symbol_name} {chunk.symbol_name} "
            f"{chunk.code_content} {chunk.doc_comment or ''} {chunk.class_name or ''}"
        ).lower()
        score = sum(search_text.count(t) for t in query_terms)
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "chunk_id": chunk.chunk_id, "file_path": chunk.file_path,
            "symbol_name": chunk.symbol_name, "start_line": chunk.start_line,
            "end_line": chunk.end_line, "language": chunk.language,
            "code_content": chunk.code_content, "match_score": score,
        }
        for score, chunk in scored[:top_k]
    ]


def _find_related_imports(concept: str, project: ParsedProject) -> List[str]:
    """搜索与 concept 相关的项目导入语句"""
    clean = concept.strip().lower().replace("@", "")
    related: set = set()
    for file_info in project.files:
        for imp in file_info.imports:
            if clean in imp.lower():
                related.add(imp)
    for chunk in project.chunks:
        for imp in chunk.imports:
            if clean in imp.lower():
                related.add(imp)
    return sorted(related)


# ============================================================
# LangChain @tool 工具函数
# ============================================================


@tool
def query_dependency_real(symbol_or_class: str) -> str:
    """
    当你需要知道代码的调用链路、类之间的结构关系时调用此工具。

    基于 AST 解析构建的 NetworkX 有向依赖图，返回结构化分析报告：
    - 直接调用 (direct_calls)：该符号直接调用了哪些方法/类
    - 被调用方 (called_by)：哪些方法/类调用了该符号
    - 关键传递依赖 (transitive_calls)：经过 2-hop 的重要间接依赖
    - 扇出保护剪枝：因出/入度过高被跳过的节点及其原因

    适用场景：
    - 理解一个 Controller 调用了哪些 Service / Repository
    - 追踪一个方法的完整调用链路（如 login() → authenticate() → findByUsername()）
    - 分析类之间的耦合关系和架构分层

    Args:
        symbol_or_class: 要查询的符号名称，如 "UserController"、"authenticate"、"AuthService"

    Returns:
        Markdown 格式的依赖分析报告，包含表格化的依赖关系和统计信息。
    """
    ctx = get_tool_context()
    G = ctx.digraph

    if G.number_of_nodes() == 0:
        return (
            "⚠️ **依赖图未初始化或为空。**\n\n"
            "请确保在调用此工具前已通过 `init_tool_context()` 注入 ParsedProject 数据。\n"
        )

    logger.info(
        f"[Tool] query_dependency_real: symbol='{symbol_or_class}', "
        f"graph_nodes={G.number_of_nodes()}, graph_edges={G.number_of_edges()}"
    )

    try:
        matched_nodes = _match_symbol_in_graph(G, symbol_or_class)
        if not matched_nodes:
            clean = symbol_or_class.strip().lower()
            fuzzy_matches = [
                n for n in G.nodes()
                if any(part.lower() in clean or clean in part.lower()
                       for part in n.replace("#", " ").replace("_", " ").replace("/", " ").split())
            ][:10]
            matched_nodes = fuzzy_matches

        report = _build_dependency_report(symbol_or_class, matched_nodes, G)
        logger.info(f"[Tool] query_dependency_real 完成: matched={len(matched_nodes)}, chars={len(report)}")
        return report
    except Exception as e:
        logger.error(f"[Tool] query_dependency_real 异常: {type(e).__name__}: {e}", exc_info=True)
        return (
            f"## `{symbol_or_class}` 依赖关系查询异常\n\n"
            f"❌ 查询过程中发生错误：`{type(e).__name__}: {str(e)}`\n\n"
            f"> 请稍后重试，或尝试使用 `search_tech_docs` 工具搜索相关概念。\n"
        )


@tool
def search_tech_docs_real(concept: str, framework: Optional[str] = None) -> str:
    """
    当你需要查询某个概念的详细实现代码片段，或框架底层的官方原理解释时调用此工具。

    采用混合检索策略（Hybrid Search）：
    1. 项目内检索：在 ChromaDB 中搜索项目已解析的代码块（向量相似度 Top-K=3）
    2. 回退文本搜索：ChromaDB 不可用时，在 ParsedProject.chunks 中做关键词匹配
    3. 外部框架文档：若检测到已知框架关键词（如 Spring、MyBatis、Redis），自动附加官方文档指引
    4. 关联导入：在项目 imports 中搜索与 concept 相关的依赖语句

    适用场景：
    - 查询 "@RestController" 注解的底层原理和工作机制
    - 搜索项目中与 "JWT 认证" 相关的代码实现
    - 理解某个框架注解（如 @Transactional）的实际用法

    注意：本工具侧重"概念解释"和"代码片段检索"，
    如需分析类之间的调用链路，请使用 query_dependency_real。

    Args:
        concept: 要查询的技术概念或关键词，如 "@RestController"、"JWT 认证"、"依赖注入"
        framework: 可选，指定框架名以限定搜索范围，如 "spring"

    Returns:
        Markdown 格式的混合检索报告，按来源分节展示。
    """
    ctx = get_tool_context()
    project = ctx.parsed_project

    sections: List[str] = [f"## `{concept}` 混合检索报告\n"]

    # 1. ChromaDB 向量检索
    chroma_ok = True
    try:
        chroma_results = _search_project_chunks(concept, ctx, top_k=_CHROMA_TOP_K)
        if chroma_results:
            sections.append("## 📂 项目内相关代码（向量检索）\n")
            for i, result in enumerate(chroma_results, 1):
                sim_str = f" (相似度: {result['similarity']})" if result.get("similarity") is not None else ""
                sections.append(
                    f"### 匹配 {i}: `{result['file_path']}`{sim_str}\n"
                    f"**符号**: `{result.get('symbol_name', '?')}` | "
                    f"行 {result.get('start_line', '?')}-{result.get('end_line', '?')}\n"
                    f"\n```{result.get('language', '')}\n{result.get('code_content', '')}\n```\n"
                )
        else:
            chroma_ok = False
    except Exception as e:
        logger.warning(f"[Tool] ChromaDB 检索异常: {e}")
        chroma_ok = False

    # 2. 回退文本搜索
    if not chroma_ok:
        try:
            fallback_results = _fallback_text_search(concept, project, top_k=_CHROMA_TOP_K)
            if fallback_results:
                sections.append("## 📂 项目内相关代码（文本匹配）\n")
                sections.append("> ℹ️ ChromaDB 不可用，以下为关键词匹配结果。\n")
                for i, result in enumerate(fallback_results, 1):
                    sections.append(
                        f"### 匹配 {i}: `{result['file_path']}` (匹配分: {result.get('match_score', '?')})\n"
                        f"**符号**: `{result.get('symbol_name', '?')}` | "
                        f"行 {result.get('start_line', '?')}-{result.get('end_line', '?')}\n"
                        f"\n```{result.get('language', '')}\n{result.get('code_content', '')[:1500]}\n```\n"
                    )
            else:
                sections.append("## 📂 项目内检索\n\n> ℹ️ 未在项目代码块中找到匹配结果。\n")
        except Exception as e2:
            logger.error(f"[Tool] 文本搜索异常: {e2}")
            sections.append(f"## 📂 项目内检索\n\n> ⚠️ 代码检索暂不可用: {type(e2).__name__}\n")

    # 3. 框架文档指引
    detected_frameworks = _detect_frameworks(concept, project)
    if framework and framework.lower() not in detected_frameworks:
        detected_frameworks.append(framework.lower())
    if detected_frameworks:
        sections.append("## 🌐 外部框架文档指引\n")
        for fw_key in detected_frameworks[:3]:
            fw_info = _FRAMEWORK_DOC_MAP.get(fw_key)
            if fw_info:
                sections.append(
                    f"### {fw_info.get('name', fw_key)}\n"
                    f"- 📖 **官方文档**: {fw_info.get('base_url', 'N/A')}\n"
                )

    # 4. 关联导入
    if project:
        related_imports = _find_related_imports(concept, project)
        if related_imports:
            sections.append("## 📎 项目中的相关导入\n")
            for imp in related_imports[:10]:
                sections.append(f"- `{imp}`\n")

    report = "\n".join(sections)
    logger.info(f"[Tool] search_tech_docs_real 完成: concept='{concept}', chars={len(report)}")
    return report


# ============================================================
# 向后兼容别名 — 供 nodes.py 无缝调用
# ============================================================

def _cached_invoke(tool_func, input_dict: dict) -> str:
    """
    带 LRU 缓存的工具调用包装。

    key = (func_name, first_arg_value)，缓存存储在 ToolContext._tool_cache。
    重试轮次中相同查询直接命中缓存，避免重复 ChromaDB/NetworkX 开销。
    """
    ctx = get_tool_context()
    if ctx._tool_cache is None:
        ctx._tool_cache = {}
    cache = ctx._tool_cache

    first_val = next(iter(input_dict.values()), "") if input_dict else ""
    cache_key = (tool_func.name, str(first_val))

    if cache_key in cache:
        logger.info(f"[Cache] 命中: {tool_func.name}('{str(first_val)[:60]}')")
        return cache[cache_key]

    result = tool_func.invoke(input_dict)

    if len(cache) >= _TOOL_CACHE_SIZE:
        oldest = next(iter(cache))
        del cache[oldest]
    cache[cache_key] = result
    return result


def query_dependency(class_name: str) -> str:
    """[兼容别名] 调用 query_dependency_real（带 LRU 缓存）。"""
    return _cached_invoke(query_dependency_real, {"symbol_or_class": class_name})


def search_tech_docs(query: str, framework: Optional[str] = None) -> str:
    """[兼容别名] 调用 search_tech_docs_real（带 LRU 缓存）。"""
    return _cached_invoke(search_tech_docs_real, {"concept": query, "framework": framework})
