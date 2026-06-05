"""
轻量级 SQLite FTS5 全文检索引擎

为 LangGraph Researcher 提供精确的关键词匹配检索，与 ChromaDB 向量检索形成互补。
FTS5 擅长精确匹配（符号名、类名、方法名），ChromaDB 擅长语义相似度。

与 ToolContext 保持相同生命周期：
    1. init_fts_db(project_id, persist_dir) → 创建 search.db + FTS5 虚拟表
    2. ingest_to_fts(chunks) → 批量写入
    3. search_fts(query, top_k) → BM25 关键词检索
    4. close_fts_db() → 释放连接

FTS5 兼容性：
    - Python 3.13+：stdlib sqlite3 原生支持 FTS5
    - Python 3.12-：通过 `pysqlite3-binary` 包提供支持
    - 均不可用时：libsqlite3 降级，所有 FTS5 操作返回空结果
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import logging
import os
import re
import threading
from typing import Any, Dict, List, Optional

# ── FTS5 兼容层：优先使用 pysqlite3（带 FTS5 的 SQLite），回退 stdlib ──
_FTS5_SQLITE_MODULE = None
try:
    import pysqlite3  # pip install pysqlite3-binary
    _FTS5_SQLITE_MODULE = pysqlite3
    logging.getLogger(__name__).info(
        "[FTS5] 使用 pysqlite3（第三方 SQLite 引擎，完整支持 FTS5）"
    )
except ImportError:
    import sqlite3 as _stdlib_sqlite3
    _FTS5_SQLITE_MODULE = _stdlib_sqlite3
    logging.getLogger(__name__).debug("[FTS5] 使用 stdlib sqlite3")

logger = logging.getLogger(__name__)

# ── 全局连接池：{project_id: {"conn": Connection, "lock": threading.Lock}} ──
_fts_connections: dict[str, dict] = {}
_fts_lock = threading.Lock()

_FTS_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=2,
    thread_name_prefix="fts",
)
"""专用线程池，与 ChromaDB 的 ThreadPoolExecutor 隔离。"""


def _get_conn(project_id: str) -> Optional[Any]:
    """线程安全地获取当前项目的 SQLite 连接"""
    with _fts_lock:
        record = _fts_connections.get(project_id)
        return record["conn"] if record else None


def _is_fts5_available() -> bool:
    """检测当前运行时是否支持 FTS5（通过兼容层连接测试）。

    FTS5 CREATE 语法注意事项：
    - 列名后不能加类型声明（FTS5 不支持标准 SQL 类型）
    - 正确: CREATE VIRTUAL TABLE t USING fts5(col_a, col_b)
    - 错误: CREATE VIRTUAL TABLE t USING fts5(col_a TEXT)
    """
    try:
        test_conn = _FTS5_SQLITE_MODULE.connect(":memory:")
        test_conn.execute(
            "CREATE VIRTUAL TABLE _fts_test USING fts5(chunk_id, content)"
        )
        test_conn.execute("DROP TABLE _fts_test")
        test_conn.close()
        return True
    except Exception:
        return False


_FTS5_AVAILABLE = _is_fts5_available()
if not _FTS5_AVAILABLE:
    logger.warning(
        "[FTS5] 当前 Python 版本不支持 FTS5（需 Python >= 3.13 或 SQLite 编译时开启 FTS5），"
        "FTS5 全文检索引擎将禁用。"
    )


# ═══════════════════════════════════════════════════════════════
# 初始化 & 生命周期
# ═══════════════════════════════════════════════════════════════


def init_fts_db(project_id: str, persist_dir: str) -> bool:
    """
    初始化项目 FTS5 数据库。

    在 persist_dir 下创建 search.db，并在其中创建 FTS5 虚拟表。

    Args:
        project_id: 项目唯一标识符
        persist_dir: 数据库文件存放目录（通常与 ChromaDB 共享目录）

    Returns:
        True 初始化成功 / False 失败或不支持 FTS5
    """
    if not _FTS5_AVAILABLE:
        logger.warning(f"[FTS5] 不可用，跳过 init_fts_db: project_id={project_id}")
        return False

    with _fts_lock:
        if project_id in _fts_connections:
            return True  # 已初始化

        db_path = os.path.join(persist_dir, "search.db")
        os.makedirs(persist_dir, exist_ok=True)

        try:
            conn = _FTS5_SQLITE_MODULE.connect(db_path, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=OFF;")  # 批量写入时性能优化

            # ── 迁移逻辑：检测旧表分词器配置，不匹配则重建 ──
            # FTS5 虚拟表不支持 ALTER，只能 DROP + 重建。
            # search.db 是纯缓存，数据从 ChromaDB/ParsedProject 重新摄入。
            _FTS5_TOKENIZER_CONFIG = "unicode61 tokenchars ''_.@#$'' remove_diacritics 2"
            _FTS5_MIGRATION_FLAG_TABLE = "_fts5_config_version"
            _FTS5_CURRENT_CONFIG_HASH = hashlib.md5(
                _FTS5_TOKENIZER_CONFIG.encode()
            ).hexdigest()[:16]

            # 读取上次写入的配置哈希
            cursor = conn.cursor()
            cursor.execute(
                f"CREATE TABLE IF NOT EXISTS {_FTS5_MIGRATION_FLAG_TABLE} "
                "(config_hash TEXT)"
            )
            cursor.execute(f"SELECT config_hash FROM {_FTS5_MIGRATION_FLAG_TABLE}")
            row = cursor.fetchone()
            stored_hash = row[0] if row else ""

            need_rebuild = stored_hash != _FTS5_CURRENT_CONFIG_HASH
            if need_rebuild:
                # 旧表存在且配置不符 → 删除重建（纯缓存数据，无迁移风险）
                conn.execute("DROP TABLE IF EXISTS chunks_fts")
                conn.execute("DROP TABLE IF EXISTS chunks_symbol")
                # 写入新配置哈希
                conn.execute(f"DELETE FROM {_FTS5_MIGRATION_FLAG_TABLE}")
                conn.execute(
                    f"INSERT INTO {_FTS5_MIGRATION_FLAG_TABLE} (config_hash) "
                    "VALUES (?)",
                    (_FTS5_CURRENT_CONFIG_HASH,),
                )
                logger.info(
                    f"[FTS5] 检测到分词器配置变更（旧={stored_hash or '无'}, "
                    f"新={_FTS5_CURRENT_CONFIG_HASH}），已重建虚拟表"
                )

            conn.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts "
                "USING fts5("
                "  chunk_id UNINDEXED, "
                "  file_path, "
                "  symbol_name, "
                "  code_content, "
                f"  tokenize='{_FTS5_TOKENIZER_CONFIG}'"
                ")"
            )
            # 辅助表：为 symbol_name 提供 LIKE 搜索能力（FTS5 虚拟表不支持 LIKE）
            conn.execute(
                "CREATE TABLE IF NOT EXISTS chunks_symbol ("
                "  chunk_id TEXT PRIMARY KEY, "
                "  symbol_name TEXT"
                ")"
            )
            conn.commit()

            _fts_connections[project_id] = {"conn": conn, "lock": threading.Lock()}
            logger.info(
                f"[FTS5] 初始化完成: project_id={project_id}, db={db_path}"
            )
            return True
        except Exception as e:
            logger.error(f"[FTS5] 初始化失败: {e}")
            return False


def close_fts_db(project_id: str) -> None:
    """关闭并清理项目的 FTS5 连接"""
    with _fts_lock:
        record = _fts_connections.pop(project_id, None)
    if record:
        try:
            record["conn"].close()
        except Exception:
            pass
    logger.info(f"[FTS5] 连接已关闭: project_id={project_id}")


def close_all_fts_dbs() -> None:
    """关闭所有 FTS5 连接（热重启/测试清理时调用）"""
    with _fts_lock:
        for pid, record in list(_fts_connections.items()):
            try:
                record["conn"].close()
            except Exception:
                pass
        _fts_connections.clear()
    logger.info("[FTS5] 所有连接已关闭")


# ═══════════════════════════════════════════════════════════════
# 批量入库
# ═══════════════════════════════════════════════════════════════


def _do_ingest(project_id: str, chunks: List[Dict[str, Any]]) -> int:
    """同步执行 FTS5 批量写入（运行在 ThreadPoolExecutor 中）"""
    conn = _get_conn(project_id)
    if conn is None:
        return 0

    cursor = conn.cursor()
    count = 0
    try:
        for chunk in chunks:
            chunk_id = chunk.get("chunk_id", "") or str(chunk.get("id", ""))
            file_path = chunk.get("file_path", "") or ""
            symbol_name = chunk.get("symbol_name", "") or ""
            code_content = chunk.get("code_content", "") or ""

            if not chunk_id or not code_content:
                continue

            cursor.execute(
                "INSERT OR REPLACE INTO chunks_fts (chunk_id, file_path, symbol_name, code_content) "
                "VALUES (?, ?, ?, ?)",
                (chunk_id, file_path, symbol_name, code_content),
            )
            cursor.execute(
                "INSERT OR REPLACE INTO chunks_symbol (chunk_id, symbol_name) "
                "VALUES (?, ?)",
                (chunk_id, symbol_name),
            )
            count += 1
        conn.commit()
    except Exception as e:
        logger.warning(f"[FTS5] 批量入库异常: {e}")
        conn.rollback()
    return count


def ingest_to_fts(
    chunks: List[Dict[str, Any]],
    project_id: str,
) -> int:
    """
    将解析后的代码块批量写入 FTS5 索引。

    Args:
        chunks: 代码块字典列表。每项至少含 chunk_id / file_path / symbol_name / code_content
        project_id: 项目标识符

    Returns:
        成功写入的条目数，失败返回 0
    """
    if not _FTS5_AVAILABLE:
        return 0
    try:
        future = _FTS_EXECUTOR.submit(_do_ingest, project_id, chunks)
        count = future.result(timeout=30)
        if count > 0:
            logger.info(f"[FTS5] 入库完成: {count} 条 (project_id={project_id})")
        return count
    except concurrent.futures.TimeoutError:
        logger.warning(f"[FTS5] 入库超时 (project_id={project_id})")
        return 0
    except Exception as e:
        logger.warning(f"[FTS5] 入库异常: {e}")
        return 0


# ═══════════════════════════════════════════════════════════════
# 检索
# ═══════════════════════════════════════════════════════════════


def _fts_query_string(raw_query: str) -> str:
    """将用户查询转换为 FTS5 query string。

    策略：
    1. 驼峰/帕斯卡命名拆分（createOrderAndDeduct → create order and deduct）
    2. 分裂数字+字母边界
    3. 过滤标点符号
    4. 用 AND 连接所有词确保精确匹配优先
    """
    # 提取原始英文标识符（不加拆分，精确匹配符号名用）
    raw_identifiers = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", raw_query)
    if not raw_identifiers:
        return ""

    # 驼峰拆分 + 下划线拆分（对每个标识符单独处理）
    all_tokens: list[str] = []
    for ident in raw_identifiers:
        all_tokens.append(ident)  # 保留原始形式（如 executePhantomProtocol）
        # 驼峰拆分
        split_text = re.sub(r"([a-z])([A-Z])", r"\1 \2", ident)
        split_text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", split_text)
        split_text = split_text.replace("_", " ").replace("-", " ")
        for t in split_text.split():
            if len(t) > 1:
                all_tokens.append(t)

    # 去重保留顺序
    seen: set = set()
    unique_tokens = [t for t in all_tokens if not (t in seen or seen.add(t))]

    # 用 OR 连接，以实现宽泛召回：原始名称执行精确匹配，拆分词补充
    return " OR ".join(unique_tokens)


def _do_search(
    project_id: str,
    query: str,
    top_k: int,
) -> List[Dict[str, Any]]:
    """同步执行 FTS5 检索（运行在 ThreadPoolExecutor 中）"""
    conn = _get_conn(project_id)
    if conn is None:
        return []

    fts_query = _fts_query_string(query)
    if not fts_query:
        return []

    try:
        cursor = conn.cursor()

        # ── 路 A: FTS5 精确 MATCH ──
        results: List[Dict[str, Any]] = []
        seen_ids: set = set()

        sql = (
            "SELECT f.chunk_id, f.file_path, f.symbol_name, f.code_content, "
            "  bm25(chunks_fts, 0, 1.0, 1.0, 5.0) AS rank "
            "FROM chunks_fts f "
            "WHERE chunks_fts MATCH ? "
            "ORDER BY rank "
            f"LIMIT ?"
        )
        cursor.execute(sql, (fts_query, top_k))
        for row in cursor.fetchall():
            cid = row[0]
            seen_ids.add(cid)
            results.append({
                "chunk_id": cid, "file_path": row[1],
                "symbol_name": row[2], "code_content": row[3],
                "bm25_score": round(row[4], 4),
                "rank": len(results) + 1,
            })

        # ── 路 B: LIKE 符号名回退（捕获 FTS5 因驼峰分词差异遗漏的精确匹配） ──
        if len(results) < top_k:
            # 提取查询中的每个英文词，对 symbol_name 做 LIKE '%word%'
            like_terms = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", query)
            for term in like_terms:
                if len(term) <= 2:
                    continue
                cursor.execute(
                    "SELECT chunk_id, symbol_name FROM chunks_symbol "
                    "WHERE symbol_name LIKE ? LIMIT ?",
                    (f"%{term}%", top_k - len(results)),
                )
                for row2 in cursor.fetchall():
                    cid2 = row2[0]
                    if cid2 in seen_ids:
                        continue
                    seen_ids.add(cid2)

                    # 回查 FTS5 获取完整数据
                    cursor.execute(
                        "SELECT file_path, symbol_name, code_content "
                        "FROM chunks_fts WHERE chunk_id = ?",
                        (cid2,),
                    )
                    fts_row = cursor.fetchone()
                    results.append({
                        "chunk_id": cid2,
                        "file_path": fts_row[0] if fts_row else row2[1],
                        "symbol_name": fts_row[1] if fts_row else row2[1],
                        "code_content": fts_row[2] if fts_row else "",
                        "bm25_score": -1.0,  # LIKE 匹配标记为固定分
                        "rank": len(results) + 1,
                    })
                    if len(results) >= top_k:
                        break
                if len(results) >= top_k:
                    break

        return results
    except Exception as e:
        logger.debug(f"[FTS5] 查询异常: {e}")
        return []
        logger.warning(f"[FTS5] 查询异常: {e}")
        return []


def search_fts(
    query: str,
    project_id: str,
    top_k: int = 5,
    timeout_sec: float = 5.0,
) -> List[Dict[str, Any]]:
    """
    FTS5 全文检索：对 symbol_name 和 code_content 进行关键词匹配。

    Args:
        query: 用户查询字符串（如 "createOrderAndDeduct", "@Transactional"）
        project_id: 项目标识符
        top_k: 返回 Top-K 条结果
        timeout_sec: 超时秒数

    Returns:
        检索结果列表，每项含 chunk_id / file_path / symbol_name /
        code_content / bm25_score / rank。查询失败返回 []。
    """
    if not _FTS5_AVAILABLE:
        return []
    try:
        future = _FTS_EXECUTOR.submit(_do_search, project_id, query, top_k)
        results = future.result(timeout=timeout_sec)
        return results
    except concurrent.futures.TimeoutError:
        logger.warning(f"[FTS5] 检索超时: query='{query[:60]}'")
        return []
    except Exception as e:
        logger.warning(f"[FTS5] 检索异常: {e}")
        return []
