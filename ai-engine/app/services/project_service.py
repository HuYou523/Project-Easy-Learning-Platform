"""
项目服务层 - V2 引擎适配

核心功能：
- 管理任务状态（全局字典 + asyncio.Lock 保证异步安全）
- V2 LangGraph 多智能体分析的后台执行与 Java 回调
- Checkpoint 工具函数（供 Chat 和 Tools 模块复用）

已废弃的 V1 编排逻辑（run_full_pipeline / run_lightweight_init / analyze_single_file）
已全部移除，由 app/services/agent_v2/graph.py 的 run_agentic_analysis 替代。
"""
import asyncio
import hashlib
import json
import logging
import os
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

CHECKPOINT_DIR = Path(settings.DOCGEN_OUTPUT_DIR)
_TASK_INFO_FILE = "task_info.json"


@dataclass
class TaskInfo:
    task_id: str
    status: str = "PENDING"
    progress: int = 0
    message: str = "准备开始分析..."
    project_path: str = ""
    project_id: Optional[str] = None
    output_dir: Optional[str] = None
    error: Optional[str] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    action: str = "new"

    @property
    def elapsed_seconds(self) -> Optional[float]:
        if self.start_time is None:
            return None
        return (self.end_time or time.time()) - self.start_time

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TaskInfo":
        known_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in known_fields}
        return cls(**filtered)


def _task_info_path(task_id: str) -> Path:
    d = CHECKPOINT_DIR / task_id
    d.mkdir(parents=True, exist_ok=True)
    return d / _TASK_INFO_FILE


def _save_task_info_to_disk(info: TaskInfo) -> None:
    try:
        path = _task_info_path(info.task_id)
        path.write_text(
            json.dumps(info.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        logger.warning(f"[任务 {info.task_id}] 持久化 task_info 失败: {e}")


def _load_task_info_from_disk(task_id: str) -> Optional[TaskInfo]:
    path = CHECKPOINT_DIR / task_id / _TASK_INFO_FILE
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return TaskInfo.from_dict(data)
    except Exception as e:
        logger.warning(f"[任务 {task_id}] 从磁盘加载 task_info 失败: {e}")
        return None


def _load_all_tasks_from_disk() -> Dict[str, TaskInfo]:
    loaded: Dict[str, TaskInfo] = {}
    if not CHECKPOINT_DIR.exists():
        return loaded
    for task_dir in CHECKPOINT_DIR.iterdir():
        if not task_dir.is_dir():
            continue
        info_file = task_dir / _TASK_INFO_FILE
        if not info_file.exists():
            continue
        try:
            data = json.loads(info_file.read_text(encoding="utf-8"))
            info = TaskInfo.from_dict(data)
            loaded[info.task_id] = info
        except Exception as e:
            logger.warning(f"[启动恢复] 加载 {task_dir.name} 失败: {e}")
    return loaded


class TaskStore:
    def __init__(self):
        self._store: Dict[str, TaskInfo] = _load_all_tasks_from_disk()
        self._lock = asyncio.Lock()
        if self._store:
            logger.info(f"[TaskStore] 从磁盘恢复了 {len(self._store)} 个任务")

    async def create(
        self,
        task_id: str,
        project_path: str = "",
        project_id: Optional[str] = None,
        action: str = "new",
    ) -> TaskInfo:
        async with self._lock:
            info = TaskInfo(
                task_id=task_id,
                project_path=project_path,
                project_id=project_id,
                action=action,
            )
            self._store[task_id] = info
            _save_task_info_to_disk(info)
            return info

    async def get(self, task_id: str) -> Optional[TaskInfo]:
        async with self._lock:
            info = self._store.get(task_id)
            if info is not None:
                return info
        disk_info = _load_task_info_from_disk(task_id)
        if disk_info is not None:
            async with self._lock:
                self._store[task_id] = disk_info
            return disk_info
        return None

    async def update(
        self,
        task_id: str,
        status: Optional[str] = None,
        progress: Optional[int] = None,
        message: Optional[str] = None,
        output_dir: Optional[str] = None,
        error: Optional[str] = None,
    ) -> None:
        async with self._lock:
            info = self._store.get(task_id)
            if info is None:
                logger.error(f"[任务 {task_id}] 任务不存在，无法更新状态")
                return
            if status is not None:
                info.status = status
            if progress is not None:
                info.progress = progress
            if message is not None:
                info.message = message
            if output_dir is not None:
                info.output_dir = output_dir
            if error is not None:
                info.error = error
            logger.info(
                f"[任务 {task_id}] 状态更新: status={info.status}, "
                f"progress={info.progress}%, message={info.message}"
            )
            _save_task_info_to_disk(info)


_task_store = TaskStore()


def get_task_store() -> TaskStore:
    return _task_store


def update_task_progress(
    task_id: str,
    progress: int,
    message: str,
    loop: asyncio.AbstractEventLoop | None = None,
) -> None:
    """
    更新任务进度到异步 TaskStore

    优先使用 asyncio.create_task 在当前事件循环中调度；
    如果不在事件循环中，则回退到 run_coroutine_threadsafe。
    """
    try:
        loop = asyncio.get_running_loop()
        store = get_task_store()
        asyncio.ensure_future(
            store.update(task_id, progress=progress, message=message),
            loop=loop,
        )
        return
    except RuntimeError:
        pass

    if loop is None:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = None

    if loop is None or loop.is_closed():
        logger.warning(f"[任务 {task_id}] 无法获取事件循环，跳过进度更新: {message}")
        return

    store = get_task_store()
    future = asyncio.run_coroutine_threadsafe(
        store.update(task_id, progress=progress, message=message),
        loop,
    )
    try:
        future.result(timeout=5.0)
    except Exception as e:
        logger.warning(f"[任务 {task_id}] 进度更新失败: {e}")


def _checkpoint_dir(task_id: str) -> Path:
    d = CHECKPOINT_DIR / task_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save_checkpoint(task_id: str, filename: str, data: dict) -> Path:
    d = _checkpoint_dir(task_id)
    path = d / filename
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"[任务 {task_id}] 断点文件已保存: {path}")
    return path


def _load_checkpoint(task_id: str, filename: str) -> Optional[dict]:
    path = CHECKPOINT_DIR / task_id / filename
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            logger.info(f"[任务 {task_id}] 断点文件已加载: {path}")
            return data
        except Exception as e:
            logger.warning(f"[任务 {task_id}] 断点文件加载失败: {path}, {e}")
    return None


def _checkpoint_exists(task_id: str, filename: str) -> bool:
    return (CHECKPOINT_DIR / task_id / filename).exists()


def _find_task_id_by_project_id(project_id: str) -> Optional[str]:
    for tid, info in _task_store._store.items():
        if info.project_id == project_id:
            return tid
    return None


async def _auto_parse_source(
    task_id: str,
    file_path: str,
    project_path: str,
) -> Dict[str, Any]:
    """
    当调用方未提供 ast_data 时，自动调用 SemanticChunker 解析源码

    策略：
    1. 如果 file_path 是一个具体文件（有扩展名），只解析该文件
    2. 如果 file_path 是一个目录路径（project_path），解析整个项目
    3. 解析失败时返回空字典，让下游 Planner 节点 Fail-Fast

    Args:
        task_id: 任务 ID（用于日志）
        file_path: 文件路径或项目路径
        project_path: 任务中记录的项目路径（来自 TaskInfo）

    Returns:
        ast_data 字典，可直接传入 LangGraph
    """
    from app.utils.semantic_chunker import SemanticChunker

    chunker = SemanticChunker(enable_graph=True, max_workers=1)

    source_path = Path(file_path)
    project_dir = Path(project_path) if project_path else None

    if source_path.is_file():
        logger.info(f"[任务 {task_id}] 自动解析单文件: {source_path}")
        try:
            loop = asyncio.get_event_loop()
            chunks, file_info = await loop.run_in_executor(
                None, chunker.analyze_file, str(source_path)
            )
            ast_data = {
                "project_path": str(source_path.parent),
                "language": file_info.language,
                "chunks": [c.model_dump() for c in chunks],
                "files": [file_info.model_dump()],
                "edges": [],
            }
            logger.info(
                f"[任务 {task_id}] 单文件解析完成: "
                f"language={file_info.language}, chunks={len(chunks)}"
            )
            return ast_data
        except Exception as e:
            logger.error(f"[任务 {task_id}] 单文件 AST 解析失败: {e}", exc_info=True)
            return {}

    effective_dir = None
    if source_path.is_dir():
        effective_dir = source_path
    elif project_dir and project_dir.is_dir():
        effective_dir = project_dir
    else:
        possible_dir = source_path.parent if source_path.suffix else source_path
        if possible_dir.is_dir():
            effective_dir = possible_dir

    if effective_dir:
        logger.info(f"[任务 {task_id}] 自动解析项目目录: {effective_dir}")
        try:
            loop = asyncio.get_event_loop()
            parsed_project = await loop.run_in_executor(
                None, chunker.analyze_project, str(effective_dir)
            )
            ast_data = parsed_project.model_dump()
            logger.info(
                f"[任务 {task_id}] 项目目录解析完成: "
                f"files={len(parsed_project.files)}, "
                f"chunks={len(parsed_project.chunks)}, "
                f"edges={len(parsed_project.edges)}"
            )
            return ast_data
        except Exception as e:
            logger.error(f"[任务 {task_id}] 项目目录 AST 解析失败: {e}", exc_info=True)
            return {}

    logger.warning(
        f"[任务 {task_id}] 无法确定解析目标: file_path={file_path}, "
        f"project_path={project_path}，ast_data 将为空"
    )
    return {}


def _build_global_context(
    ast_data: Dict[str, Any],
    all_files: list,
    all_edges: list,
) -> Dict[str, Any]:
    """
    从 SemanticChunker 的解析结果中提取项目级全局上下文

    构建三张核心表：
    - edges: 所有跨文件依赖关系边
    - class_map: 类名 → 文件路径的映射
    - file_tree: 文件路径 → 文件元信息的映射

    这些信息会被注入到每个文件的 LangGraph initial_state 中，
    让 Researcher 节点能理解当前文件在项目依赖拓扑中的位置。
    """
    class_map: Dict[str, str] = {}
    for f_info in all_files:
        fp = f_info.get("file_path", "")
        for cls in f_info.get("classes", []):
            cls_name = cls.get("name", "")
            if cls_name:
                class_map[cls_name] = fp

    file_tree: Dict[str, Dict[str, Any]] = {}
    for f_info in all_files:
        fp = f_info.get("file_path", "")
        file_tree[fp] = {
            "language": f_info.get("language", ""),
            "total_lines": f_info.get("total_lines", 0),
            "classes": [cls.get("name", "") for cls in f_info.get("classes", [])],
            "functions": f_info.get("functions", []),
        }

    global_context = {
        "edges": all_edges,
        "class_map": class_map,
        "file_tree": file_tree,
        "total_files": len(all_files),
    }

    logger.info(
        f"[GlobalContext] 构建: edges={len(all_edges)}, "
        f"class_map={len(class_map)}, file_tree={len(file_tree)}"
    )

    return global_context


def _generate_safe_cache_key(
    ast_data: Dict[str, Any],
    global_context: Dict[str, Any],
) -> str:
    """
    生成带命名空间前缀的 LLM 缓存 Key，防止与 Java 后端 Redis Key 冲突

    Key 格式: ai_engine:llm_cache:{md5_hash}

    MD5 输入拼接以下三个变量的 JSON 字符串：
    1. ast_data — 文件的完整 AST 结构（决定分析内容）
    2. agent_prompts.yaml 的原始内容（决定提示词版本）
    3. global_context — 项目级全局上下文（决定跨文件依赖信息）

    当任意一个变量发生变化时（如提示词升级、AST 重新解析、依赖变更），
    MD5 值都会改变，确保缓存自动失效，不会返回过期结果。
    """
    from app.core.prompt_manager import _load_prompts

    prompts_data = _load_prompts()

    combined = json.dumps(
        {"ast_data": ast_data, "prompts": prompts_data, "global_context": global_context},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    md5_hash = hashlib.md5(combined.encode("utf-8")).hexdigest()
    return f"ai_engine:llm_cache:{md5_hash}"


def _get_redis_client():
    """获取 Redis 同步客户端（懒加载单例）"""
    import redis as redis_lib

    return redis_lib.Redis(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        password=settings.REDIS_PASSWORD or None,
        db=settings.REDIS_DB,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )


async def run_with_redis_cache(
    project_id: str,
    file_path: str,
    ast_data: Dict[str, Any],
    global_context: Dict[str, Any],
    on_progress=None,
) -> Dict[str, Any]:
    """
    带 Redis 缓存的 LangGraph 分析包装函数

    流程：
    1. 根据 ast_data + prompts + global_context 生成安全缓存 Key
    2. 查询 Redis，若命中则直接 json.loads 返回（零 LLM 调用）
    3. 若未命中，执行 run_agentic_analysis_async，拿到结果后写入 Redis 并设置 7 天过期

    严格约束：
    - 缓存 Key 以 ai_engine:llm_cache: 为前缀，与 Java 后端的 sse:token: 等前缀隔离
    - 过期时间 7 天（604800 秒），防止缓存无限膨胀
    - Redis 异常不影响主流程（降级为无缓存模式）
    """
    from app.services.agent_v2.graph import run_agentic_analysis_async

    cache_key = _generate_safe_cache_key(ast_data, global_context)

    try:
        r = _get_redis_client()
        cached = r.get(cache_key)
        if cached is not None:
            logger.info(
                f"[Redis Cache] 命中: key={cache_key}, file={file_path}"
            )
            return json.loads(cached)
        logger.info(f"[Redis Cache] 未命中: key={cache_key}, file={file_path}")
    except Exception as e:
        logger.warning(f"[Redis Cache] 读取异常，降级为无缓存模式: {e}")

    payload = await run_agentic_analysis_async(
        project_id, file_path, ast_data, global_context, on_progress,
    )

    try:
        r = _get_redis_client()
        r.setex(
            cache_key,
            604800,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        )
        logger.info(
            f"[Redis Cache] 已写入: key={cache_key}, file={file_path}, ttl=7d"
        )
    except Exception as e:
        logger.warning(f"[Redis Cache] 写入异常（不影响结果返回）: {e}")

    return payload


async def _run_multi_file_analysis(
    task_id: str,
    project_id: str,
    file_path: str,
    ast_data: Dict[str, Any],
    info: TaskInfo,
    store: TaskStore,
    max_concurrency: int = 3,
) -> None:
    """
    带并发控制、全局上下文注入、分片快照断点续传的多文件批量分析

    当 file_path 是项目目录时触发此流程：
    1. 从 ast_data 中提取全局上下文（edges、class_map、file_tree）
    2. 按文件分组 chunks
    3. 创建任务专属 WIP 临时目录，用于存放单文件快照
    4. 使用 Semaphore 控制并发，对每个文件构建独立的 ast_data + global_context
    5. 每个文件分析前检查快照（断点续传），分析成功后写入快照（分片落盘）
    6. 并发调用 LangGraph 流水线（asyncio.gather）
    7. 从 WIP 目录聚合所有快照，拼装最终 payload
    8. 一次性回调 Java 后端（成功后自动清理 WIP 目录）

    Args:
        max_concurrency: 最大并发文件数，默认 3。DashScope 免费层 RPM 极低，
                         设太高会导致大面积 429 限流。
    """
    all_chunks_raw = ast_data.get("chunks", [])
    all_files = ast_data.get("files", [])
    all_edges = ast_data.get("edges", [])

    file_chunks_map: Dict[str, list] = {}
    for chunk in all_chunks_raw:
        fp = chunk.get("file_path", "")
        if fp not in file_chunks_map:
            file_chunks_map[fp] = []
        file_chunks_map[fp].append(chunk)

    file_list = list(file_chunks_map.keys())
    total_files = len(file_list)

    if total_files == 0:
        info.end_time = time.time()
        await store.update(
            task_id,
            status="FAILED",
            progress=100,
            message="项目目录中未发现可解析的源码文件",
            error="No parsable source files found in project directory",
        )
        await _callback_java_backend(
            task_id=task_id,
            project_id=project_id,
            payload={
                "status": "failed",
                "filePath": file_path,
                "errorMessage": "No parsable source files found in project directory",
            },
            project_path=ast_data.get("project_path", ""),
        )
        return

    task_wip_dir = os.path.join("storage", "wip_tasks", str(project_id))
    os.makedirs(task_wip_dir, exist_ok=True)
    logger.info(f"[任务 {task_id}] WIP 快照目录: {task_wip_dir}")

    global_context = _build_global_context(ast_data, all_files, all_edges)

    # ── SAG 精确摘要生成（遍历每个隔离的 method/class chunk，独立喂入摘要器） ──
    chunk_summaries: Dict[str, str] = {}
    try:
        from app.services.summarizer import generate_chunk_summaries_batch

        isolated_chunks: List[Dict] = []
        for fp, f_ast in file_groups:
            for c in f_ast.get("chunks", []):
                node_type = c.get("node_type", "")
                chunk_type = c.get("chunk_type", "")
                if node_type not in ("class", "method", "function", "constructor") and \
                   "skeleton" not in chunk_type:
                    continue
                merged = dict(c)
                merged["file_path"] = fp
                isolated_chunks.append(merged)

        if isolated_chunks:
            logger.info(
                f"[SAG] 启动精确摘要: {len(isolated_chunks)} 个隔离块, "
                f"并发数=10 (Semaphore保护)"
            )
            chunk_summaries = await generate_chunk_summaries_batch(
                isolated_chunks, max_concurrency=10,
            )
            logger.info(
                f"[SAG] 摘要生成完成: {len(chunk_summaries)}/{len(isolated_chunks)} 个隔离块"
            )
    except Exception as e:
        logger.debug(f"[SAG] 摘要生成异常（不影响主流程）: {e}")

    # ── 初始化 GraphRAG 工具上下文 + FTS5（按项目隔离存储路径） ──
    try:
        from app.services.agent_v2.tools import init_tool_context, clear_tool_context
        from app.utils.semantic_chunker.models import ParsedProject

        parsed_project = ParsedProject.model_validate(ast_data)
        persist_dir = os.path.join("storage", "projects_chroma", str(project_id))
        os.makedirs(persist_dir, exist_ok=True)
        init_tool_context(
            str(project_id), parsed_project,
            chroma_persist_dir=persist_dir,
            chunk_summaries=chunk_summaries or None,
        )
        logger.info(
            f"[任务 {task_id}] GraphRAG 工具上下文已初始化 "
            f"(persist_dir={persist_dir}, summaries={len(chunk_summaries)})"
        )
    except Exception as e:
        logger.warning(
            f"[任务 {task_id}] GraphRAG 工具上下文初始化失败（不影响主流程）: {e}"
        )

    logger.info(
        f"[任务 {task_id}] 多文件分析: 共 {total_files} 个文件待处理, "
        f"max_concurrency={max_concurrency}, "
        f"global_context: edges={len(all_edges)}, "
        f"class_map={len(global_context.get('class_map', {}))}, "
        f"file_tree={len(global_context.get('file_tree', {}))}"
    )
    await store.update(
        task_id,
        progress=20,
        message=f"发现 {total_files} 个源码文件，开始并发分析（并发数={max_concurrency}）...",
    )

    semaphore = asyncio.Semaphore(max_concurrency)

    async def _bounded_analyze(idx: int, single_file_path: str, file_chunks: list):
        async with semaphore:
            snapshot_path = _wip_snapshot_path(task_wip_dir, single_file_path)

            cached = _load_wip_snapshot(snapshot_path)
            if cached is not None:
                logger.info(
                    f"[任务 {task_id}] [{idx}/{total_files}] ⏩ 断点续传命中: "
                    f"{Path(single_file_path).name} → "
                    f"chunks={len(cached.get('chunkList', []))}, "
                    f"summaries={len(cached.get('summaryList', []))}, "
                    f"faqs={len(cached.get('faqList', []))}"
                )
                return {
                    "file_path": single_file_path,
                    "status": "success",
                    "payload": cached,
                }

            file_info = next(
                (f for f in all_files if f.get("file_path") == single_file_path),
                {},
            )
            file_edges = [
                e for e in all_edges
                if e.get("source_id", "").startswith(
                    single_file_path.replace("\\", "/").replace("/", "_")
                )
                or e.get("target_id", "").startswith(
                    single_file_path.replace("\\", "/").replace("/", "_")
                )
            ]

            single_ast_data = {
                "project_path": ast_data.get("project_path", file_path),
                "language": file_info.get("language", ""),
                "chunks": file_chunks,
                "files": [file_info] if file_info else [],
                "edges": file_edges,
                "className": (
                    file_chunks[0].get("class_name") or file_chunks[0].get("symbol_name", "")
                    if file_chunks else ""
                ),
            }

            logger.info(
                f"[任务 {task_id}] [{idx}/{total_files}] 开始分析: "
                f"{Path(single_file_path).name} (chunks={len(file_chunks)})"
            )

            try:
                on_progress = lambda progress, message: update_task_progress(
                    task_id, progress,
                    f"[{idx}/{total_files}] {Path(single_file_path).name}: {message}",
                )

                file_payload = await run_with_redis_cache(
                    project_id,
                    single_file_path,
                    single_ast_data,
                    global_context,
                    on_progress,
                )

                _save_wip_snapshot(snapshot_path, file_payload)

                logger.info(
                    f"[任务 {task_id}] [{idx}/{total_files}] 分析成功并已落盘: "
                    f"{Path(single_file_path).name} → "
                    f"chunks={len(file_payload.get('chunkList', []))}, "
                    f"summaries={len(file_payload.get('summaryList', []))}, "
                    f"faqs={len(file_payload.get('faqList', []))}"
                )
                return {
                    "file_path": single_file_path,
                    "status": "success",
                    "payload": file_payload,
                }
            except Exception as e:
                logger.error(
                    f"[任务 {task_id}] [{idx}/{total_files}] 分析失败: "
                    f"{single_file_path} → {e}",
                    exc_info=True,
                )
                return {
                    "file_path": single_file_path,
                    "status": "failed",
                    "error": f"{type(e).__name__}: {str(e)}",
                }

    tasks = [
        _bounded_analyze(idx, fp, file_chunks_map[fp])
        for idx, fp in enumerate(file_list, 1)
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    # ── 收集成功的 per-file payloads ──
    per_file_payloads: list = []
    merged_chunk_list: list = []
    merged_summary_list: list = []
    merged_faq_list: list = []
    merged_term_list: list = []
    failed_files: list = []

    for res in results:
        if isinstance(res, Exception):
            failed_files.append(f"未知文件: {type(res).__name__}: {str(res)}")
            continue
        if res.get("status") == "failed":
            failed_files.append(f"{Path(res.get('file_path', '?')).name}: {res.get('error', '?')}")
            continue

        payload = res["payload"]
        per_file_payloads.append(payload)
        if "chunkList" in payload:
            merged_chunk_list.extend(payload["chunkList"])
        if "summaryList" in payload:
            merged_summary_list.extend(payload["summaryList"])
        if "faqList" in payload:
            merged_faq_list.extend(payload["faqList"])
        if "termList" in payload:
            merged_term_list.extend(payload["termList"])

    # ── 跨文件术语一致性仲裁 ──
    if per_file_payloads:
        try:
            from app.services.consistency_checker import cross_file_consistency_check

            per_file_payloads = await cross_file_consistency_check(per_file_payloads)
            # 用修正后的 termList 重建 merged_term_list
            merged_term_list = []
            for pf in per_file_payloads:
                merged_term_list.extend(pf.get("termList", []))
            logger.info(f"[任务 {task_id}] 一致性仲裁完成: {len(merged_term_list)} 个术语")
        except Exception as e:
            logger.warning(f"[任务 {task_id}] 一致性仲裁失败（不影响主流程）: {e}")

    info.end_time = time.time()

    if not merged_chunk_list and not merged_summary_list and failed_files:
        final_error = f"所有 {total_files} 个文件分析均失败: {'; '.join(failed_files[:3])}"
        await store.update(
            task_id,
            status="FAILED",
            progress=100,
            message=f"V2 分析失败: {final_error}",
            error=final_error,
        )
        await _callback_java_backend(
            task_id=task_id,
            project_id=project_id,
            payload={
                "status": "failed",
                "filePath": file_path,
                "errorMessage": final_error,
            },
            project_path=ast_data.get("project_path", ""),
            wip_dir=task_wip_dir,
        )
        return

    final_payload = {
        "status": "success",
        "filePath": file_path,
        "fileList": [
            {
                "filePath": fp,
                "role": _guess_file_role(Path(fp).name, fp),
                "importanceLevel": _guess_file_importance(fp),
            }
            for fp in file_list
        ],
        "chunkList": merged_chunk_list,
        "summaryList": merged_summary_list,
        "faqList": merged_faq_list,
        "termList": _deduplicate_terms(merged_term_list),
    }

    if failed_files:
        final_payload["warnings"] = f"{len(failed_files)} 个文件分析失败: {'; '.join(failed_files[:3])}"

    success_count = total_files - len(failed_files)
    await store.update(
        task_id,
        status="SUCCESS",
        progress=100,
        message=(
            f"V2 分析完毕，耗时 {info.elapsed_seconds:.1f} 秒 | "
            f"成功 {success_count}/{total_files} 文件"
        ),
    )

    logger.info(
        f"[任务 {task_id}] 多文件分析完成: "
        f"成功 {success_count}/{total_files}, "
        f"总 chunks={len(merged_chunk_list)}, "
        f"总 summaries={len(merged_summary_list)}, "
        f"总 faqs={len(merged_faq_list)}, "
        f"总 terms={len(merged_term_list)}, "
        f"耗时 {info.elapsed_seconds:.1f} 秒"
    )

    file_list_paths = [f["filePath"] for f in final_payload["fileList"]]
    chunk_file_paths = list({c.get("filePath", "") for c in merged_chunk_list})
    logger.info(
        f"[任务 {task_id}] 🔗 路径匹配检查: "
        f"fileList 路径数={len(file_list_paths)}, "
        f"chunkList 去重路径数={len(chunk_file_paths)}"
    )
    logger.info(f"[任务 {task_id}] fileList 路径: {file_list_paths}")
    logger.info(f"[任务 {task_id}] chunkList 路径: {chunk_file_paths}")

    await _callback_java_backend(
        task_id=task_id,
        project_id=project_id,
        payload=final_payload,
        project_path=ast_data.get("project_path", ""),
        wip_dir=task_wip_dir,
    )

    # ── 清理 GraphRAG 工具上下文 ──
    try:
        from app.services.agent_v2.tools import clear_tool_context
        clear_tool_context()
    except Exception:
        pass


def _wip_snapshot_path(task_wip_dir: str, file_path: str) -> str:
    """将文件路径哈希化为安全文件名，避免路径分隔符和特殊字符导致文件系统问题"""
    safe_name = hashlib.md5(file_path.encode("utf-8")).hexdigest()[:16]
    return os.path.join(task_wip_dir, f"{safe_name}.json")


def _save_wip_snapshot(snapshot_path: str, data: Dict[str, Any]) -> None:
    """将单文件分析结果原子写入临时快照（先写临时文件再重命名，防并发写入损坏）"""
    tmp_path = snapshot_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp_path, snapshot_path)


def _load_wip_snapshot(snapshot_path: str) -> Optional[Dict[str, Any]]:
    """读取临时快照，文件不存在或损坏时返回 None"""
    if not os.path.isfile(snapshot_path):
        return None
    try:
        with open(snapshot_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.warning(f"快照文件损坏，将忽略: {snapshot_path}, 原因: {e}")
        return None


def _deduplicate_terms(term_list: list) -> list:
    """按 termKeyword 去重，保留首次出现的定义"""
    seen: set = set()
    result: list = []
    for term in term_list:
        keyword = term.get("termKeyword", "")
        if keyword and keyword not in seen:
            seen.add(keyword)
            result.append(term)
    return result


def _guess_file_role(file_name: str, relative_path: str) -> str:
    fn = file_name.lower()
    rp = relative_path.lower()
    if "main" in fn or "app" in fn or "index" in fn:
        return "启动入口"
    if "config" in fn or "setting" in fn:
        return "配置文件"
    if "route" in fn or "controller" in fn or "api" in rp:
        return "核心路由"
    if "service" in fn or "handler" in fn:
        return "业务服务"
    if "model" in fn or "entity" in fn or "dto" in fn:
        return "数据模型"
    if "util" in fn or "helper" in fn or "tool" in fn:
        return "工具类"
    if "test" in fn or "spec" in fn:
        return "测试文件"
    return "核心模块"


def _guess_file_importance(relative_path: str) -> str:
    rp = relative_path.lower()
    if "test" in rp or "__pycache__" in rp or ".git" in rp:
        return "低"
    if any(kw in rp for kw in ("main", "app", "index", "controller", "service", "route", "api")):
        return "高"
    return "中"


def _to_relative_path(abs_path: str, project_path: str) -> str:
    """
    将绝对路径转换为相对路径，统一使用 / 作为分隔符

    Java 后端 project_file 表中的 filePath 是相对路径（如 src/main/java/App.java），
    而 Python 引擎 AST 数据中的 file_path 是绝对路径。此函数确保回调 payload 中的
    filePath 与 Java 后端一致，避免 filePathToId 映射失败导致数据被跳过。
    """
    if not abs_path or not project_path:
        return abs_path
    try:
        rel = Path(abs_path).resolve().relative_to(Path(project_path).resolve())
        return str(rel).replace("\\", "/")
    except ValueError:
        if abs_path.startswith(project_path):
            return abs_path[len(project_path):].lstrip("/\\").replace("\\", "/")
        return abs_path.replace("\\", "/")


def _normalize_payload_paths(
    payload: Dict[str, Any],
    project_path: str,
) -> Dict[str, Any]:
    """
    将 payload 中 fileList、chunkList、summaryList、faqList 的 filePath
    从绝对路径转换为相对路径。

    注意：顶层的 filePath 不归一化，它是项目目录路径，
    Java 后端用它来推导文档输出目录（doc_result_path）。
    归一化后变成 '.' 会导致 Java 后端无法正确处理。
    """
    if not project_path:
        return payload

    for file_info in payload.get("fileList", []):
        if file_info.get("filePath"):
            file_info["filePath"] = _to_relative_path(file_info["filePath"], project_path)

    for chunk in payload.get("chunkList", []):
        if chunk.get("filePath"):
            chunk["filePath"] = _to_relative_path(chunk["filePath"], project_path)

    for summary in payload.get("summaryList", []):
        if summary.get("filePath"):
            summary["filePath"] = _to_relative_path(summary["filePath"], project_path)

    for faq in payload.get("faqList", []):
        if faq.get("filePath"):
            faq["filePath"] = _to_relative_path(faq["filePath"], project_path)

    return payload


async def _callback_java_backend(
    task_id: str,
    project_id: Optional[str],
    payload: Dict[str, Any],
    project_path: str = "",
    wip_dir: Optional[str] = None,
) -> None:
    """
    V2 版 Java 后端回调（含阅后即焚）

    将 V2 引擎产出的 final_payload 直接 POST 给 Java 后端。
    payload 已符合 JavaCallbackPayload 结构。

    回调前自动将 payload 中所有 filePath 从绝对路径转换为相对路径，
    确保与 Java 后端 project_file 表的 filePath 格式一致。

    阅后即焚：当 Java 后端返回 2xx 时，自动删除 wip_dir 下的所有临时快照，
    释放磁盘空间。回调失败时保留快照，供下次断点续传使用。
    """
    if not project_id:
        logger.warning(f"[任务 {task_id}] 无 project_id，跳过 Java 回调")
        return

    if project_path:
        payload = _normalize_payload_paths(payload, project_path)
        logger.info(
            f"[任务 {task_id}] 路径归一化完毕: project_path={project_path}, "
            f"filePath 样本={payload.get('filePath', 'N/A')}"
        )

    callback_url = f"{settings.JAVA_BACKEND_URL}/internal/api/projects/{project_id}/complete"

    logger.info(
        f"[任务 {task_id}] 回调 Java 后端: url={callback_url}, "
        f"status={payload.get('status', 'unknown')}, "
        f"chunks={len(payload.get('chunkList', []))}, "
        f"summaries={len(payload.get('summaryList', []))}, "
        f"faqs={len(payload.get('faqList', []))}, "
        f"terms={len(payload.get('termList', []))}"
    )

    fl = payload.get("fileList", [])
    cl = payload.get("chunkList", [])
    if fl:
        logger.info(f"[任务 {task_id}] fileList filePath 样本: {[f.get('filePath', '') for f in fl[:3]]}")
    if cl:
        logger.info(f"[任务 {task_id}] chunkList filePath 样本: {[c.get('filePath', '') for c in cl[:3]]}")

    logger.info(
        f"[任务 {task_id}] 📤 回调 JSON 完整内容:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )

    callback_ok = False
    try:
        async with httpx.AsyncClient(timeout=30.0, trust_env=False) as client:
            resp = await client.post(callback_url, json=payload)
            if resp.status_code < 300:
                logger.info(f"[任务 {task_id}] Java 回调成功: {resp.status_code}")
                callback_ok = True
            else:
                logger.warning(
                    f"[任务 {task_id}] Java 回调非 2xx: status={resp.status_code}, body={resp.text[:200]}"
                )
    except Exception as e:
        logger.error(f"[任务 {task_id}] Java 回调网络异常: {e}")

    if callback_ok and wip_dir and os.path.isdir(wip_dir):
        shutil.rmtree(wip_dir, ignore_errors=True)
        logger.info(f"[任务 {task_id}] 🗑️ 阅后即焚: 已清理 WIP 快照目录 {wip_dir}")
    elif not callback_ok and wip_dir and os.path.isdir(wip_dir):
        snapshot_count = len([f for f in os.listdir(wip_dir) if f.endswith(".json")])
        logger.info(
            f"[任务 {task_id}] ⏸️ 回调未成功，保留 {snapshot_count} 个 WIP 快照供断点续传: {wip_dir}"
        )


async def run_v2_analysis(
    task_id: str,
    project_id: str,
    file_path: str,
    ast_data: Dict[str, Any],
) -> None:
    """
    V2 LangGraph 多智能体分析的后台执行入口

    在 BackgroundTasks 中运行，执行完成后回调 Java 后端。
    使用 async 版本的 run_agentic_analysis_async 实现协程级高并发，
    无需线程池即可同时处理多个文件。

    当 ast_data 为空时，自动调用 SemanticChunker 解析项目源码生成 AST 数据。

    多文件策略：
    - 如果 file_path 指向单个文件，只分析该文件
    - 如果 file_path 指向项目目录，解析整个项目后按文件逐个分析，
      最终汇总所有文件结果回调 Java 后端
    """
    from app.services.agent_v2.graph import run_agentic_analysis_async

    store = get_task_store()
    info = await store.get(task_id)
    if info is None:
        logger.error(f"[任务 {task_id}] 任务不存在，无法启动 V2 分析")
        return

    info.start_time = time.time()
    await store.update(task_id, status="RUNNING", progress=5, message="准备分析...")

    logger.info("=" * 80)
    logger.info(f"[任务 {task_id}] 开始执行 V2 LangGraph 分析")
    logger.info(f"[任务 {task_id}] project_id={project_id}, file_path={file_path}")
    logger.info("=" * 80)

    source_path = Path(file_path) if file_path else None
    is_project_dir = source_path and source_path.is_dir()

    if not ast_data:
        await store.update(task_id, progress=10, message="正在解析项目源码生成 AST...")
        ast_data = await _auto_parse_source(task_id, file_path, info.project_path)

    if is_project_dir and ast_data and "chunks" in ast_data:
        await _run_multi_file_analysis(
            task_id=task_id,
            project_id=project_id,
            file_path=file_path,
            ast_data=ast_data,
            info=info,
            store=store,
        )
        return

    final_status = "FAILED"
    final_error = None
    payload = None

    try:
        await store.update(task_id, progress=20, message="LangGraph V2 分析启动...")

        on_progress = lambda progress, message: update_task_progress(
            task_id, progress, message,
        )

        payload = await run_agentic_analysis_async(
            project_id,
            file_path,
            ast_data,
            None,
            on_progress,
        )

        info.end_time = time.time()
        final_status = "SUCCESS"
        await store.update(
            task_id,
            status="SUCCESS",
            progress=100,
            message=f"V2 分析完毕，耗时 {info.elapsed_seconds:.1f} 秒",
        )

        logger.info(
            f"[任务 {task_id}] V2 分析成功，耗时 {info.elapsed_seconds:.1f} 秒 | "
            f"chunks={len(payload.get('chunkList', []))} | "
            f"summaries={len(payload.get('summaryList', []))} | "
            f"faqs={len(payload.get('faqList', []))}"
        )

    except Exception as e:
        info.end_time = time.time()
        final_error = f"{type(e).__name__}: {str(e)}"
        final_status = "FAILED"

        logger.error(
            f"[任务 {task_id}] V2 分析失败: {final_error}",
            exc_info=True,
        )

        await store.update(
            task_id,
            status="FAILED",
            progress=info.progress,
            message=f"V2 分析失败: {final_error}",
            error=final_error,
        )

    finally:
        callback_payload = payload or {
            "status": "failed",
            "filePath": file_path,
            "errorMessage": final_error or "Unknown error",
        }
        if final_status == "FAILED":
            callback_payload["status"] = "failed"
            if "errorMessage" not in callback_payload:
                callback_payload["errorMessage"] = final_error

        await _callback_java_backend(
            task_id=task_id,
            project_id=project_id,
            payload=callback_payload,
            project_path=info.project_path or (ast_data.get("project_path", "") if ast_data else ""),
        )
